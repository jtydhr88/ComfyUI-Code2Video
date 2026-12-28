from __future__ import annotations

import ctypes
import math

import numpy as np
import skia
from PIL import Image

from ..cache import _file_key
from ..registry import LayerKind, native_layer
from . import refs
from .particles_sim import effective, opaque_points, outline_points, own_params, rate_source, rate_table, simulate

VERT = """#version 300 es
layout(location=0) in vec2 a_corner;
layout(location=1) in vec4 a_box;
layout(location=2) in vec4 a_color;
layout(location=3) in vec3 a_misc;
layout(location=4) in float a_age;
uniform vec2 u_origin;
uniform vec2 u_view;
uniform vec3 u_turb;          // turbulence px (0: none), 1 / lattice size px, z = t * turbulence_speed
uniform uint u_salt[6];       // hash01's per-seed constant for the six noise octaves (x: 0-2, y: 3-5)
out vec2 v_uv;
out vec4 v_color;
out vec3 v_misc;
out vec2 v_size;
// particles.js vnoise / fbm (sources.js hash01) in float32: the turbulence offset, within 1e-3 px of float64
float h01(uint salt, uint i) {
  uint h = i + 0x7F4A7C15u;
  h *= 0xC2B2AE35u; h ^= salt; h ^= h >> 15u; h *= 0x2C1B3C6Du; h ^= h >> 12u; h *= 0x297A2D39u; h ^= h >> 15u;
  return float(h) * (1.0 / 4294967296.0);
}
float cell(uint salt, float i, float j) {
  return h01(salt, (uint(int(i)) * 73856093u) ^ (uint(int(j)) * 19349663u));
}
float vnoise(uint salt, vec2 q) {
  vec2 i = floor(q), f = q - i, sm = f * f * (3.0 - 2.0 * f);
  float a = cell(salt, i.x, i.y), b = cell(salt, i.x + 1.0, i.y), c = cell(salt, i.x, i.y + 1.0),
        d = cell(salt, i.x + 1.0, i.y + 1.0);
  return a + (b - a) * sm.x + (c - a) * sm.y + (a - b - c + d) * sm.x * sm.y;
}
float fbm(int k, vec2 q) {
  return (vnoise(u_salt[k], q) * 0.6 + vnoise(u_salt[k + 1], q * 2.03) * 0.3 + vnoise(u_salt[k + 2], q * 4.1) * 0.1)
    * 2.0 - 1.0;
}
void main() {
  float c = cos(a_misc.x), s = sin(a_misc.x);
  vec2 at = a_box.xy;
  if (u_turb.x > 0.0) {
    // noise is sampled where the particle is before a streak is shifted back along its velocity
    vec2 q = a_misc.z > 2.5 && a_misc.z < 3.5 ? at + vec2(c, s) * (a_box.z / 2.0 - a_box.w / 2.0) : at;
    q *= u_turb.y;
    at += u_turb.x * (1.0 - exp(-3.0 * a_age)) * vec2(fbm(0, vec2(q.x + u_turb.z, q.y)), fbm(3, vec2(q.x, q.y + u_turb.z)));
  }
  vec2 p = a_corner * a_box.zw;
  p = vec2(p.x * c - p.y * s, p.x * s + p.y * c) + at - u_origin;
  gl_Position = vec4(p.x / u_view.x * 2.0 - 1.0, p.y / u_view.y * 2.0 - 1.0, 0.0, 1.0);
  v_uv = a_corner;
  v_color = a_color;
  v_misc = a_misc;
  v_size = abs(a_box.zw);
}"""
FRAG = """#version 300 es
precision highp float;
in vec2 v_uv;
in vec4 v_color;
in vec3 v_misc;
in vec2 v_size;
uniform sampler2D u_tex;
out vec4 o;
void main() {
  float kind = v_misc.z, soft = v_misc.y, a = 1.0;
  if (kind < 0.5) {
    float r = length(v_uv) * 2.0;
    float aa = 2.0 / max(min(v_size.x, v_size.y), 1.0);
    a = 1.0 - smoothstep(1.0 - aa - soft, 1.0, r);
  } else if (kind < 1.5) {
    vec2 d = (0.5 - abs(v_uv)) * v_size;
    a = clamp(min(d.x, d.y) + 0.5, 0.0, 1.0);
  } else if (kind < 2.5) {
    float r = length(v_uv) * 2.0;
    float inner = 1.0 - max(soft, 0.05);
    a = 1.0 - smoothstep(inner, 1.0, r);
    a = a * a * (3.0 - 2.0 * a);
  } else if (kind < 3.5) {
    float across = 1.0 - smoothstep(0.25, 0.5, abs(v_uv.y));
    float along = clamp(v_uv.x + 0.5, 0.0, 1.0);
    a = across * along * along;
  } else {
    vec4 t = texture(u_tex, v_uv + 0.5);
    o = vec4(t.rgb * t.a * v_color.rgb, t.a) * v_color.a;
    return;
  }
  a *= v_color.a;
  o = vec4(v_color.rgb * a, a);
}"""
_GL: dict = {}


def _gl_objects(c):
    if _GL.get("ctx") is not c:
        gl = c.gl
        vao = gl.glGenVertexArrays(1)
        gl.glBindVertexArray(vao)
        quad = gl.glGenBuffers(1)
        gl.glBindBuffer(gl.GL_ARRAY_BUFFER, quad)
        q = np.array([-0.5, -0.5, 0.5, -0.5, -0.5, 0.5, 0.5, 0.5], np.float32)
        gl.glBufferData(gl.GL_ARRAY_BUFFER, q.nbytes, q, gl.GL_STATIC_DRAW)
        gl.glEnableVertexAttribArray(0)
        gl.glVertexAttribPointer(0, 2, gl.GL_FLOAT, False, 0, None)
        inst = gl.glGenBuffers(1)
        gl.glBindBuffer(gl.GL_ARRAY_BUFFER, inst)
        for loc, n, off in ((1, 4, 0), (2, 4, 16), (3, 3, 32), (4, 1, 44)):
            gl.glEnableVertexAttribArray(loc)
            gl.glVertexAttribPointer(loc, n, gl.GL_FLOAT, False, 48, ctypes.c_void_p(off))
            gl.glVertexAttribDivisor(loc, 1)
        gl.glBindVertexArray(c.vao)
        white = np.full((1, 1, 4), 255, np.uint8)
        _GL.update(ctx=c, vao=vao, inst=inst, white=c.image("particles-white", lambda: white))
    return _GL


def _sprite(c, path) -> str:
    return c.image("sprite:" + "|".join(map(str, _file_key(path))),
                   lambda: np.ascontiguousarray(np.asarray(Image.open(path).convert("RGBA"))[::-1]))


def salts(seed: int) -> list[int]:
    return [((((s ^ 0x9E3779B9) & 0xFFFFFFFF) * 0x85EBCA6B) & 0xFFFFFFFF)
            for base in (seed + 101, seed + 202) for s in (base, base + 31, base + 77)]


def render(parts: np.ndarray, W: int, H: int, blend: str, sprite_path=None, turb: tuple | None = None):
    from ..gl.context import context
    if not len(parts):
        return None
    rad = 0.5 * np.hypot(parts[:, 2], parts[:, 3]) + 2 + (turb[0] if turb else 0)
    x0 = max(0, math.floor(float((parts[:, 0] - rad).min())))
    y0 = max(0, math.floor(float((parts[:, 1] - rad).min())))
    x1 = min(W, math.ceil(float((parts[:, 0] + rad).max())))
    y1 = min(H, math.ceil(float((parts[:, 1] + rad).max())))
    if x1 <= x0 or y1 <= y0:
        return None
    bw, bh = x1 - x0, y1 - y0
    c = context()
    gl = c.gl
    g = _gl_objects(c)
    prog, uni = c.program("#particles", FRAG, VERT)
    c.target("particles", -(-bw // 256) * 256, -(-bh // 256) * 256)
    data = np.zeros((len(parts), 12), np.float32)
    data[:, :parts.shape[1]] = parts
    gl.glBindVertexArray(g["vao"])
    gl.glBindBuffer(gl.GL_ARRAY_BUFFER, g["inst"])
    gl.glBufferData(gl.GL_ARRAY_BUFFER, data.nbytes, data, gl.GL_DYNAMIC_DRAW)
    gl.glBindFramebuffer(gl.GL_FRAMEBUFFER, c.fbo["particles"])
    gl.glViewport(0, 0, bw, bh)
    gl.glClearColor(0, 0, 0, 0)
    gl.glClear(gl.GL_COLOR_BUFFER_BIT)
    gl.glUseProgram(prog)
    gl.glUniform2f(uni["u_origin"][2], float(x0), float(y0))
    gl.glUniform2f(uni["u_view"][2], float(bw), float(bh))
    gl.glUniform3f(uni["u_turb"][2], *((float(turb[0]), float(turb[1]), float(turb[2])) if turb else (0.0, 0.0, 0.0)))
    gl.glUniform1uiv(uni["u_salt[0]"][2] if "u_salt[0]" in uni else uni["u_salt"][2], 6,
                     np.array(salts(turb[3]) if turb else [0] * 6, np.uint32))
    gl.glActiveTexture(gl.GL_TEXTURE0)
    gl.glBindTexture(gl.GL_TEXTURE_2D, c.texture(_sprite(c, sprite_path) if sprite_path else g["white"]))
    if "u_tex" in uni:
        gl.glUniform1i(uni["u_tex"][2], 0)
    gl.glEnable(gl.GL_BLEND)
    gl.glBlendFunc(gl.GL_ONE, gl.GL_ONE if blend == "add" else gl.GL_ONE_MINUS_SRC_ALPHA)
    gl.glDrawArraysInstanced(gl.GL_TRIANGLE_STRIP, 0, 4, len(data))
    gl.glDisable(gl.GL_BLEND)
    out = np.empty((bh, bw, 4), np.uint8)
    gl.glReadPixels(0, 0, bw, bh, gl.GL_RGBA, gl.GL_UNSIGNED_BYTE, out)
    gl.glBindVertexArray(c.vao)
    return out, x0, y0


@native_layer("particles", raw=("x", "y"))
class Particles(LayerKind):
    def refs(self, layer: dict) -> list:
        p = layer.get("params") or {}
        return [p["emitter_layer"]] if p.get("emitter") == "layer" and p.get("emitter_layer") else []

    def layout(self, node, st, ctx):
        W, H = node.scope.W, node.scope.H
        st.w, st.h = W, H
        p = effective(st.params, own_params(node))
        session = ctx.session
        if p.get("emitter") == "layer" and not refs._phase["on"] and refs.plan_of(session).ids.get(id(node)):
            st.data["particles"] = np.zeros((0, 11), np.float32)
            return W, H
        src: dict = {}
        if p.get("emitter") == "image" and p.get("emitter_image"):
            src["pts"] = opaque_points(_file_key(session.media_path(p["emitter_image"])))
        if p.get("emitter") == "layer":
            src["outline"] = outline_points(node, st, p)
        if (rs := rate_source(node)) is not None:
            src["rate"] = rate_table(node, rs, p, ctx.duration, ctx.fps)
        st.data["particles"] = simulate(p, W, H, ctx.t, ctx.duration, node.scope.values, src,
                                        node.cache.setdefault("sim", {}))
        st.data["turb"] = (p["turbulence"] * H, 1 / max(p["turbulence_scale"] * H, 1e-6),
                           ctx.t * p["turbulence_speed"], int(p["seed"]) * 7919) if p["turbulence"] > 0 else None
        st.data["blend"] = p.get("blend")
        st.data["sprite"] = session.media_path(p["sprite_image"]) if p.get("sprite") == "image" and \
            p.get("sprite_image") else None
        return W, H

    def draw(self, canvas, node, st, ctx):
        got = render(st.data["particles"], int(node.scope.W), int(node.scope.H), st.data.get("blend"),
                     st.data.get("sprite"), st.data.get("turb"))
        if got is not None:
            img, x0, y0 = got
            st.data["pixels"] = img
            canvas.drawImage(skia.Image.fromarray(img, colorType=skia.ColorType.kRGBA_8888_ColorType,
                                                  alphaType=skia.AlphaType.kPremul_AlphaType, copy=False), x0, y0)

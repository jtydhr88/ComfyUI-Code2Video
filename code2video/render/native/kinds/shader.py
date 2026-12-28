from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image

from ..cache import _file_key
from ..gl.context import ShaderError, compile_error, context
from ..registry import LayerKind, native_layer
from ..surfaces import image_from_array
from ..values import js_round, parse_color, pixel_size

SHADERS = Path(__file__).resolve().parents[4] / "web" / "runtime" / "shaders"
MAX_TEXTURES = 16
VERT = """#version 300 es
out vec2 v_texCoord;
void main() {
  vec2 verts[3] = vec2[](vec2(-1, -1), vec2(3, -1), vec2(-1, 3));
  v_texCoord = verts[gl_VertexID] * 0.5 + 0.5;
  gl_Position = vec4(verts[gl_VertexID], 0, 1);
}"""
_FIRST = re.compile(r"(?:\s+|//[^\n]*|/\*.*?\*/|#(?:[^\n\\]|\\.)*)*", re.S)
_DEFAULT = re.compile(r"uniform\s+\w+\s+(\w+)\s*;[ \t]*//\s*default\s*:?\s*(.+)$", re.M)
_SAMPLER = re.compile(r"^(?:u_image|iChannel)(\d+)$")


@lru_cache(maxsize=16)
def preset_source(name: str) -> str:
    p = SHADERS / f"{name}.frag"
    if not p.is_file() or p.parent != SHADERS:
        raise ValueError(f"unknown shader preset {name}")
    return p.read_text("utf-8")


def wrap(src: str) -> tuple[str, int]:
    s = src.lstrip("\ufeff")
    coord = "#define gl_FragCoord (gl_FragCoord * vec4(c2v_pixel, 1.0, 1.0))\n"
    own = re.match(r"^\s*#version[^\n]*\n", s)
    if own:
        if "gl_FragCoord" not in s:
            return s, 0
        first = _FIRST.match(s, own.end()).end()
        return f"{own[0]}{coord}{s[own.end():first]}uniform highp vec2 c2v_pixel; {s[first:]}", 1
    head = f"#version 300 es\n{coord}precision highp float;\nprecision highp int;\nuniform vec2 c2v_pixel;\n"
    tail = ""
    if re.search(r"\bmainImage\s*\(", s) and not re.search(r"\bvoid\s+main\s*\(", s):
        head += ("uniform vec3 iResolution;\nuniform float iTime;\nuniform float iTimeDelta;\nuniform int iFrame;\n"
                 "uniform vec4 iMouse;\n" + "".join(f"uniform sampler2D iChannel{i};\n" for i in range(MAX_TEXTURES))
                 + "in vec2 v_texCoord;\nout vec4 fragColor0;\n")
        tail = "\nvoid main() { vec4 c = vec4(0.0, 0.0, 0.0, 1.0); mainImage(c, gl_FragCoord.xy); fragColor0 = c; }\n"
    return head + s + tail, head.count("\n")


@lru_cache(maxsize=64)
def defaults_from(src: str) -> dict:
    out = {}
    for m in _DEFAULT.finditer(src):
        raw = m.group(2).strip()
        try:
            out[m.group(1)] = json.loads(raw)
        except ValueError:
            out[m.group(1)] = raw
    return out


def vec(v, n: int) -> list[float] | None:
    if isinstance(v, str):
        c = parse_color(v)
        return None if c is None else [c[0] / 255, c[1] / 255, c[2] / 255, c[3]][:n]
    if isinstance(v, bool):
        v = 1 if v else 0
    if isinstance(v, (int, float)):
        return [float(v)] * n
    if isinstance(v, list):
        return [float(v[i]) if i < len(v) and isinstance(v[i], (int, float)) and not isinstance(v[i], bool)
                else (1.0 if i == 3 else 0.0) for i in range(n)]
    return None


def _set(gl, typ, loc, v) -> None:
    n = {gl.GL_FLOAT_VEC2: 2, gl.GL_FLOAT_VEC3: 3, gl.GL_FLOAT_VEC4: 4, gl.GL_INT_VEC2: 2, gl.GL_INT_VEC3: 3,
         gl.GL_INT_VEC4: 4}.get(typ, 1)
    a = vec(v, n) if v is not None else None
    if a is None:
        a = [0.0] * n
    if typ == gl.GL_FLOAT:
        gl.glUniform1f(loc, a[0])
    elif typ == gl.GL_FLOAT_VEC2:
        gl.glUniform2f(loc, *a)
    elif typ == gl.GL_FLOAT_VEC3:
        gl.glUniform3f(loc, *a)
    elif typ == gl.GL_FLOAT_VEC4:
        gl.glUniform4f(loc, *a)
    elif typ == gl.GL_INT:
        gl.glUniform1i(loc, js_round(a[0]))
    elif typ == gl.GL_BOOL:
        gl.glUniform1i(loc, 1 if a[0] else 0)
    elif typ == gl.GL_INT_VEC2:
        gl.glUniform2i(loc, *map(js_round, a))
    elif typ == gl.GL_INT_VEC3:
        gl.glUniform3i(loc, *map(js_round, a))
    elif typ == gl.GL_INT_VEC4:
        gl.glUniform4i(loc, *map(js_round, a))


def _picture(path) -> np.ndarray:
    return np.asarray(Image.open(path).convert("RGBA"))


@native_layer("shader")
class Shader(LayerKind):
    def layout(self, node, st, ctx):
        p = st.params
        return max(1, js_round(p["width"] * node.scope.W)), max(1, js_round(p["height"] * node.scope.H))

    def draw(self, canvas, node, st, ctx):
        p = st.params
        label = f"shader layer {node.path}"
        src = p.get("code") or ""
        own = (f"layers[{node.path}] shader", src) if src.strip() else None
        if not own:
            src = preset_source(p.get("preset") or "gradientFlow")
        w, h = int(st.w), int(st.h)
        W, H = pixel_size(p, node.scope)
        code, offset = wrap(src)
        c = context()
        gl = c.gl
        try:
            prog, uniforms = c.program("shader:" + node.path, code, VERT, own)
        except ShaderError as e:
            raise ValueError(compile_error(e, src, offset, label) if e.stage == "fragment" else f"{label}: {e}") \
                from None
        c.target("shader", w, h, ctx.session.raster.deep)
        gl.glUseProgram(prog)
        t = max(st.ct, 0.0)
        fps = node.scope.fps
        frame = js_round(t * fps)
        builtins = {"c2v_pixel": [W / w, H / h], "u_resolution": [W, H], "u_time": t, "u_frame": frame, "u_fps": fps,
                    "u_duration": node.end - node.start, "iResolution": [W, H, 1], "iTime": t,
                    "iTimeDelta": 1 / fps, "iFrame": frame, "iMouse": [0, 0, 0, 0]}
        given = {(k if k.startswith("u_") else "u_" + k): v for k, v in (p.get("uniforms") or {}).items()}
        defaults = defaults_from(src)
        units = {}
        for name, (typ, size, loc) in uniforms.items():
            if typ == gl.GL_SAMPLER_2D:
                m = _SAMPLER.match(name)
                if m:
                    units[name] = int(m.group(1))
                    gl.glUniform1i(loc, int(m.group(1)))
                continue
            v = given[name] if name in given else builtins[name] if name in builtins else defaults.get(name)
            _set(gl, typ, loc, v)
        gl.glBindFramebuffer(gl.GL_FRAMEBUFFER, c.fbo["shader"])
        gl.glViewport(0, 0, w, h)
        gl.glDisable(gl.GL_BLEND)
        images = p.get("images") or []
        for i in sorted(set(units.values())):
            ref = images[i] if i < len(images) else None
            gl.glActiveTexture(gl.GL_TEXTURE0 + i)
            if ref:
                path = ctx.session.media_path(ref)
                name = c.image("straight:" + "|".join(map(str, _file_key(path))), lambda pp=path: _picture(pp))
                gl.glBindTexture(gl.GL_TEXTURE_2D, c.texture(name))
            else:
                gl.glBindTexture(gl.GL_TEXTURE_2D, 0)
        gl.glActiveTexture(gl.GL_TEXTURE0)
        gl.glDisableVertexAttribArray(0)
        gl.glClearColor(0, 0, 0, 0)
        gl.glClear(gl.GL_COLOR_BUFFER_BIT)
        gl.glDrawArrays(gl.GL_TRIANGLES, 0, 3)
        canvas.drawImage(image_from_array(c.read("shader"), premultiplied=False), 0, 0)

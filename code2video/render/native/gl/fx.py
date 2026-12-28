"""The effects.js WebGL pass chain on the ANGLE context. The shader text is built exactly as effects.js builds it (same
preamble, uniforms, conventions), so the fx/*.glsl files and custom effects run unchanged. The pass-chain conventions
and helper functions come from VideoFlow's WebGLEffectCompositor (https://github.com/ybouane/VideoFlow, d6d01b8,
Apache-2.0), as in effects.js; see THIRD_PARTY.md.

A step: {key, params (declarations), values {name: uniform value}, passes [(original, glsl)], pad (px),
time (time, frame) or None, images {u_name: (key, load() -> RGBA straight)}, mask (RGBA array) or None}."""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

import numpy as np

from ....schema.constants import HASH_GLSL
from ..values import parse_color
from .context import context

RUNTIME = Path(__file__).resolve().parents[4] / "web" / "runtime"

PREAMBLE = HASH_GLSL + """
float luminance(vec3 c) { return dot(c, vec3(0.2126, 0.7152, 0.0722)); }
vec4 sampleEdge(sampler2D tex, vec2 uv, int mode) {
  if (mode == 1) { if (uv.x < 0.0 || uv.x > 1.0 || uv.y < 0.0 || uv.y > 1.0) return vec4(0.0); return texture2D(tex, uv); }
  else if (mode == 2) { vec2 m = mod(floor(uv), 2.0); vec2 f = fract(uv); uv = mix(f, 1.0 - f, m); return texture2D(tex, uv); }
  return texture2D(tex, clamp(uv, 0.0, 1.0));
}
float valueNoise(vec2 p) {
  vec2 i = floor(p); vec2 f = fract(p); vec2 u = f * f * (3.0 - 2.0 * f);
  float a = hash21(i), b = hash21(floor(i + vec2(1.5, 0.5))), c = hash21(floor(i + vec2(0.5, 1.5))), d = hash21(floor(i + 1.5));
  return mix(mix(a, b, u.x), mix(c, d, u.x), u.y);
}
float fbm(vec2 p) { float v = 0.0; float amp = 0.5; for (int i = 0; i < 4; i++) { v += amp * valueNoise(p); p *= 2.02; amp *= 0.5; } return v; }
mat2 rotate2d(float a) { float c = cos(a), s = sin(a); return mat2(c, -s, s, c); }
vec3 srgbToLinear(vec3 c) { return pow(c, vec3(2.2)); }
vec3 linearToSrgb(vec3 c) { return pow(c, vec3(1.0 / 2.2)); }
vec4 unpremul(vec4 c) { return c.a > 0.0 ? vec4(c.rgb / c.a, c.a) : vec4(0.0); }
vec4 premul(vec4 c) { return vec4(c.rgb * c.a, c.a); }
"""
GLTYPE = {"number": "float", "int": "int", "bool": "bool", "enum": "int", "color": "vec4", "vec2": "vec2", "vec3": "vec3",
          "vec4": "vec4", "image": "sampler2D"}
BLIT = "vec4 effect(sampler2D tex, vec2 uv, vec2 r) { return texture2D(tex, uv); }"


@lru_cache(maxsize=1)
def catalogue() -> dict:
    return json.loads((RUNTIME / "effects.json").read_text("utf-8"))["effects"]


@lru_cache(maxsize=256)
def source(file: str) -> str:
    return (RUNTIME / "fx" / file).read_text("utf-8")


@lru_cache(maxsize=256)
def split_passes(text: str) -> tuple[tuple[bool, str], ...]:
    out, cur_orig, lines = [], False, []
    for line in re.split(r"\r?\n", text):
        m = re.match(r"^\s*//\s*@pass\b(.*)$", line)
        if m:
            if any(x.strip() and not x.strip().startswith("//") for x in lines):
                out.append((cur_orig, "\n".join(lines)))
            cur_orig, lines = "original" in m.group(1), []
        else:
            lines.append(line)
    out.append((cur_orig, "\n".join(lines)))
    return tuple(out)


def effect_fragment(params: dict, glsl: str, original: bool) -> str:
    uni = ""
    for n, d in (params or {}).items():
        if d.get("type") == "curve":
            uni += f"uniform vec2 u_{n}[8];\nuniform int u_{n}Count;\n"
        elif d.get("type") == "matrix":
            uni += f"uniform float u_{n}[20];\n"
        else:
            uni += f"uniform {GLTYPE.get(d.get('type'), 'float')} u_{n};\n"
        if d.get("type") == "image":
            uni += f"uniform vec2 u_{n}Size;\n"
    return (f"precision highp float;\nuniform sampler2D u_texture;\n"
            f"{'uniform sampler2D u_originalTexture;' + chr(10) if original else ''}uniform sampler2D u_mask;\n"
            f"uniform vec2 u_resolution;\nuniform float u_time;\nuniform float u_frame;\n{uni}varying vec2 v_uv;\n"
            f"{PREAMBLE}\n{glsl}\nvoid main() {{ gl_FragColor = effect(u_texture, v_uv, u_resolution); }}")


def preamble_lines(params: dict, original: bool) -> int:
    return effect_fragment(params, "\x00", original).split("\x00")[0].count("\n")


def value_of(d: dict, v, H: float):
    if v is None:
        v = d.get("default")
    t = d.get("type")
    if t == "enum":
        opts = d.get("options") or []
        return opts.index(v) if v in opts else 0
    if t == "color":
        c = parse_color(v or "#00000000") or (0, 0, 0, 0)
        return [c[0] / 255, c[1] / 255, c[2] / 255, c[3]]
    if t == "bool":
        return bool(v)
    if v is None:
        return None
    if d.get("unit") == "h":
        v = [x * H for x in v] if isinstance(v, list) else v * H
    if d.get("flip_y"):
        v = [v[0], 1 - v[1]] if isinstance(v, list) else 1 - v
    return v


def values_of(defn: dict, p: dict, H: float) -> dict:
    out = {}
    for n, d in (defn.get("params") or {}).items():
        if d.get("type") == "image":
            continue
        if d.get("type") == "curve":
            pts = list(p.get(n) if p.get(n) is not None else d.get("default"))[:8]
            out[n] = [c for pt in pts + [pts[-1]] * (8 - len(pts)) for c in pt]
            out[n + "Count"] = len(pts)
        else:
            out[n] = value_of(d, p.get(n), H)
    return out


def pad_of(defn: dict, p: dict, H: float) -> float:
    px = 0.0
    for k, f in (defn.get("pad") or {}).items():
        if k == "h":
            px += f * H
        elif k == "px":
            px += f
        else:
            d = (defn.get("params") or {}).get(k) or {}
            v = p.get(k)
            try:
                v = abs(float(v if v is not None else d.get("default") or 0))
            except (TypeError, ValueError):
                v = 0.0
            px += f * v * (H if d.get("unit") == "h" else 1)
    return px


def is_gl(defn: dict) -> bool:
    return not defn.get("css") and not defn.get("svg")


def run_chain(img: np.ndarray, steps: list[dict], time: float, frame: int) -> np.ndarray:
    count = sum(len(s["passes"]) for s in steps)
    if not count:
        return img
    c = context()
    h, w = img.shape[:2]
    c.size(w, h, img.dtype != np.uint8)
    c.put("in", img)
    cur = "in"
    for s in steps:
        orig = cur
        if any(o for o, _ in s["passes"]) and cur != "in":
            blit = c.program("#blit", effect_fragment({}, BLIT, False))
            c.draw(blit, "save", {"u_texture": cur})
            orig = "save"
        if s.get("mask") is not None:
            c.upload("mask", s["mask"])
        extra = {u: c.image(k, load) for u, (k, load) in (s.get("images") or {}).items()}
        tm, fr = s.get("time") or (time, frame)
        for i, (original, glsl) in enumerate(s["passes"]):
            p = c.program(f"{s['key']}#{i}", effect_fragment(s["params"], glsl, original),
                          own=("custom effect", s["inline"]) if s.get("inline") is not None else None)
            target = "a" if cur != "a" else "b"
            c.gl.glUseProgram(p[0])
            c.set(p, "u_resolution", [w, h])
            c.set(p, "u_time", tm)
            c.set(p, "u_frame", fr)
            for n, v in s["values"].items():
                c.set(p, "u_" + n, v)
            for u, name in extra.items():
                c.set(p, u + "Size", list(c.tsize[name]))
            c.draw(p, target, {"u_texture": cur, "u_originalTexture": orig, "u_mask": "mask", **extra})
            cur = target
    return c.take(cur)

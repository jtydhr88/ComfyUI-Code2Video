"""gl-transitions (MIT, https://github.com/gl-transitions/gl-transitions) on the ANGLE context: two full-canvas
scenes in, one out, premultiplied RGBA (as sequence.js runs them through effects.js GL.transition)."""
from __future__ import annotations

import numpy as np

from ....schema.constants import HASH_GLSL
from .context import context


def transition_fragment(glsl: str) -> str:
    return ("precision highp float;\nuniform sampler2D u_from;\nuniform sampler2D u_to;\nuniform float progress;\n"
            "uniform float ratio;\nuniform vec2 u_resolution;\nvarying vec2 v_uv;\n"
            "vec4 getFromColor(vec2 uv) { return texture2D(u_from, uv); }\n"
            "vec4 getToColor(vec2 uv) { return texture2D(u_to, uv); }\n"
            f"{HASH_GLSL}\n{glsl}\nvoid main() {{ gl_FragColor = transition(v_uv); }}")


def transition(key: str, glsl: str, a: np.ndarray, b: np.ndarray, progress: float, values: dict) -> np.ndarray:
    c = context()
    h, w = a.shape[:2]
    c.size(w, h, a.dtype != np.uint8)
    c.put("in", a)
    c.put("in2", b)
    p = c.program("tr:" + key, transition_fragment(glsl))
    c.gl.glUseProgram(p[0])
    c.set(p, "progress", progress)
    c.set(p, "ratio", w / h)
    c.set(p, "u_resolution", [w, h])
    for n, v in values.items():
        c.set(p, n, v)
    c.draw(p, "a", {"u_from": "in", "u_to": "in2"})
    return c.take("a")

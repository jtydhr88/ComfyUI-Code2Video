import numpy as np
import pytest

from code2video.render import render_frames
from code2video.schema.build import composition, entry, layer

BOTH_BACKENDS = True
W, H = 256, 128


def wrap(v):
    return np.mod(v, 4096)


def mixed(v):
    x, y, z = wrap(v * np.array([1229, 2741, 3517])[:, None, None] + 1013)
    x = wrap(x + y * z)
    y = wrap(y + z * x)
    z = wrap(z + x * y)
    v = np.stack([x, y, z])
    return v // 64 + v % 64 * 64


def expected(px, py):
    k = [np.floor(p * 4096 + 0.5).astype(np.int64) for p in (px, py)]
    (fx, nx), (fy, ny) = ((c % 4096, c // 4096) for c in k)
    v = mixed(np.stack([fx, fy, nx % 4096]))
    v = mixed(mixed(wrap(v + np.stack([ny % 4096, nx // 4096, ny // 4096]))))
    return v * 4096 + v[[1, 2, 0]]


def drawn(field):
    glsl = "vec4 effect(sampler2D tex, vec2 uv, vec2 res) { vec2 cell = floor(uv * res); " + field + " }"
    fx = entry("effect", {"name": "custom", "shader": {"glsl": glsl}})
    comp = composition([layer("background", {"fill": "#000000"}, chain=[fx])], width=W, height=H, fps=30, duration=0.2)
    return render_frames(comp, [0]).images[0][..., :3].astype(np.int64)


@pytest.mark.parametrize("at, scale, shift", [("cell", 1, 0), ("cell - 90000.0", 1, -90000), ("cell * 0.00390625 + 3.0", 1 / 256, 3),
                                              ("cell * vec2(53.0, 53.0) + 0.5", 53, 0.5)])
@pytest.mark.parametrize("part", [0, 1, 2])
def test_the_hash_gives_the_same_bits_on_every_gpu(at, scale, shift, part):
    rgb = drawn(f"float h = c2vHash({at})[{part}] * 65536.0; float low = floor(fract(h) * 256.0); h = floor(h); "
                "return vec4(floor(h / 256.0), h - floor(h / 256.0) * 256.0, low, 255.0) / 255.0;")
    x, y = np.meshgrid(np.arange(W), np.arange(H)[::-1])
    want = expected(x * scale + shift, y * scale + shift)[part]
    assert np.array_equal((rgb * [65536, 256, 1]).sum(-1), want)


def test_the_hash_is_even_and_unrelated_between_neighbours():
    h = drawn("return vec4(vec3(hash21(cell), hash22(cell)), 1.0);") / 255
    assert np.abs(h.mean((0, 1)) - 0.5).max() < 0.01 and np.abs(h.std((0, 1)) - 12 ** -0.5).max() < 0.01
    g = h[..., 0] - h[..., 0].mean()
    assert max(abs((g[:, 1:] * g[:, :-1]).mean()), abs((g[1:] * g[:-1]).mean())) < 0.03 * g.var()


@pytest.mark.parametrize("name", ["noiseDissolve", "burnDissolve", "perlinDissolve", "burnThrough"])
def test_dissolves_have_no_straight_cuts(name):
    soft = {"softness": 0.3, "edge_width": 0.0} if name == "noiseDissolve" else {"softness": 0.3} if name == "burnDissolve" else \
        {"smoothness": 0.5} if name == "perlinDissolve" else {"burn_color": "#000000"}
    seq = layer("sequence", {"transitions": [{"preset": name, "duration": 1.0, "easing": "linear", "params": soft}]},
                children=[layer("background", {"fill": c}, duration=1.0) for c in ("#000000", "#ffffff")])
    img = render_frames(composition([seq], width=960, height=540, fps=30, duration=1.0), [0.5]).images[0][..., 2].astype(int)
    limit = 90 if name == "burnThrough" else 30
    assert np.ptp(img) > 40 and max(np.abs(np.diff(img, axis=k)).max() for k in (0, 1)) <= limit

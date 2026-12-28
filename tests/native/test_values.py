import asyncio
import json

import numpy as np
import pytest

pytestmark = pytest.mark.native_only


def test_values_match_runtime():
    from code2video.render.native.values import lerp, parse_color, resolve
    assert parse_color("#3a86ff80") == (58, 134, 255, 128 / 255)
    assert parse_color("hsl(120, 100%, 25%)")[:3] == (0, 128, 0)
    assert lerp("#000000", "#ffffff", 0.5) == "rgba(128,128,128,1)"
    k = {"v": 1, "kind": "keyframes", "params": {"keys": [{"t": 0, "value": 0, "easing": "easeOutBack"},
                                                          {"t": 1, "value": 10}]}}
    assert abs(resolve(k, 0.5, {}) - 10 * (1 + 2.70158 * (-0.5) ** 3 + 1.70158 * 0.25)) < 1e-9


@pytest.mark.chrome_only
def test_easing_and_values_match_chrome_runtime():
    from code2video.render import prepare
    from code2video.render.native.values import easing_fn, resolve
    from code2video.render.renderer import Session
    from code2video.schema.constants import EASINGS
    forms = [*EASINGS, [0.4, 0, 0.2, 1], [0.7, -0.4, 0.3, 1.5], "steps(4)", "steps(3, start)", "spring(170, 12)",
             "spring(80, 20, 2)", {"lut": [0, 0.1, 0.5, 0.9, 1]}]
    xs = [i / 40 for i in range(41)]
    keys = {"v": 1, "kind": "keyframes", "params": {"keys": [
        {"t": 0, "value": "#ff000080", "easing": "easeInOutCubic"},
        {"t": 0.7, "value": "hsl(200, 80%, 40%)", "easing": [0.3, 1.4, 0.6, 1]},
        {"t": 1.3, "value": "rgba(10, 20, 30, 0.25)"}]}}
    nums = {"v": 1, "kind": "keyframes", "params": {"keys": [
        {"t": 0, "value": [0, {"v": 1, "kind": "oscillator", "params": {"frequency": 2, "amplitude": 3}}],
         "easing": "spring(120, 9)"}, {"t": 1, "value": [5, -2]}]}}
    ts = [i / 20 for i in range(31)]

    async def dump():
        comp = {"v": 1, "kind": "composition", "canvas": {"width": 64, "height": 64, "fps": 30, "duration": 1},
                "layers": []}
        async with Session(prepare(comp)) as s:
            return await s.page.evaluate(f"""(() => {{ const U = c2v.util, xs = {json.dumps(xs)};
              const e = {json.dumps(forms)}.map(f => xs.map(x => U.easingFn(f)(x)));
              const sc = {{W: 64, H: 64, values: {{}}, fps: 30}};
              const k = {json.dumps(ts)}.map(t => [U.resolve({json.dumps(keys)}, t, sc), U.resolve({json.dumps(nums)}, t, sc)]);
              return [e, k]; }})()""")
    e, k = asyncio.run(dump())
    for f, row in zip(forms, e):
        for x, y in zip(xs, row):
            assert abs(easing_fn(f)(x) - y) < 1e-12, (f, x)
    for t, (c, v) in zip(ts, k):
        assert resolve(keys, t, {}) == c, t
        assert np.allclose(resolve(nums, t, {}), v, atol=1e-12), t

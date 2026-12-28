import math

import numpy as np
import pytest

pytestmark = pytest.mark.native_only
CAM = {"fov": math.radians(35), "near": 0.1, "far": 100.0, "aspect": 16 / 9, "circle": None, "ortho": None,
       "matrix": [1, 0, 0, 0, 0, 1, 0, 0.95, 0, 0, 1, 6.3, 0, 0, 0, 1]}


def outcomes(op, passes, seconds):
    from code2video.render.workers import Worker
    top = CAM["near"] * math.tan(CAM["fov"] / 2)
    n, f = CAM["near"], CAM["far"]
    proj = [[n / (top * CAM["aspect"]), 0, 0, 0], [0, n / top, 0, 0], [0, 0, f / (n - f), n * f / (n - f)], [0, 0, -1, 0]]
    with Worker("tests.native.worker_3d_handlers:Repeat", start_timeout=120, call_timeout=120) as w:
        return w.call(op, {"cam": CAM, "inv_proj": np.linalg.inv(proj).tolist(), "passes": passes, "seconds": seconds}
                      )[0]["outcomes"]


def test_a_light_shaft_is_the_same_in_every_draw():
    aim = (3.2, -5.8, -1.8)
    beams = [{"position": [-3.2 + 1.5 * i, 5.5, 1.8], "direction": [x / math.hypot(*aim) for x in aim], "density": 0.008,
              "cos_outer": math.cos(math.radians(16)), "cos_inner": math.cos(math.radians(9)), "color": [320, 281, 229],
              "reach": 25.0, "cutoff": 0.0, "radius": 14.4} for i in range(4)]
    assert outcomes("shaft", [{"volumes": beams[:n]} for n in (1, 2, 3, 4)], 9) == [1] * 4


def test_depth_of_field_is_the_same_in_every_draw():
    assert outcomes("focus", [{"focus": 3.0, "aperture": 0.004, "maxblur": 0.02}], 40) == [1]

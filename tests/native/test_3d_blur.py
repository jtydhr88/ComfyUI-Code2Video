import numpy as np
import pytest

from tests.native.scenes import comp
from tests.native.scenes_3d import o, s3d

pytestmark = pytest.mark.native_only


@pytest.fixture(autouse=True, scope="module")
def close_worker():
    yield
    from code2video.render.native.three_d.client import POOL3D
    POOL3D.stop()


@pytest.mark.parametrize("engine", ["pygfx", "raycast"])
def test_a_blurred_edge_is_a_smooth_ramp(engine):
    from code2video.render import render_frames
    c = comp([s3d([
        o("primitive", shape="plane", size=[20, 20, 1], position=[0, -10, -6], color="#ffffff", material="basic"),
        o("camera", position=[0, 0, 5], target=[0, 0, 0], fov=35, dof=True, focus=5, aperture=0.03, max_blur=0.012)],
        tone_mapping="none", supersample=2, engine=engine)], w=1920, h=1080, duration=1.0)
    c["canvas"]["background"] = "#000000"
    img = render_frames(c, [0], backend="native").images[0][..., 1].astype(float)
    for x in (400, 960, 1501):
        ramp = np.diff(img[525:555, x])
        steep = ramp[3:-3][np.abs(img[528:551, x] - 127) < 90]
        assert len(steep) >= 6 and steep.min() > 0.5 * np.median(steep) and steep.max() < 1.8 * np.median(steep), ramp

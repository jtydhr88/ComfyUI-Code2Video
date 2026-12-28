import copy
import sys

import numpy as np
import pytest

from code2video.schema.build import composition, entry, layer
from tests.comfy_server import COMFY
from tests.native.scenes import media_dir, resolver_for
from tests.native.scenes_3d import files

if str(COMFY) not in sys.path:
    sys.path.insert(0, str(COMFY))

W, H = 320, 180


@pytest.fixture(autouse=True)
def close_worker():
    yield
    from code2video.render.native.three_d.client import POOL3D
    POOL3D.stop()


@pytest.fixture(scope="module")
def media(tmp_path_factory):
    root = tmp_path_factory.mktemp("media")
    media_dir(root)
    files(root)
    return root


def obj(kind, chain=None, **params):
    o = entry(kind, params)
    o["chain"] = chain or []
    return o


def cam(**kw):
    return obj("camera", **{"position": [0, 0, 5], "target": [0, 0, 0], "fov": 40, **kw})


def scene(*objects, bg="#000000", duration=1.0, extra=(), sid=None, **params):
    s = layer("scene3d", {"objects": list(objects), "tone_mapping": "none", **params})
    if sid:
        s["id"] = sid
    return composition([layer("background", {"fill": bg}), s, *extra], width=W, height=H, duration=duration)


def shots(c, times, media=None, engine=None):
    from code2video.render import render_frames
    if engine:
        c = copy.deepcopy(c)
        for lyr in c["layers"]:
            if lyr["kind"] == "scene3d":
                lyr["params"]["engine"] = engine
    return render_frames(c, times, backend="native", resolver=resolver_for(media) if media else None).images


def mask(img, rgb, tol=40):
    return np.abs(img[..., :3].astype(int) - np.array(rgb)).max(-1) < tol


def bbox(m):
    ys, xs = np.nonzero(m)
    return (xs.min(), ys.min(), xs.max(), ys.max()) if len(xs) else None


def box(color="#ff4040", **kw):
    return obj("primitive", shape="box", size=[0.6, 0.6, 0.6], color=color, material="basic", **kw)

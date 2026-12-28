import numpy as np
import pytest

from code2video.schema.build import composition, entry, layer
from tests.native.scenes import media_dir
from tests.native.scenes_3d import files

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
    if chain:
        o["chain"] = chain
    return o


def cam(**kw):
    return obj("camera", **{"position": [0, 0, 5], "target": [0, 0, 0], "fov": 40, **kw})


def scene(*objects, bg="#000000", duration=2.0, w=W, h=H, below=None, **params):
    lay = [layer("background", {"fill": bg})] if bg else []
    lay += below or []
    lay.append(layer("scene3d", {"objects": list(objects), "tone_mapping": "none", **params}))
    return composition(lay, width=w, height=h, duration=duration)


def shots(comp, times, resolver=None, **kw):
    from code2video.render import render_frames
    return render_frames(comp, times, backend="native", resolver=resolver, **kw).images


def near(img, rgb, tol=30):
    return np.abs(img[..., :3].astype(int) - np.array(rgb)).max(-1) < tol


def lit(img, thr=30):
    return img[..., :3].max(-1) > thr


def bbox(m):
    ys, xs = np.nonzero(m)
    return (xs.min(), ys.min(), xs.max(), ys.max()) if len(xs) else None

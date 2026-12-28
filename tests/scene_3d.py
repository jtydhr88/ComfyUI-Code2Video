import numpy as np

from code2video.render import render_frames
from code2video.schema.build import composition, entry, layer

W, H = 320, 180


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


def near(img, rgb, tol=30):
    return np.abs(img[..., :3].astype(int) - np.array(rgb)).max(-1) < tol


def lit(img, thr=30):
    return img[..., :3].max(-1) > thr


def bbox(m):
    ys, xs = np.nonzero(m)
    return (xs.min(), ys.min(), xs.max(), ys.max()) if len(xs) else None


def frames(comp, times, **kw):
    r = render_frames(comp, times, **kw)
    assert not r.page_errors, r.page_errors
    return r.images

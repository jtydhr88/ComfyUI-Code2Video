import numpy as np

from code2video.render import render_frames
from code2video.schema import validate
from code2video.schema.build import composition, entry, layer

W, H = 320, 180


def comp_of(*layers, duration=2.0, w=W, h=H, bg="#000000"):
    return composition([layer("background", {"fill": bg}), *layers], width=w, height=h, duration=duration)


def tr(**k):
    return entry("transform", k)


def ref(lid, measure, **k):
    return {"v": 1, "kind": "ref", "params": {"layer": lid, "measure": measure, **k}}


def errors(comp):
    return [i.text() for i in validate(comp).errors]


def shots(comp, times):
    return [img[..., :3].astype(int) for img in render_frames(comp, times).images]


def ink(img, thr=100):
    return img.max(-1) > thr


def box(m):
    ys, xs = np.nonzero(m)
    return (xs.min(), ys.min(), xs.max(), ys.max()) if len(xs) else None

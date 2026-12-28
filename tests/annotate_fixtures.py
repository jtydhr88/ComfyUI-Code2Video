import numpy as np

from code2video.render import render_frames
from code2video.schema.build import composition, layer

W, H = 640, 360


def comp_of(*layers, duration=3.0, w=W, h=H, bg="#000000"):
    return composition([layer("background", {"fill": bg}), *layers], width=w, height=h, duration=duration)


def near(img, rgb, tol=40):
    return np.abs(img[..., :3].astype(int) - np.array(rgb)).max(-1) < tol


def frames_of(comp, times, **kw):
    return [np.asarray(i) for i in render_frames(comp, times, **kw).images]

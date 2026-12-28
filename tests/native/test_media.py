from fractions import Fraction

import av
import numpy as np
import pytest

from code2video.schema.build import composition, entry, keyframes, layer
from tests.media_fixtures import make_video, read_code

pytestmark = pytest.mark.native_only

W, H = 192, 108
BG = layer("background", {"fill": {"type": "linear", "angle": 120, "stops": [[0, "#203060"], [1, "#802040"]]}})


def comp_of(*layers, duration=1.0, w=W, h=H, **kw):
    return composition([BG, *layers], width=w, height=h, fps=30, duration=duration, **kw)


def shot(comp, times, resolver=None):
    from code2video.render import render_frames
    return render_frames(comp, times, backend="native", resolver=resolver).images


def session(comp, resolver=None):
    from code2video.render import prepare
    from code2video.render.native import NativeSession
    from code2video.render.native.thread import call
    s = call(NativeSession, prepare(comp, resolver=resolver))
    return s, (lambda f: call(s.frame, f))


def test_shape_mask_feather_invert_and_keyframes():
    def full(*c):
        return comp_of(layer("background", {"fill": "#ffffff"}, chain=list(c)))
    sharp = shot(full(entry("mask", {"shape": "ellipse", "width": 0.5, "height": 0.5})), [0.5])[0][..., 0].astype(int)
    soft = shot(full(entry("mask", {"shape": "ellipse", "width": 0.5, "height": 0.5, "feather": 0.05})), [0.5])[0][..., 0]
    inv = shot(full(entry("mask", {"shape": "ellipse", "width": 0.5, "height": 0.5, "invert": True})), [0.5])[0][..., 0]
    bgc = shot(comp_of(), [0.5])[0][..., 0].astype(int)
    assert sharp[54, 96] == 255 and abs(sharp[5, 5] - bgc[5, 5]) <= 1, (sharp[54, 96], sharp[5, 5])
    assert inv[54, 96] < 200 and inv[5, 5] == 255
    edge = np.abs(sharp[54, :] - bgc[54, :]) > 2
    soft_edge = (soft[54, :].astype(int) > bgc[54, :] + 10) & (soft[54, :] < 245)
    assert soft_edge.sum() > (edge & (sharp[54, :] < 245)).sum() + 4
    grow = comp_of(layer("background", {"fill": "#ffffff"}, chain=[entry("mask", {
        "shape": "rect", "width": keyframes((0, 0.1), (1, 1))})]))
    a, b = shot(grow, [0, 0.9])
    assert (a[54, :, 0] == 255).sum() < 40 and (b[54, :, 0] == 255).sum() > 150


def test_mask_shapes_rotation_and_animate_by_id():
    def masked(**p):
        e = entry("mask", {"width": 0.5, "height": 0.5, **p})
        return comp_of(layer("background", {"fill": "#ffffff"}, chain=[e]))
    white = lambda im: im[..., :3].min(-1) > 250  # noqa: E731
    rect, rr = shot(masked(), [0])[0], shot(masked(shape="roundedRect", radius=0.1), [0])[0]
    assert white(rect)[28, 49] and not white(rr)[28, 49] and white(rr)[54, 96]
    tri = shot(masked(shape="path", path="M0.5 0 L1 1 L0 1 Z"), [0])[0]
    assert white(tri)[75, 96] and not white(tri)[30, 60]
    rot = shot(masked(width=0.8, height=0.1, rotation=90), [0])[0]
    ys, xs = np.nonzero(white(rot))
    assert np.ptp(ys) > 60 and np.ptp(xs) < 25
    grow = layer("background", {"fill": "#ffffff"}, chain=[
        {"v": 1, "kind": "mask", "id": "m", "params": {"shape": "rect", "width": 0.1}},
        entry("animate", {"property": "@m.width", "value": keyframes((0, 0.1), (1, 1))})])
    a, b = shot(comp_of(grow), [0, 0.9])
    assert (a[54, :, 0] == 255).sum() < 40 and (b[54, :, 0] == 255).sum() > 150


def test_track_matte_alpha_luma_invert():
    matte = layer("shape", {"width": 0.5, "height": 1, "fill": "#808080"}, chain=[entry("transform", {"x": 0.25})])

    def red(**p):
        return comp_of(layer("background", {"fill": "#ff0000"}, chain=[entry("mask", {"mode": "layer", "source": matte,
                                                                                       **p})]))
    alpha, luma, inv = (shot(red(**p), [0.5])[0].astype(int) for p in ({}, {"matte": "luma"}, {"invert": True}))
    assert alpha[54, 40, 0] == 255 and alpha[54, 150, 0] < 140
    assert 110 < luma[54, 40, 0] < 170, luma[54, 40]
    assert inv[54, 40, 0] < 140 and inv[54, 150, 0] == 255


def test_track_matte_is_in_parent_space():
    band = layer("shape", {"width": 1, "height": 0.2, "fill": "#ffffff"})
    sq = layer("shape", {"width": 0.4, "height": 0.7, "fill": "#00ff00"}, chain=[
        entry("transform", {"rotation": 30}), entry("mask", {"mode": "layer", "source": band})])
    img = shot(comp_of(sq), [0])[0]
    g = (img[..., 1] > 200) & (img[..., 0] < 80)
    ys = np.nonzero(g.any(1))[0]
    assert ys.min() >= 54 - 11 - 1 and ys.max() <= 54 + 11 + 1 and g.sum() > 300, (ys.min(), ys.max(), g.sum())


def test_image_mask(resolver):
    from PIL import Image
    a = np.zeros((20, 40, 4), np.uint8)
    a[:, :20] = 255
    Image.fromarray(a).save(resolver.roots["input"] / "m.png")
    comp = comp_of(layer("background", {"fill": "#00ff00"}, chain=[entry("mask", {"mode": "image",
                                                                                  "src": "input:m.png"})]))
    img = shot(comp, [0.5], resolver)[0]
    assert img[54, 30, 1] == 255 and img[54, 160, 1] < 120, (img[54, 30], img[54, 160])
    luma = np.zeros((20, 40, 3), np.uint8)
    luma[:, 20:] = 255
    Image.fromarray(luma).save(resolver.roots["input"] / "l.png")
    comp = comp_of(layer("background", {"fill": "#00ff00"}, chain=[entry("mask", {
        "mode": "image", "src": "input:l.png", "matte": "luma"})]))
    img = shot(comp, [0.5], resolver)[0]
    assert img[54, 160, 1] == 255 and img[54, 30, 1] < 120


def _matte_video(path, n=30, fps=30, w=320, h=180):
    with av.open(str(path), "w") as c:
        s = c.add_stream("libx264", rate=Fraction(fps))
        s.width, s.height, s.pix_fmt = w, h, "yuv420p"
        s.options = {"crf": "1"}
        for i in range(n):
            img = np.zeros((h, w, 3), np.uint8)
            if i % 2 == 0:
                img[:, : w // 2] = 255
            else:
                img[:, w // 2:] = 255
            f = av.VideoFrame.from_ndarray(img, format="rgb24")
            f.pts = i
            for p in s.encode(f):
                c.mux(p)
        for p in s.encode():
            c.mux(p)


def near(img, rgb, tol):
    return (np.abs(img[..., :3].astype(int) - rgb).max(-1) <= tol)


@pytest.mark.parametrize("invert", [False, True])
def test_video_matte_is_frame_aligned(resolver, invert):
    make_video(resolver.roots["input"] / "v.mp4", w=640, h=360, seconds=1.0)
    _matte_video(resolver.roots["input"] / "m.mp4")
    vid = layer("video", {"src": "input:v.mp4"}, chain=[entry("videoMatte", {"src": "input:m.mp4", "invert": invert})],
                duration=1.0)
    comp = composition([layer("background", {"fill": "#ff00ff"}), vid], width=640, height=360, fps=30, duration=1.0)
    s, frame = session(comp, resolver)
    for f in (0, 1, 2, 7, 6, 13):
        img = frame(f)
        magenta = near(img, (255, 0, 255), 20)
        left, right = magenta[:, :300].mean(), magenta[:, 340:].mean()
        if (f % 2 == 0) != invert:
            assert left < 0.02 and right > 0.98, (f, left, right)
            assert read_code(img) & 1 == f % 2
        else:
            assert left > 0.98 and right < 0.02, (f, left, right)
    from code2video.render.native.thread import call
    assert call(s.check_determinism)["mismatches"] == []


def test_video_matte_follows_time_remap(resolver):
    make_video(resolver.roots["input"] / "v.mp4", w=640, h=360, seconds=1.0)
    _matte_video(resolver.roots["input"] / "m.mp4")
    vid = layer("video", {"src": "input:v.mp4"}, duration=1.0, chain=[
        entry("videoMatte", {"src": "input:m.mp4"}), entry("timeRemap", {"reverse": True})])
    comp = composition([layer("background", {"fill": "#ff00ff"}), vid], width=640, height=360, fps=30, duration=1.0)
    _, frame = session(comp, resolver)
    for f in (0, 3, 10):
        img = frame(f)
        src = 29 - f
        magenta = near(img, (255, 0, 255), 20)
        left = magenta[:, :300].mean()
        assert (left < 0.02) == (src % 2 == 0), (f, left)


def test_camera_on_group_with_masked_layers():
    W2, H2 = 320, 180
    disc = layer("shape", {"shape": "ellipse", "width": 0.3, "height": 0.5, "fill": "#ffd166"},
                 chain=[entry("transform", {"x": 0.3, "y": 0.5, "depth": 1.0}),
                        entry("mask", {"shape": "rect", "width": 1.0, "height": 0.5, "y": 0.25})])
    fill = layer("background", {"fill": "#00f5d4"}, chain=[
        entry("mask", {"mode": "layer", "source": layer("text", {"text": "CAM", "size": 0.35, "weight": 900},
                                                          chain=[entry("transform", {"x": 0.7})])})])
    for parallax in (False, True):
        grp = layer("group", {}, children=[disc, fill], chain=[
            entry("camera", {"preset": "pushIn", "amount": 0.3, "parallax": parallax})])
        c = composition([layer("background", {"fill": "#000000"}), grp], width=W2, height=H2, duration=2.0)
        f = dict(zip((0, 59), shot(c, [0, 59 / 30])))
        yellow = [np.nonzero((f[n][..., 0] > 200) & (f[n][..., 2] < 140))[0] for n in (0, 59)]
        assert all(len(y) > 100 for y in yellow), parallax
        assert yellow[0].max() < 0.52 * H2, (parallax, yellow[0].max() / H2)
        teal = [int(((f[n][..., 1] > 200) & (f[n][..., 2] > 180) & (f[n][..., 0] < 100)).sum()) for n in (0, 59)]
        assert teal[0] > 300 and teal[1] > teal[0] * 1.15, (parallax, teal)


def test_check_walks_track_matte_sources():
    from code2video.render.native.check import uncovered
    src = layer("group", {}, children=[layer("code", {"code": "THREE"}), layer("text", {"text": "ok"})])
    c = comp_of(layer("background", {"fill": "#fff"}, chain=[entry("mask", {"mode": "layer", "source": src})]))
    assert [(i["path"], i["what"]) for i in uncovered(c)] == [("1/m0/0", "code that uses three.js")]


def test_masks_order_independent_and_static_layer_stays(resolver):
    from tests.native import harness as Hn
    make_video(resolver.roots["input"] / "v.mp4", w=640, h=360, seconds=1.0)
    _matte_video(resolver.roots["input"] / "m.mp4")
    keep = layer("shape", {"width": 0.2, "height": 0.3, "fill": "#ffffff"}, chain=[entry("transform", {"x": 0.12,
                                                                                                      "y": 0.2})])
    mover = layer("background", {"fill": "#ffd166"}, chain=[
        entry("mask", {"shape": "ellipse", "width": keyframes((0, 0.2), (1, 0.6)), "feather": 0.02}),
        entry("mask", {"mode": "layer", "matte": "luma", "source": layer("text", {"text": "AB", "size": 0.4},
                                                                           chain=[entry("transform", {
                                                                               "x": keyframes((0, 0.3), (1, 0.7))})])})])
    vid = layer("video", {"src": "input:v.mp4", "width": 0.4, "height": 0.4}, duration=1.0,
                chain=[entry("transform", {"x": 0.75, "y": 0.75}), entry("videoMatte", {"src": "input:m.mp4"})])
    comp = comp_of(keep, mover, vid, w=320, h=180)
    _, frame = session(comp, resolver)
    picks = [0, 5, 11, 17, 23, 29]
    assert Hn.order_independent(frame, picks, lambda: session(comp, resolver)[1]) == []
    imgs = [frame(f) for f in picks]
    assert Hn.static_region_changes(imgs, (6, 10, 50, 25)) == 0


def test_mask_sits_in_chain_order_among_effects():
    m = entry("mask", {"shape": "rect", "width": 0.6, "height": 1.0})
    blur = entry("effect", {"name": "blur", "radius": 0.04})
    box = {"shape": "rect", "width": 0.4, "height": 0.8, "fill": "#ffffff"}
    black = layer("background", {"fill": "#000000"})

    def edge(chain):
        lay = layer("shape", box, chain=[entry("transform", {"x": 0.5, "y": 0.5}), *chain])
        img = shot(composition([black, lay], width=W, height=H, fps=30, duration=0.2), [0.0])[0]
        row = img[H // 2, :, 0].astype(int)
        return int(((row > 20) & (row < 235)).sum())
    soft, sharp, only, gl = edge([m, blur]), edge([blur, m]), edge([m]), edge([m, entry("effect", {"name": "vignette"}),
                                                                            blur])
    assert sharp <= 4 and only <= 4, (sharp, only)
    assert soft >= 12 and gl >= 12, (soft, gl)



def test_posterize_steps_the_content_clock():
    from code2video.render import render_frames
    from tests.native.scenes_media import posterize
    ts = [0.1, 2 / 15, 2 / 15, 1 / 6, 0.5]
    im = [np.asarray(i).astype(int) for i in render_frames(posterize(None), ts, backend="native").images]
    h = im[0].shape[0] // 2
    assert np.abs(im[0][:h] - im[1][:h]).max() == 0 and np.abs(im[1][:h] - im[2][:h]).max() == 0
    assert np.abs(im[2][:h] - im[3][:h]).max() > 0
    assert np.abs(im[0][h:] - im[3][h:]).max() == 0 and np.abs(im[3][h:] - im[4][h:]).max() > 0

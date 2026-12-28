import numpy as np
import pytest

from code2video.schema.build import composition, entry, keyframes, layer
from tests.media_fixtures import make_video, read_code

pytestmark = pytest.mark.native_only

W, H = 320, 180


def comp_of(*layers, duration=2.0, w=W, h=H, **kw):
    return composition([layer("background", {"fill": "#000000"}), *layers], width=w, height=h, duration=duration, **kw)


def frames(comp, times, resolver=None):
    from code2video.render import render_frames
    return render_frames(comp, times, backend="native", resolver=resolver).images


def centroid(img, thr=128):
    ys, xs = np.nonzero(img[..., :3].max(-1) > thr)
    return (xs.mean(), ys.mean(), len(xs)) if len(xs) else (None, None, 0)


def dot(chain, fill="#ffffff", size=0.06):
    return layer("shape", {"shape": "ellipse", "width": size, "height": size * W / H, "fill": fill}, chain=chain)


def vid(chain, **kw):
    return layer("video", {"src": "input:v.mp4", "fit": "fill"}, chain=chain, **kw)


REMAPS = {
    "speed2": (lambda: vid([entry("timeRemap", {"speed": 2})], duration=1.5), 1.5, lambda i: 2 * i),
    "reverse": (lambda: vid([entry("timeRemap", {"reverse": True})], duration=3), 3, lambda i: 89 - i),
    "hold": (lambda: vid([entry("timeRemap", {"curve": keyframes((0, 1.0))})], duration=3), 3, lambda i: 30),
    "offset": (lambda: vid([entry("timeRemap", {"offset": 0.5})], duration=2), 2, lambda i: i + 15),
    "inGroup": (lambda: layer("group", {}, children=[vid([])], duration=1.5,
                              chain=[entry("timeRemap", {"speed": 2})]), 1.5, lambda i: 2 * i),
    "trimSpeed": (lambda: layer("video", {"src": "input:v.mp4", "fit": "fill", "trim_start": 0.5},
                                chain=[entry("timeRemap", {"speed": 1.5})], duration=1.5), 1.5, lambda i: 15 + (3 * i) // 2),
}


@pytest.mark.parametrize("name", list(REMAPS))
def test_time_remap_video_frame_exact(resolver, name):
    make_video(resolver.roots["input"] / "v.mp4", seconds=3.0)
    build, dur, want = REMAPS[name]
    comp = composition([build()], width=640, height=360, fps=30, duration=dur)
    n = round(dur * 30)
    imgs = frames(comp, [f / 30 for f in range(n)], resolver)
    got = [read_code(i) for i in imgs]
    exp = [min(want(f), 89) for f in range(n)]
    assert got == exp, (name, [(f, g, e) for f, (g, e) in enumerate(zip(got, exp)) if g != e][:10])


def test_time_remap_curve_frame_exact(resolver):
    import math
    from code2video.render.native.values import resolve
    make_video(resolver.roots["input"] / "v.mp4", seconds=3.0)
    curve = keyframes((0, 0), (1, 0.5, "easeInOutSine"), (2, 2.5), (3, 1.0))
    comp = composition([vid([entry("timeRemap", {"curve": curve})], duration=3)], width=640, height=360, fps=30,
                       duration=3)
    got = [read_code(i) for i in frames(comp, [f / 30 for f in range(90)], resolver)]
    exp = [min(max(math.floor(min(resolve(curve, f / 30, {}), 3 - 0.5 / 30) * 30 + 1e-6), 0), 89) for f in range(90)]
    assert got == exp, [(f, g, e) for f, (g, e) in enumerate(zip(got, exp)) if g != e][:10]


def test_time_remap_under_motion_blur_subframes(resolver):
    from code2video.render.native import NativeSession
    from code2video.render.native.thread import call
    from code2video.render import prepare
    make_video(resolver.roots["input"] / "v.mp4", seconds=3.0)
    for remap, check in (({"curve": 1.0}, lambda f, c: c == 30), ({"reverse": True}, None)):
        comp = composition([vid([entry("timeRemap", remap)], duration=3)], width=640, height=360, fps=30, duration=3)
        comp["canvas"]["motion_blur"] = {"samples": 4, "shutter": 180}
        s = call(NativeSession, prepare(comp, resolver=resolver))
        codes = [read_code(call(s._frame, 40 + o)) for o in s.blur]
        if check:
            assert all(check(40, c) for c in codes), codes
        else:
            assert codes == [int(np.floor(49 - o + 1e-6)) for o in s.blur], (codes, s.blur)
            assert len(set(codes)) == 2, codes


def test_time_remap_precomp():
    inner = composition([layer("background", {"fill": "#000000"}),
                         dot([entry("transform", {"x": keyframes((0, 0.1), (2, 0.9)), "y": 0.5})])],
                        width=W, height=H, duration=2)
    pc = layer("precomp", {"composition": inner}, chain=[entry("timeRemap", {"reverse": True})])
    xs = [centroid(i)[0] / W for i in frames(comp_of(pc), [0, 1, 1.9])]
    assert xs[0] > 0.85 and abs(xs[1] - 0.5) < 0.03 and xs[2] < 0.15, xs


def test_motion_path_arc_length_and_orient():
    path = "M 0.1 0.8 C 0.3 0.0, 0.7 0.0, 0.9 0.8"
    pts, angles = [], []
    for q in (0.0, 0.25, 0.5, 0.75, 1.0):
        bar = layer("shape", {"width": 0.15, "height": 0.02, "fill": "#ffffff"},
                    chain=[entry("motionPath", {"path": path, "progress": q, "auto_orient": True})])
        img = frames(comp_of(bar, w=640, h=360, duration=1), [0])[0]
        ys, xs = np.nonzero(img[..., 0] > 128)
        pts.append((xs.mean(), ys.mean()))
        _, v = np.linalg.eigh(np.cov(np.stack([xs - xs.mean(), ys - ys.mean()])))
        angles.append(np.degrees(np.arctan2(v[1, 1], v[0, 1])) % 180)
    assert abs(pts[0][0] - 64) < 2 and abs(pts[0][1] - 288) < 2 and abs(pts[4][0] - 576) < 2
    gaps = [np.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]) for i in range(4)]
    assert max(gaps) / min(gaps) < 1.15, gaps
    assert abs(angles[0] - (180 - 66.04)) < 3 and (angles[2] < 2 or angles[2] > 178) and abs(angles[4] - 66.04) < 3


def test_motion_path_points_closed_loop():
    from code2video.render.native.kinds.motion import along, path_table
    import json
    pts = [[0.15, 0.3], [0.5, 0.15], [0.85, 0.3], [0.5, 0.55]]
    tab = path_table(json.dumps([None, pts, True, True, 640.0, 360.0]))
    x0, y0, _ = along(tab, 0.0)
    x1, y1, _ = along(tab, 1.0)
    assert abs(x0 - 96) < 1e-6 and abs(y0 - 108) < 1e-6 and abs(x1 - x0) < 0.5 and abs(y1 - y0) < 0.5
    two = path_table(json.dumps(["M 0 0 L 0.5 0 M 0 1 L 0.5 1", [], True, False, 100.0, 100.0]))
    assert abs(two[0] - 100) < 1e-6 and along(two, 0.25)[:2] == pytest.approx((25, 0)) and \
        along(two, 0.75)[:2] == pytest.approx((25, 100))


def test_camera_pan_zoom_parallax():
    kids = [dot([entry("transform", {"x": 0.3, "y": 0.5, "depth": 0})], "#ff0000"),
            dot([entry("transform", {"x": 0.7, "y": 0.5, "depth": 1})], "#00ff00")]
    still = frames(comp_of(layer("group", {}, children=kids)), [0])[0]
    cam = layer("group", {}, children=kids, chain=[entry("camera", {"x": 0.6, "zoom": 2, "parallax": True})])
    img = frames(comp_of(cam), [0])[0]

    def red(im):
        return centroid(np.where((im[..., 0] > 128)[..., None] & (im[..., 1] < 100)[..., None], im, 0))

    def green(im):
        return centroid(np.where((im[..., 1] > 128)[..., None] & (im[..., 0] < 100)[..., None], im, 0))
    g0, r1, g1 = green(still), red(img), green(img)
    assert r1[2] == 0 or r1[0] < 5
    assert abs(g1[0] / W - 0.725) < 0.01 and g1[2] > g0[2] * 1.8, (g0, g1)
    flat = layer("group", {}, children=kids, chain=[entry("camera", {"rotation": 90})])
    rot = frames(comp_of(flat, w=360, h=360), [0])[0]
    assert abs(red(rot)[1] - (180 + 0.2 * 360)) < 3 and abs(red(rot)[0] - 180) < 3


def test_camera_shake_is_seeded_and_moves():
    from types import SimpleNamespace
    from code2video.render.native.kinds.motion import view
    from code2video.render.native.values import kind_defaults
    p = {**kind_defaults("chain", "camera"), "shake": 0.05, "shake_rotation": 4, "seed": 3}
    at = [view(p, SimpleNamespace(t=t, duration=2.0, W=320.0, H=180.0)) for t in (0.0, 0.1, 0.55, 0.55)]
    assert at[0]["panX"] == 0 and at[0]["rotation"] == 0
    assert at[2] == at[3] and at[1]["panX"] != at[2]["panX"] and abs(at[2]["panY"]) < 0.05 * 180 * 1.5


def test_remap_camera_path_order_independent():
    from tests.native import harness as Hn
    from code2video.render.native import NativeSession
    from code2video.render.native.thread import call
    from code2video.render import prepare
    grp = layer("group", {}, children=[
        dot([entry("transform", {"x": 0.3, "y": 0.4, "depth": 1})]),
        dot([entry("motionPath", {"points": [[0.1, 0.9], [0.5, 0.5], [0.9, 0.9]], "auto_orient": True})], "#ff0000")],
        chain=[entry("camera", {"preset": "pushIn", "shake": 0.02, "shake_rotation": 3, "parallax": True}),
               entry("timeRemap", {"curve": keyframes((0, 0), (1, 2.5, "easeInOutSine"), (3, 0.5))})])
    comp = comp_of(grp, duration=3)

    def fresh():
        s = call(NativeSession, prepare(comp))
        return lambda f: call(s.frame, f)
    assert Hn.order_independent(fresh(), [0, 13, 29, 44, 61, 77, 89], fresh) == []

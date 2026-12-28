from __future__ import annotations

import cv2
import numpy as np

from tests.bench_harness import Piece, comfy  # noqa: F401
from tests.test_bench_api_e import box, chain, comfy_e, finish, hide_scene, is3d, keep_layers, no_catcher  # noqa: F401

BOTH_BACKENDS = True


def callouts(v):
    return v["class_type"] in ("C2V_CalloutLayer", "C2V_3DScene")


def ink(img, bg, tol=18):
    return np.abs(img.astype(int) - np.asarray(bg)).max(-1) > tol


def touching(lab, obj) -> list[bool]:
    dots = cv2.morphologyEx(lab.astype(np.uint8), cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)))
    n, cc = cv2.connectedComponents(dots)
    grown = cv2.dilate(obj.astype(np.uint8), np.ones((7, 7), np.uint8)) > 0
    return [bool((grown & (cc == k)).any()) for k in range(1, n)]


def test_b41_teardown_3d(comfy_e, tmp_path):
    P = Piece(comfy_e, "b41_teardown_3d", tmp_path)
    P.render()
    only = chain(keep_layers(is3d, "#000000"), no_catcher)
    ts = [1.0, 7.0, 9.0, 10.5, 19.5]
    st, _ = P.stills(ts, edit=only)
    h = {t: (lambda b: b[3] - b[2])(box(st[t].max(-1) > 12)) for t in ts}
    P.crit(1, h[7.0] >= 1.6 * h[1.0] and abs(h[19.5] - h[1.0]) <= 0.12 * h[1.0],
           f"exploded view: model height {h[1.0]} px at 1.0 s, {h[7.0]} px at 7.0 s, {h[19.5]} px at 19.5 s")
    lab, _ = P.stills([9.0, 10.5], edit=chain(keep_layers(callouts, "#000000"), hide_scene))
    touch = {t: touching(lab[t].min(-1) > 200, st[t].max(-1) > 12) for t in (9.0, 10.5)}
    P.crit(2, all(all(v) and len(v) >= 4 for v in touch.values()),
           f"labels start on the parts: label dots on the model {touch}")
    d = float(np.abs(lab[9.0].astype(int) - lab[10.5].astype(int)).mean())
    P.crit(3, d > 0.05, f"labels move with the turning model: label layers 9.0 / 10.5 s differ by {d:.3f}")
    P.crit("S3", None, "the model turns for the whole piece")
    P.shared([2.0, 9.5, 13.5])
    ref = "../videos-long/L17-branch-hdd.mp4"
    finish(P, [(1.0, ref, 20.0, "assembled"), (5.0, ref, 22.0, "parts apart"), (9.5, ref, 157.5, "labels on parts"),
               (13.5, ref, 160.0, "close-up"), (17.5, ref, 28.0, "back together")])


def test_b42_robot_hierarchy_3d(comfy_e, tmp_path):
    P = Piece(comfy_e, "b42_robot_hierarchy_3d", tmp_path)
    P.render()
    only = chain(keep_layers(is3d, "#000000"), no_catcher)
    st, _ = P.stills([0.5, 3.0, 1.2, 1.65, 4.8, 7.0], edit=only)
    m = {t: st[t].max(-1) > 12 for t in st}
    cx = {t: (lambda b: (b[0] + b[1]) / 2)(box(m[t])) for t in (0.5, 3.0)}
    a, b = m[1.2], m[1.65]
    ba, bb = box(a), box(b)
    shift = np.roll(a, (bb[2] - ba[2], bb[0] - ba[0]), (0, 1))
    iou = float((shift & b).sum() / max((shift | b).sum(), 1))
    P.crit(1, cx[3.0] - cx[0.5] > 150 and iou < 0.9,
           f"the dog walks (centre {cx[0.5]:.0f} -> {cx[3.0]:.0f} px) while its legs move inside it (silhouette IoU after "
           f"aligning the boxes {iou:.2f})")
    def knee_only(q):
        for v in q.values():
            if v["class_type"] in ("C2V_3DPrimitive", "C2V_3DInstances") and not str(v["inputs"].get("name", "")).startswith("k"):
                v["inputs"]["opacity"] = 0.0
    kp, _ = P.stills([4.8, 7.0], edit=chain(only, knee_only))
    blobs = {t: cv2.connectedComponents((kp[t].max(-1) > 12).astype(np.uint8))[0] - 1 for t in (4.8, 7.0)}
    P.crit(2, blobs[7.0] > blobs[4.8], f"knee parts come apart: separate pieces {blobs}")
    ov, _ = P.stills([3.5, 4.5, 7.0], edit=chain(keep_layers(callouts, "#000000"), hide_scene))
    orange = {t: int((np.abs(ov[t].astype(int) - [0xff, 0x9a, 0x3c]).max(-1) < 60).sum()) for t in (3.5, 4.5)}
    P.crit(3, orange[3.5] == 0 and orange[4.5] > 300, f"knee ring highlight: orange px {orange}")
    touch = touching(ov[7.0].min(-1) > 200, m[7.0])
    P.crit(4, len(touch) >= 4 and all(touch), f"part label dots on the parts at 7.0 s: {touch}")
    P.crit("S3", None, "the legs or the camera move for the whole piece")
    P.shared([1.0, 6.5, 11.0])
    finish(P, [(1.0, "libtv-robodog.mp4", 1.0, "robot"), (4.5, "libtv-robodog.mp4", 3.0, "knee highlight"),
               (7.0, "libtv-robodog.mp4", 5.0, "parts apart, labels"), (9.6, "libtv-robodog.mp4", 9.0, "leg bends"),
               (11.5, "libtv-robodog.mp4", 19.0, "walks again")])


def test_g_assets_are_current(tmp_path):
    from tests.bench_media_g import ASSETS, write_bench_media_g
    for p in write_bench_media_g(tmp_path):
        assert (ASSETS / p.name).read_bytes() == p.read_bytes(), f"{p.name}: run python -m tests.bench_media_g"

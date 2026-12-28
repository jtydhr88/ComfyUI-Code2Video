from __future__ import annotations

import copy
import json
from pathlib import Path

import av
import cv2
import numpy as np
from PIL import Image

from tests.bench_harness import Piece, comfy  # noqa: F401
from tests.bench_pairs import ASSETS, _is, _reaches, comfy_b, finish  # noqa: F401

BOTH_BACKENDS = True


def sharpness(img: np.ndarray, region: np.ndarray) -> float:
    g = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY).astype(np.float32)
    lap = cv2.Laplacian(g, cv2.CV_32F)
    inner = cv2.erode(region.astype(np.uint8), np.ones((9, 9), np.uint8)) > 0
    return float(np.abs(lap[inner]).mean()) if inner.any() else 0.0


def centre_shift(a: np.ndarray, b: np.ndarray, valid: np.ndarray) -> float:
    k = 4
    small = lambda x: cv2.resize(cv2.cvtColor(x, cv2.COLOR_RGB2GRAY), None, fx=1 / k, fy=1 / k,  # noqa: E731
                                 interpolation=cv2.INTER_AREA).astype(np.float32)
    m = cv2.resize(cv2.erode(valid.astype(np.uint8), np.ones((9, 9), np.uint8)), None, fx=1 / k, fy=1 / k,
                   interpolation=cv2.INTER_NEAREST)
    warp = np.eye(2, 3, dtype=np.float32)
    _, warp = cv2.findTransformECC(small(a), small(b), warp, cv2.MOTION_AFFINE,
                                   (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 200, 1e-6), m, 5)
    c = np.array([a.shape[1] / 2 / k, a.shape[0] / 2 / k, 1.0])
    return float(np.hypot(*(warp @ c - c[:2]))) * k


def _upstream(q: dict, k: str, cls: str) -> bool:
    while True:
        v = q[k]
        if v["class_type"] == cls:
            return True
        nxt = v["inputs"].get("layer") or v["inputs"].get("target")
        if not isinstance(nxt, list):
            return False
        k = nxt[0]


def _video_frames(path: Path, idx, size=(1920, 1080)) -> dict[int, np.ndarray]:
    out, want = {}, set(idx)
    with av.open(str(path)) as c:
        for i, f in enumerate(c.decode(video=0)):
            if i in want:
                a = f.to_ndarray(format="rgb24")
                y = (a.shape[0] - size[1]) // 2
                out[i] = a[y:y + size[1], :size[0]]
    return out


def test_b16_text_behind(comfy_b, tmp_path):
    P = Piece(comfy_b, "b16_text_behind", tmp_path)
    clip = P.render()
    q = P.prompt
    grid = next(k for k, v in q.items() if v["class_type"] == "C2V_BeatGrid")
    probe = {k: q[k] for k in q if _reaches(q, grid, lambda v, k=k: v is q[k])}
    probe["990"] = {"class_type": "PreviewAny", "inputs": {"source": [grid, 0]}}
    beats = json.loads(P.comfy.run(probe)["outputs"]["990"]["text"][0])
    fps = 24
    shot1 = next(k for k, v in q.items() if v["class_type"] == "C2V_Group" and v["inputs"].get("duration") == 5.0
                 and any(_reaches(q, x[0], _is("C2V_Stagger")) for n, x in v["inputs"].items() if n.startswith("layers.")))
    subj = _is("LoadVideo", file="c2v_text_behind_1_matte.mp4")
    word_t = [2.5, 3.0, 3.5, 4.0, 4.5]

    def keep_only(test, bg="#ff00ff"):
        def edit(e):
            main = next(k for k, v in e.items() if v["class_type"] == "C2V_Composition")
            e[main]["inputs"]["background"] = bg
            g = e[shot1]["inputs"]
            keys = [k for k in g if k.startswith("layers.")]
            kept = [g[k] for k in sorted(keys, key=lambda k: int(k[12:])) if test(e, g[k][0])]
            for k in keys:
                del g[k]
            for i, v in enumerate(kept):
                g[f"layers.layer{i}"] = v
        return edit
    full, _ = P.stills(word_t)
    word_only, _ = P.stills(word_t, edit=keep_only(lambda e, k: _reaches(e, k, _is("C2V_Stagger"))))
    subj_only, _ = P.stills(word_t, edit=keep_only(lambda e, k: e[k]["class_type"] == "C2V_Effect"))
    mattes = _video_frames(ASSETS / "c2v_text_behind_1_matte.mp4", range(0, 121))
    hidden = shown = wrong = 0
    word_rgb = np.array([0xff, 0x5a, 0x1f])
    for t in word_t:
        glyph = cv2.erode((np.abs(word_only[t].astype(int) - (255, 0, 255)).max(-1) > 40).astype(np.uint8),
                          np.ones((5, 5), np.uint8)) > 0
        m = mattes[round(t * fps)][..., 0] / 255.0
        on = glyph & (m > 0.95)
        off = glyph & cv2.erode((m < 0.05).astype(np.uint8), np.ones((15, 15), np.uint8)).astype(bool)
        f = full[t].astype(int)
        hidden += int((np.abs(f[on] - word_rgb).max(-1) < 30).sum())
        shown += int(off.sum())
        wrong += int((np.abs(f[off] - word_rgb).max(-1) >= 30).sum())
    P.crit(1, hidden == 0 and shown > 10000 and wrong <= 0.001 * shown,
           f"5 frames 2.5-4.5 s: word-coloured px where the matte is 1: {hidden}; word glyph px off the subject {shown}, "
           f"{wrong} of them not the word colour (lossless)")
    xor = {}
    for d in (-1, 0, 1):
        tot = 0
        for t in word_t:
            vis = np.abs(subj_only[t].astype(int) - (255, 0, 255)).max(-1) > 40
            m = mattes[round(t * fps) + d][..., 0] > 127
            band = cv2.dilate(m.astype(np.uint8), np.ones((25, 25), np.uint8)) > 0
            tot += int((cv2.erode(vis.astype(np.uint8), np.ones((9, 9), np.uint8)).astype(bool) ^ m)[band].sum())
        xor[d] = tot
    P.crit(2, xor[0] < xor[-1] and xor[0] < xor[1],
           f"subject layer's visible area vs the matte of the same frame / one frame earlier / later: {xor[0]} / "
           f"{xor[-1]} / {xor[1]} px differ (5 frames)")
    soft = teal = edge_n = 0
    for t in word_t:
        m = mattes[round(t * fps)][..., 0].astype(int)
        edge = (cv2.dilate((m > 127).astype(np.uint8), np.ones((5, 5), np.uint8)) > 0) & \
               ~(cv2.erode((m > 127).astype(np.uint8), np.ones((5, 5), np.uint8)) > 0)
        edge_n += int(edge.sum())
        soft += int(((m > 12) & (m < 243) & edge).sum())
        s = subj_only[t].astype(int)
        teal += int((edge & (s[..., 2] - s[..., 0] > 40) & (s[..., 1] - s[..., 0] > 30)).sum())
    P.crit(3, soft > 0.2 * edge_n and teal <= 0.002 * edge_n,
           f"2 px band round the subject (5 frames, {edge_n} px): {soft / edge_n:.0%} of the matte there is "
           f"in between 0 and 1 (no hard stair steps); wall-teal px in the band of the subject layer {teal}")
    fr_t = 7.0
    frame_g = next(k for k, v in q.items() if v["class_type"] == "C2V_Group" and v["inputs"].get("start") == 5.0
                   and v["inputs"].get("duration") == 5.0)

    def shot2_only(parts):
        def edit(e):
            main = next(k for k, v in e.items() if v["class_type"] == "C2V_Composition")
            e[main]["inputs"] = {k: v for k, v in e[main]["inputs"].items() if not k.startswith("layers.")}
            e[main]["inputs"].update({"layers.layer0": [frame_g, 0], "background": "#ff00ff"})
            inner = e[e[e[frame_g]["inputs"]["layers.layer0"][0]]["inputs"]["target"][0]]["inputs"]
            kept = [inner.pop(f"layers.layer{i}") for i in (0, 1, 2)]
            for n, i in enumerate(sorted(parts)):
                inner[f"layers.layer{n}"] = kept[i]
        return edit
    border, _ = P.stills([fr_t], edit=shot2_only({0}))
    popped, _ = P.stills([fr_t], edit=shot2_only({2}))
    inside = cv2.dilate((np.abs(border[fr_t].astype(int) - (255, 0, 255)).max(-1) > 40).astype(np.uint8),
                        np.ones((5, 5), np.uint8)) > 0
    p = popped[fr_t].astype(int)
    out_px = (np.abs(p - (255, 0, 255)).max(-1) > 40) & ~inside
    hsv = cv2.cvtColor(popped[fr_t], cv2.COLOR_RGB2HSV).astype(int)
    wall = out_px & (hsv[..., 1] < 25) & (hsv[..., 2] > 150)
    P.crit(4, out_px.sum() > 5000 and wall.sum() <= 0.01 * out_px.sum(),
           f"7.0 s: {int(out_px.sum())} px drawn outside the frame, {int(wall.sum())} of them grey wall-like "
           "(the matted copy only shows the subject there)")
    cf = clip.frames(range(100, 140))
    cut = next(i for i in range(101, 140) if (np.abs(cf[i].astype(int) - (255, 90, 31)).max(-1) < 40).mean() > 0.2)
    lt = [i / fps for i in range(0, 48)]
    lw, _ = P.stills(lt, edit=keep_only(lambda e, k: _reaches(e, k, _is("C2V_Stagger"))))
    cols = [(round((0.17 + 0.22 * i) * 1920) - 120, round((0.17 + 0.22 * i) * 1920) + 120) for i in range(4)]
    land = []
    for x0, x1 in cols:
        ink = [int((np.abs(lw[t][100:980, x0:x1].astype(int) - (255, 0, 255)).max(-1) > 40).sum()) for t in lt]
        land.append(next((i for i in range(48) if ink[i] > 0), None))
    near = lambda i: min(abs(i - b * fps) for b in beats) <= 1  # noqa: E731
    P.crit(5, all(x is not None and near(x) for x in land) and near(cut),
           f"letters first drawn at frames {land} (lossless, word alone; each slams down from 1.9x), cut to the second shot at "
           f"frame {cut}; "
           f"beats (frames) "
           f"{[round(b * fps, 1) for b in beats[:12]]}")
    comp_k = next(k for k, v in q.items() if v["class_type"] == "ImageCompositeMasked")
    rl = next(k for k, v in q.items() if v["class_type"] == "C2V_RenderLayer")
    r0, n = q[rl]["inputs"]["start"], round((q[rl]["inputs"]["end"] - q[rl]["inputs"]["start"]) * fps)
    outside = copy.deepcopy(q)
    outside["991"] = {"class_type": "PreviewImage", "inputs": {"images": [comp_k, 0]}}
    for k in [k for k, v in outside.items() if v["class_type"] in ("C2V_RenderComposition", "SaveImage",
                                                                    "C2V_CheckComposition")]:
        del outside[k]
    h = P.comfy.run(outside, timeout=3600)
    imgs = [np.asarray(Image.open(P.comfy.download(it, tmp_path / f"out-{i}.png")).convert("RGB")).astype(float)
            for i, it in enumerate(h["outputs"]["991"]["images"])]
    ts = [r0 + i / fps for i in range(n)]
    inner, _ = P.stills(ts, edit=keep_only(lambda e, k: not _reaches(e, k, subj), "#000000"))
    mad = [float(np.abs(imgs[i] - inner[t].astype(float)).mean()) for i, t in enumerate(ts)]
    P.crit(6, len(imgs) == n and max(mad) < 1,
           f"word rendered by Render Layer (alpha) and composited on the video with Image Composite Masked vs the "
           f"same in the pack, {n} frames {r0}-{r0 + n / fps:.2f} s: mean abs difference {min(mad):.2f}-{max(mad):.2f}")
    P.shared([1.0, 3.0, 6.0, 9.5])
    P.crit("S3", None, "the final title holds over moving video")
    finish(P, [(0.6, "libtv-beat.mp4", 1.0, "first beat"), (2.5, "libtv-beat.mp4", 3.0, "word behind the subject"),
               (4.5, "libtv-beat.mp4", 6.0, "held"), (6.0, "libtv-vlog.mp4", 4.0, "framed shot"),
               (8.0, "ae10-text-paths-poster.mp4", 10.0, "subject over type"), (9.6, "libtv-vlog.mp4", 9.0, "end")])


def _b15_only(P: Piece, keep: list[int], shot: int = 0):
    def edit(q):
        cams = [k for k, v in q.items() if v["class_type"] == "C2V_Camera"]
        grp = q[q[cams[shot]]["inputs"]["layer"][0]]["inputs"]
        slots = sorted((k for k in grp if k.startswith("layers.")), key=lambda k: int(k[12:]))
        kids = [grp[k] for k in slots if _upstream(q, grp[k][0], "C2V_ImageLayer")]
        for k in slots:
            del grp[k]
        for n, i in enumerate(keep):
            grp[f"layers.layer{n}"] = kids[i]
        comp = next(v for v in q.values() if v["class_type"] == "C2V_Composition")
        comp["inputs"] = {k: v for k, v in comp["inputs"].items() if not k.startswith("layers.")}
        comp["inputs"]["layers.layer0"] = [cams[shot], 0]
        comp["inputs"]["background"] = "#ff00ff"
    return edit


def test_b15_depth_parallax(comfy_b, tmp_path):
    P = Piece(comfy_b, "b15_depth_parallax", tmp_path)
    P.render()
    t0, t1 = 0.4, 5.6
    shifts, solo = [], {}
    for i in range(4):
        st, _ = P.stills([t0, t1, 3.0], edit=_b15_only(P, [i]))
        solo[i] = st[3.0]
        va = np.abs(st[t0].astype(int) - (255, 0, 255)).max(-1) > 40
        shifts.append(centre_shift(st[t0], st[t1], va))
    P.crit(1, shifts[3] >= 3 * shifts[0] and all(a <= b for a, b in zip(shifts, shifts[1:])),
           f"movement of the frame centre {t0}-{t1} s per depth layer far to near: "
           f"{[round(s, 1) for s in shifts]} px (nearest / farthest {shifts[3] / max(shifts[0], 1e-6):.2f})")

    def magenta_bg(q):
        next(v for v in q.values() if v["class_type"] == "C2V_Composition")["inputs"]["background"] = "#ff00ff"
    times = [0.0, 1.5, 3.0, 4.5, 5.5, 6.0, 6.5, 8.0, 9.5, 11.0, 11.97]
    gaps, _ = P.stills(times, edit=magenta_bg)
    holes = {t: int((np.abs(f.astype(int) - (255, 0, 255)).max(-1) < 30).sum()) for t, f in gaps.items()}
    P.crit(2, max(holes.values()) == 0, f"background-coloured (magenta) px per frame on a magenta canvas: {holes}")
    def rust(f):
        f = f.astype(int)
        return (f[..., 0] > 120) & (f[..., 0] - f[..., 1] > 60) & (f[..., 0] - f[..., 2] > 60) & (f[..., 2] < 140)
    region = rust(gaps[3.0])
    region[:270] = False
    region[:, 1100:] = False
    region = cv2.dilate(region.astype(np.uint8), np.ones((61, 61), np.uint8)) > 0
    jacket = {i: int((rust(solo[i]) & region).sum()) for i in range(4)}
    host = max(jacket, key=jacket.get)
    behind = [jacket[i] for i in range(host)]
    P.crit(3, behind and max(behind) <= 0.02 * jacket[host],
           f"shot A, subject (rust jacket) px round the hiker in each depth layer alone at 3.0 s, far to near: "
           f"{jacket}; the layers behind the subject's layer {host} show the inpainted plate there, so moving apart "
           f"leaves no copy of it")
    opaque = {i: np.abs(solo[i].astype(int) - (255, 0, 255)).max(-1) > 40 for i in range(4)}
    sh = {i: sharpness(solo[i], opaque[i] & ~opaque.get(i + 1, np.zeros_like(opaque[i]))) for i in range(4)}
    P.crit(4, sh[3] < sh[host] / 3, f"edge sharpness (mean |Laplacian| on each layer's own area) far to near "
                                    f"{ {k: round(v, 2) for k, v in sh.items()} }; nearest / subject layer "
                                    f"{sh[3] / sh[host]:.2f}")
    mid, _ = P.stills([6.0], edit=_no_leak)
    q_a, _ = P.stills([6.0], edit=_scene_only(0))
    q_b, _ = P.stills([6.0], edit=_scene_only(1))
    m, a, b = (x[6.0].astype(float).reshape(-1) for x in (mid, q_a, q_b))
    (wa, wb), *_ = np.linalg.lstsq(np.stack([a, b], 1), m, rcond=None)
    d_mix = np.abs(m - wa * a - wb * b).mean()
    lt = [5.3, 5.45, 5.6, 6.0, 6.4, 6.55, 6.7]
    with_leak, _ = P.stills(lt)
    no_leak, _ = P.stills(lt, edit=_no_leak)
    leak = {t: int(np.abs(with_leak[t].astype(int) - no_leak[t].astype(int)).max()) for t in lt}
    inside = [t for t in lt if 5.5 <= t <= 6.5]
    P.crit(5, min(wa, wb) > 0.2 and d_mix < 2 and all(leak[t] == 0 for t in lt if t not in inside)
           and all(leak[t] > 10 for t in inside),
           f"6.0 s frame (light leak off) = {wa:.2f} x shot A alone + {wb:.2f} x shot B alone, mean residual "
           f"{d_mix:.2f}; light leak, max difference to the piece without it by time {leak}")
    P.shared([1.0, 4.0, 6.0, 9.0, 11.9])
    P.crit("S3", None, "no hold in this piece: the camera moves for the whole 12 s")
    finish(P, [(1.0, "ae07-photomotion-parallax.mp4", 1.75, "first parallax frames"),
               (3.0, "ae07-photomotion-parallax.mp4", 3.25, "push in, near layer blurred"),
               (5.0, "ae07-photomotion-parallax.mp4", 5.0, "late in the move"),
               (5.9, "ae07-photomotion-parallax.mp4", 6.25, "light leak"),
               (6.2, "ae07-parallax-slideshow.mp4", 6.0, "slide change"),
               (8.5, "ae07-parallax-slideshow.mp4", 9.0, "second slide, title"),
               (11.9, "ae07-photomotion-parallax.mp4", 6.5, "warm glow ending")])


def _scene_only(k: int):
    def edit(q):
        seq = next(v for v in q.values() if v["class_type"] == "C2V_Sequence")
        g = q[seq["inputs"][f"scenes.scene{1 - k}"][0]]["inputs"]
        for key in [x for x in g if x.startswith("layers.")]:
            del g[key]
        g["layers.layer0"] = ["9999", 0]
        q["9999"] = {"class_type": "C2V_BackgroundLayer", "inputs": {"fill": "rgba(0,0,0,0)"}}
        _no_leak(q)
    return edit


def _no_leak(q):
    comp = next(v for v in q.values() if v["class_type"] == "C2V_Composition")
    for key in [k for k in comp["inputs"] if k.startswith("layers.") and k != "layers.layer0"]:
        del comp["inputs"][key]

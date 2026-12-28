from __future__ import annotations

import json
import math
import re

import cv2
import numpy as np

from tests.bench_harness import Piece, comfy  # noqa: F401
from tests.bench_measure import _box, _only, _rms_env, comfy_d, finish_tall  # noqa: F401
from tests.bench_pairs import ASSETS, REF_VIDEOS, _is, _reaches, finish, ref_frames

BOTH_BACKENDS = True


def _near(f: np.ndarray, rgb, tol=30) -> np.ndarray:
    return np.abs(f[..., :3].astype(int) - np.array(rgb)).max(-1) < tol


def _ease_sine(x):
    return -(math.cos(math.pi * x) - 1) / 2


def test_b25_dolly_zoom(comfy_d, tmp_path):
    P = Piece(comfy_d, "b25_dolly_zoom", tmp_path)
    clip = P.render()
    q = P.prompt
    cams = [k for k, v in q.items() if v["class_type"] == "C2V_Camera"]
    shots = [(0.0, (0xf0, 0xb0, 0x34), (0xd2, 0xe4, 0xff)), (4.0, (0x3c, 0xc2, 0xae), (0xff, 0xe4, 0xc6))]
    ts = [round(x * 3.95 / 12, 4) for x in range(13)]
    worst, panel_w = [], []
    for (t0, fig, panel), cam in zip(shots, cams):
        st, _ = P.stills([t0 + t for t in ts])
        boxes = [_box(_near(st[t0 + t], fig)) for t in ts]
        worst.append(max(abs(b[i] - boxes[0][i]) for b in boxes for i in range(4)))
        panel_w.append([(lambda b: b[1] - b[0])(_box(_near(st[t0 + t], panel, 12))) for t in ts])
    P.crit(1, max(worst) <= 1, f"figure (depth 0) bounding box over each 4 s move, 13 frames each: largest change of "
                               f"any edge {worst} px (lossless)")
    frames = [k for k, v in q.items() if v["class_type"] == "C2V_ShapeLayer" and v["inputs"].get("shape") == "rect"
              and v["inputs"].get("fill") == "rgba(0,0,0,0)"]
    depth = {k: next(v["inputs"]["depth"] for v in q.values() if v["class_type"] == "C2V_Transform"
                     and v["inputs"]["target"] == [k, 0]) for k in frames}
    res, errs = {}, []
    for si, ((t0, _, _), cam) in enumerate(zip(shots, cams)):
        a = q[cam]["inputs"]["amount"]
        z = 1 + a * _ease_sine(3.95 / 4.0)
        mine = [k for k in frames if _reaches_shot(q, cam, k)]
        for k in mine:
            def edit(e, k=k):
                e[k]["inputs"]["stroke_color"] = "#ff00ff"
            st, _ = P.stills([t0, t0 + 3.95], edit=edit)
            b0, b1 = (_box(_near(st[t], (255, 0, 255), 40)) for t in (t0, t0 + 3.95))
            if b0 is None or b1 is None or min(b0[0], b1[0], b0[2], b1[2]) <= 0 or max(b0[1], b1[1]) >= 1919 or max(b0[3], b1[3]) >= 1079:
                continue
            got = (b1[1] - b1[0]) / (b0[1] - b0[0])
            f = 1 / (1 + depth[k])
            want = (1 + (z - 1) * f) / z
            res.setdefault(si, []).append((depth[k], round(got, 4), round(want, 4)))
            errs.append(abs(got - want) / want)
    P.crit(2, max(errs) <= 0.01, f"frame outlines, width at 3.95 s of the shot / at its start, measured vs the camera "
                                 f"model (1 + (zoom - 1) / (1 + depth)) x lens with lens = 1 / zoom, (depth, measured, "
                                 f"model): {res}; largest error {max(errs):.2%}")
    order = [all(x[1] < y[1] for x, y in zip(r, r[1:])) if si == 0 else all(x[1] > y[1] for x, y in zip(r, r[1:]))
             for si, r in ((si, sorted(v)) for si, v in res.items())]
    grow = all(x[1] > 1 for x in res[0]) and all(x[1] < 1 for x in res[1])
    P.crit(3, all(order) and grow, f"shot 1 (camera back): every depth grows, farther more; shot 2 (camera in): every "
                                   f"depth shrinks, farther more; ordered {order}")
    eased = []
    for w in panel_w:
        d = np.abs(np.diff(w))
        eased.append((bool(np.all(np.diff(w) >= 0) or np.all(np.diff(w) <= 0)), round(d[0] / d.max(), 2),
                      round(d[-1] / d.max(), 2)))
    P.crit(4, all(m and a <= 0.3 and b <= 0.3 for m, a, b in eased),
           f"light panel width over each move (13 frames): monotonic, first and last step / largest step {eased} "
           "(eased in and out)")
    if (REF_VIDEOS / "hf-camera-dolly-zoom.mp4").exists():
        ref = ref_frames("hf-camera-dolly-zoom.mp4", [0.0, 3.95])
        rp = [_box(_near(ref[t][:620], (0xd2, 0xe4, 0xff), 25)) for t in (0.0, 3.95)]
        rf = [_box(_near(ref[t], (0xf0, 0xb0, 0x34), 40)) for t in (0.0, 3.95)]
        r_grow = (rp[1][1] - rp[1][0]) / (rp[0][1] - rp[0][0])
        o_grow = panel_w[0][-1] / panel_w[0][0]
        P.crit(5, abs(o_grow / r_grow - 1) <= 0.1,
               f"light panel growth over the pull-back: ours {o_grow:.3f}x, reference {r_grow:.3f}x (above its "
               f"caption); reference figure box {rf[0]} -> {rf[1]} (it holds its size too)")
    cf = clip.frames([118, 119, 120, 121])
    bgc = {i: tuple(int(c) for c in cf[i][8, 960]) for i in cf}
    cool = [i for i in cf if abs(bgc[i][2] - 0x28) < 8 and bgc[i][0] < 0x18]
    P.crit(6, cool == [118, 119], f"background colour at the top centre, frames 118-121: {bgc} (cut at 4.0 s = frame 120)")
    P.shared([0.5, 2.0, 3.9, 4.5, 7.5])
    P.crit("S3", None, "no hold marked: the camera moves for the whole of both shots, as in the reference")
    finish(P, [(0.0, "hf-camera-dolly-zoom.mp4", 0.0, "start"), (1.0, "hf-camera-dolly-zoom.mp4", 1.0, ""),
               (2.0, "hf-camera-dolly-zoom.mp4", 2.0, "mid move"), (3.0, "hf-camera-dolly-zoom.mp4", 3.0, ""),
               (3.95, "hf-camera-dolly-zoom.mp4", 3.95, "end"),
               (6.0, "hf-camera-dolly-zoom.mp4", 2.0, "ours: the reverse move (not in the reference)")])


def _words(P: Piece, cls: str = "C2V_Transcribe") -> list:
    q = P.prompt
    tr = next(k for k, v in q.items() if v["class_type"] == cls)
    probe = {k: q[k] for k in q if _reaches(q, tr, lambda v, k=k: v is q[k])}
    probe["990"] = {"class_type": "PreviewAny", "inputs": {"source": [tr, 0]}}
    return json.loads(P.comfy.run(probe, timeout=1800)["outputs"]["990"]["text"][0])


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9']", "", s.lower())


def test_b26_lyric_video(comfy_d, tmp_path):
    P = Piece(comfy_d, "b26_lyric_video", tmp_path)
    clip = P.render()
    q = P.prompt
    words = _words(P)
    lyr = next(v for v in q.values() if v["class_type"] == "C2V_Transcribe")["inputs"]["prompt"]
    want = [_norm(w) for w in lyr.split()]
    got = [_norm(w["text"]) for w in words]
    hit = sum(a == b for a, b in zip(want, got))
    fps = 30
    caps = _is("C2V_CaptionsLayer")
    cap_only = _only(caps)
    pick = [w for i, w in enumerate(words) if i and w["start"] - words[i - 1]["start"] >= 0.3
            and (i + 1 == len(words) or words[i + 1]["start"] - w["start"] >= 0.2)][:10]
    ts = sorted({round(w["start"] + d / fps, 4) for w in pick for d in (-2, -1, 2, 5)})
    st, _ = P.stills(ts, edit=cap_only)
    ink = {t: np.abs(st[t].astype(int) - (255, 0, 255)).max(-1) > 40 for t in ts}
    early, late, grow = [], [], []
    for w in pick:
        a, b, c, d = (ink[round(w["start"] + k / fps, 4)] for k in (-2, -1, 2, 5))
        early.append(int((b & ~a).sum()))
        new2, new9 = c & ~b, d & ~b
        late.append(int(new2.sum()))
        if new2.any() and new9.any():
            b2, b9 = _box(new2), _box(new9)
            grow.append((b2[1] < b9[1] - 10, abs(b2[0] - b9[0]) <= 3))
    P.crit(1, max(early) <= 0 and min(late) > 300,
           f"{len(pick)} words: new caption ink in the frame before the word's start {early}; 2 frames after it {late} "
           "(lossless, captions alone)")
    P.crit(2, len(grow) == len(pick) and all(a and b for a, b in grow),
           f"each word's bar and letters 2 frames after its start end left of where they end 5 frames after, with the "
           f"same left edge (wiped in left to right): {grow}")
    cols = json.loads(next(v for v in q.values() if v["class_type"] == "C2V_CaptionsLayer")["inputs"]["marker_colors"])
    rgb = [tuple(int(x) for x in re.findall(r"[\d.]+", c)[:3]) for c in cols]
    first = [w for w in words if w["start"] < words[0]["start"] + 3.0][:5]
    tt = [round(w["start"] + 0.3, 4) for w in first]
    prev = [round(w["start"] - 1 / fps, 4) for w in first]
    s2, _ = P.stills(tt + prev, edit=cap_only)
    seen = []
    for i, w in enumerate(first):
        new = (np.abs(s2[tt[i]].astype(int) - s2[prev[i]].astype(int)).max(-1) > 40)
        pix = s2[tt[i]][new].astype(int)
        bar = pix[(pix.max(-1) - pix.min(-1)) > 60]
        mean = bar.mean(0) if len(bar) else np.zeros(3)
        seen.append(int(np.argmin([np.abs(mean - (0.88 * np.array(c) + 0.12 * np.array((255, 0, 255)))).sum()
                                   for c in rgb])))
    P.crit(3, seen == [i % len(rgb) for i in range(len(first))],
           f"bar colour of the first {len(first)} words (nearest of the three marker colours): {seen}")
    lead = [w for w in words if w["text"].strip(" ,.") in ("Chase", "Every", "Sing")]
    leave = []
    for c in lead:
        k = words.index(c)
        prev = words[max(0, k - 3):k]
        tb = sorted({round(w["start"] + d / fps, 4) for w in prev for d in (-1, 5)})
        sb, _ = P.stills(tb, edit=cap_only)
        inkb = {t: np.abs(sb[t].astype(int) - (255, 0, 255)).max(-1) > 40 for t in tb}
        boxes = [_box(inkb[round(w["start"] + 5 / fps, 4)] & ~inkb[round(w["start"] - 1 / fps, 4)]) for w in prev]
        f0, f1 = int(prev[-1]["end"] * fps), int(c["start"] * fps)
        grid = [round(f / fps, 4) for f in range(f0, f1, max(1, (f1 - f0) // 40))]
        sg, _ = P.stills(grid, edit=cap_only)
        gone = []
        for b in boxes:
            amt = [int((np.abs(sg[t][b[2]:b[3] + 1, b[0]:b[1] + 1].astype(int) - (255, 0, 255)).max(-1) > 40).sum()) for t in grid]
            gone.append(next((round(t - c["start"], 3) for t, a in zip(grid, amt) if a < 0.05 * max(amt)), None))
        leave.append(gone)
    P.crit(7, all(None not in g and g == sorted(g) and g[-1] - g[0] >= 0.15 for g in leave),
           f"the last three words before each new line (captions alone, from the last one's end to the line start): "
           f"seconds before the line start at which each word's own box is first empty {leave} (they leave one by one, in order)")
    P.crit(4, hit >= 0.9 * len(want), f"Whisper small on the sung track, with the lyrics as prompt: {hit} of {len(want)} "
                                      f"words match the written lyrics in order; got {' '.join(w['text'] for w in words)}")
    n = round(float(next(v for v in q.values() if v["class_type"] == "C2V_WordTimings" and v["inputs"]["index"] == -1
                         and v["inputs"]["edge"] == "end")["inputs"]["offset"]) + words[-1]["end"], 3)
    plain = _only(lambda v: v["class_type"] == "C2V_VideoLayer", "#000000")
    cut_t = [w["start"] for w in words if w["text"].strip(" ,.") in ("Chase", "Every", "Sing")]
    near = [round(c * fps) + d for c in cut_t for d in range(-3, 4)]
    vs, _ = P.stills([f / fps for f in near], edit=plain)
    jumps = []
    for c in cut_t:
        fr = [round(c * fps) + d for d in range(-3, 4)]
        diffs = [float(np.abs(vs[fr[i + 1] / fps].astype(int) - vs[fr[i] / fps].astype(int)).mean()) for i in range(6)]
        jumps.append((round(c * fps, 1), fr[int(np.argmax(diffs)) + 1]))
    P.crit(5, all(abs(a - b) <= 1 for a, b in jumps),
           f"picture cuts (largest frame-to-frame change near each line start, videos alone): (line start frame, cut "
           f"frame) {jumps}")
    env, dur = _rms_env(clip.path)
    clip.frames([0])
    tail = env[-int(1.0 / 0.05):]
    P.crit(6, abs(dur - clip.n / fps) < 0.1 and tail[-5:].mean() < 0.3 * tail[:5].mean(),
           f"audio {dur:.2f} s for a {clip.n / fps:.2f} s film (last word end + {n - words[-1]['end']:.2f} s); RMS over "
           f"the last second (50 ms steps) {[round(float(x), 3) for x in tail]}: last quarter / first quarter "
           f"{tail[-5:].mean() / tail[:5].mean():.2f} (fading out)")
    P.shared([1.0, 5.0, 10.5, 15.0])
    P.crit("S3", None, "no hold marked: lyric pages follow the song")
    finish(P, [(1.2, "ae13-lyric-video.mp4", 9.6, "line built word by word"),
               (2.4, "ae13-lyric-video.mp4", 10.0, "line complete"),
               (4.55, "ae13-lyric-video.mp4", 10.94, "flash on the cut"),
               (5.6, "ae13-lyric-video.mp4", 11.4, "words wiping in"),
               (10.6, "ae13-lyric-video.mp4", 13.5, "new shot"),
               (15.8, "ae13-lyric-video.mp4", 19.5, "two-line page")])


def _runs(mask: np.ndarray, gap: int) -> int:
    cols = np.nonzero(mask.any(0))[0]
    return 0 if not len(cols) else 1 + int((np.diff(cols) > gap).sum())


def test_b27_tiktok_captions(comfy_d, tmp_path):
    P = Piece(comfy_d, "b27_tiktok_captions", tmp_path)
    clip = P.render()
    q = P.prompt
    words = _words(P)
    say = next(v for v in q.values() if v["class_type"] == "C2V_Transcribe")["inputs"]["prompt"]
    want = [_norm(w) for w in say.replace("Here's", "Here is").split()]
    got = [_norm(w["text"]) for w in words]
    hit = sum(a == b for a, b in zip(want, got))
    fps, W = 30, 1080
    cap = next(v for v in q.values() if v["class_type"] == "C2V_CaptionsLayer")["inputs"]
    space = 0.25 * cap["size"] * 1920
    cap_only = _only(_is("C2V_CaptionsLayer"))
    mid = [round((w["start"] + w["end"]) / 2, 4) for w in words]
    st, _ = P.stills(mid, edit=cap_only)
    inks = [np.abs(st[t].astype(int) - (255, 0, 255)).max(-1) > 40 for t in mid]
    runs = [_runs(m, int(space * 0.6)) for m in inks]
    boxes = [_box(m) for m in inks]
    P.crit(1, all(r == 1 for r in runs), f"{len(mid)} word midpoints, captions alone: groups of ink separated by more "
                                         f"than 0.6 of a space {runs} (one word on screen at a time)")
    pick = [w for i, w in enumerate(words) if i and w["start"] - words[i - 1]["start"] >= 0.2][:10]
    ts = sorted({round(w["start"] + d / fps, 4) for w in pick for d in (-2, -1, 2, 6)})
    s2, _ = P.stills(ts, edit=cap_only)
    ink = {t: np.abs(s2[t].astype(int) - (255, 0, 255)).max(-1) > 40 for t in ts}
    same, change, pop = [], [], []
    for w in pick:
        a, b, d, e = (ink[round(w["start"] + k / fps, 4)] for k in (-2, -1, 2, 6))
        same.append(int((a ^ b).sum()))
        change.append(int((b ^ d).sum()))
    P.crit(2, max(same) == 0 and min(change) > 500,
           f"{len(pick)} words: caption px changed between 2 and 1 frames before the word start {same}; between 1 "
           f"frame before and 2 after {change}")
    six = [round(w["start"] + 6 / fps, 4) for w in pick]

    def flat(q):
        cap_only(q)
        next(v for v in q.values() if v["class_type"] == "C2V_CaptionsLayer")["inputs"]["highlight"] = "none"
    s3, _ = P.stills(six, edit=flat)
    one = [round(np.ceil(w["start"] * fps + 1e-6) / fps, 4) for w in pick]
    s4, _ = P.stills(one, edit=cap_only)
    early = [round((lambda x: x[3] - x[2])(_box(np.abs(s4[t].astype(int) - (255, 0, 255)).max(-1) > 40)) /
                   (lambda x: x[3] - x[2])(_box(np.abs(s3[t6].astype(int) - (255, 0, 255)).max(-1) > 40)), 3)
             for t, t6 in zip(one, six)]
    for t in six:
        hp = (lambda x: x[3] - x[2])(_box(ink[t]))
        hn = (lambda x: x[3] - x[2])(_box(np.abs(s3[t].astype(int) - (255, 0, 255)).max(-1) > 40))
        pop.append(round(hp / hn, 3))
    longer = [i for i, w in enumerate(pick) if w["end"] - w["start"] >= 0.25]
    P.crit(3, all(abs(pop[i] / cap["pop_scale"] - 1) <= 0.05 for i in longer),
           f"word ink height 6 frames after its start, pop vs no highlight, words of 0.25 s or more: "
           f"{[pop[i] for i in longer]} (pop_scale {cap['pop_scale']}; the shadow blur does not scale)")
    P.crit("3b", all(early[i] < 0.97 for i in longer) and float(np.median([early[i] for i in longer])) < 0.93,
           f"word ink height on the first frame of the word against 6 frames after, words of 0.25 s or more: {[early[i] for i in longer]} (scales in from pop_from {cap['pop_from']})")
    P.crit(4, hit >= 0.9 * len(want), f"Whisper small on the video's own sound track: {hit} of {len(want)} words match "
                                      f"the script; got {' '.join(w['text'] for w in words)}")
    env, _ = _rms_env(clip.path)
    src, _ = _rms_env(ASSETS / "c2v_talk.mp4")
    k = min(len(env), len(src))
    r = float(np.corrcoef(env[:k], src[:k])[0, 1])
    P.crit(5, r > 0.9, f"MP4 sound vs the clip's own sound: correlation of the 50 ms loudness envelopes {r:.3f} over "
                       f"{k * 0.05:.1f} s")
    xs = [(b[0] / W, b[1] / W) for b in boxes if b]
    P.crit(6, min(x[0] for x in xs) >= 0.05 and max(x[1] for x in xs) <= 0.95,
           f"caption ink spans x {min(x[0] for x in xs):.3f}-{max(x[1] for x in xs):.3f} of the width over all words "
           "(longest word included)")
    P.shared([0.5, 3.0, 6.0, 8.5])
    P.crit("S3", None, "no hold marked")
    finish_tall(P, [(0.6, "rm-tiktok-captions.mp4", 0.6, "first words"), (2.6, "rm-tiktok-captions.mp4", 3.0, "one word"),
               (4.1, "rm-tiktok-captions.mp4", 6.0, "long word"), (6.8, "rm-tiktok-captions.mp4", 9.0, ""),
               (8.8, "rm-tiktok-captions.mp4", 11.5, "end")])


def _solo(top: str, bg="#ff00ff"):
    def edit(q):
        comp = next(k for k, v in q.items() if v["class_type"] == "C2V_Composition")
        q[comp]["inputs"] = {k: v for k, v in q[comp]["inputs"].items() if not k.startswith("layers.")}
        q[comp]["inputs"].update({"layers.layer0": [top, 0], "background": bg})
    return edit


def test_b28_app_promo(comfy_d, tmp_path):
    P = Piece(comfy_d, "b28_app_promo", tmp_path)
    P.render()
    q = P.prompt
    devs = sorted((k for k, v in q.items() if v["class_type"] == "C2V_DeviceMockup"), key=int)
    is_dev = lambda k: (lambda v, k=k: v is q[k])  # noqa: E731
    tilt = next(n for n, v in q.items() if v["class_type"] == "C2V_Animate" and v["inputs"]["property"] == "rotation_y"
                and _reaches(q, n, is_dev(devs[0])))
    t = 2.0
    full, _ = P.stills([t], edit=_solo(tilt))

    def blank(q2):
        _solo(tilt)(q2)
        scr = q2[devs[0]]["inputs"]["screen"][0]
        q2[scr]["inputs"] = {"layers.layer0": ["9990", 0]}
        q2["9990"] = {"class_type": "C2V_BackgroundLayer", "inputs": {"fill": "#0a0d1c"}}
    empty, _ = P.stills([t], edit=blank)
    body = np.abs(empty[t].astype(int) - (255, 0, 255)).max(-1) > 40
    hull = cv2.convexHull(np.argwhere(body)[:, ::-1].astype(np.int32))
    for eps in (0.02, 0.03, 0.04, 0.05, 0.06, 0.08):
        quad = cv2.approxPolyDP(hull, eps * cv2.arcLength(hull, True), True).reshape(-1, 2)
        if len(quad) <= 4:
            break
    sides = sorted(float(np.hypot(*(quad[i] - quad[(i + 1) % len(quad)]))) for i in range(len(quad)))
    short = sides[:2] if len(quad) == 4 else [0, 0]
    P.crit(1, len(quad) == 4 and abs(short[0] / short[1] - 1) >= 0.04,
           f"tilted phone alone at {t} s: outline fits a {len(quad)}-gon, its two short sides {short[0]:.0f} / "
           f"{short[1]:.0f} px (ratio {short[0] / max(short[1], 1):.3f}: in perspective, not a flat rotated card)")
    diff = np.abs(full[t].astype(int) - empty[t].astype(int)).max(-1) > 2
    grown = cv2.dilate(body.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    P.crit(2, int((diff & ~grown).sum()) == 0 and int(diff.sum()) > 20000,
           f"screen content vs an empty screen: {int(diff.sum())} px differ, {int((diff & ~grown).sum())} of them "
           "outside the phone (the UI is clipped to the screen)")
    def drop_title(q2):
        for g in [k for k, v in q2.items() if v["class_type"] == "C2V_Group"]:
            ins = q2[g]["inputs"]
            keys = [k for k in ins if k.startswith("layers.")]
            if any(q2[ins[k][0]]["class_type"] == "C2V_Stagger" for k in keys):
                kept = [ins[k] for k in sorted(keys, key=lambda k: int(k[12:])) if q2[ins[k][0]]["class_type"] != "C2V_Stagger"]
                for k in keys:
                    del ins[k]
                for i, v in enumerate(kept):
                    ins[f"layers.layer{i}"] = v
    tt = [5.15, 5.6, 6.0, 6.4, 6.8, 7.2, 7.6, 8.0, 8.2]
    ty, _ = P.stills(tt, edit=drop_title)
    typed = [int((np.abs(ty[x].astype(int) - ty[5.15].astype(int)).max(-1) > 30).sum()) for x in tt]
    P.crit(3, sum(a < b for a, b in zip(typed, typed[1:])) >= 5 and all(a <= b for a, b in zip(typed, typed[1:]))
           and typed[-1] == typed[-2] == typed[-3],
           f"px changed since 5.15 s (title left out) at {tt}: {typed} (the prompt types on, then holds)")
    title = next(k for k, v in q.items() if v["class_type"] == "C2V_Stagger")
    ti, _ = P.stills([7.0], edit=_solo(title))
    tb = _box(np.abs(ti[7.0].astype(int) - (255, 0, 255)).max(-1) > 40)
    P.crit(4, abs((tb[0] + tb[1]) / 2 - 960) <= 3,
           f"title of four text layers (two weights, two italic) laid out by a row Group: ink x {tb[0]}-{tb[1]}, "
           f"centre {(tb[0] + tb[1]) / 2:.1f} (canvas centre 960)")
    rt = [9.0, 9.3, 9.4, 10.2]
    rs, _ = P.stills(rt)

    def chrome_px(f):
        h = cv2.cvtColor(f, cv2.COLOR_RGB2HSV).astype(int)
        return int(((h[..., 0] > 105) & (h[..., 0] < 160) & (h[..., 1] > 120) & (h[..., 2] > 120))[860:].sum())
    base = chrome_px(rs[9.0])
    res = {x: chrome_px(rs[x]) - base for x in rt}
    P.crit(5, res[9.3] <= 200 and res[10.2] > 5000 and res[9.4] < res[10.2],
           f"saturated blue result-image px below the button (rows 860+), minus those at the tap (9.0 s): {res} (the image wipes "
           "in 0.35 s after the tap)")
    front = next(n for n, v in q.items() if v["class_type"] == "C2V_Animate" and v["inputs"]["property"] == "y")
    end, _ = P.stills([11.97])

    def no_front(q2):
        grp = next(k for k, v in q2.items() if v["class_type"] == "C2V_Group" and [front, 0] in v["inputs"].values())
        ins = q2[grp]["inputs"]
        key = next(k for k, v in ins.items() if v == [front, 0])
        ins[key] = ["9991", 0]
        q2["9991"] = {"class_type": "C2V_BackgroundLayer", "inputs": {"fill": "rgba(0,0,0,0)"}}
    gone, _ = P.stills([11.97], edit=no_front)
    P.crit(6, int(np.abs(end[11.97].astype(int) - gone[11.97].astype(int)).max()) == 0,
           "last frame vs the same without the phone: identical (the phone has left the frame)")
    P.shared([1.5, 3.0, 7.0, 10.0])
    P.crit("S3", None, "no hold marked")
    finish(P, [(1.5, "ae05-app-promo.mp4", 13.5, "two tilted phones, words either side"),
               (3.8, "ae05-app-promo.mp4", 15.0, "phones leave"),
               (5.0, "ae05-app-promo.mp4", 17.25, "phone rises, title"),
               (7.0, "ae05-app-promo.mp4", 21.0, "prompt card"),
               (10.0, "ae05-app-promo.mp4", 19.5, "screen content"),
               (11.4, "ae05-app-promo.mp4", 24.0, "phone exits up")])


def _reaches_shot(q: dict, cam: str, k: str) -> bool:
    seen, todo = set(), [q[cam]["inputs"]["layer"][0]]
    while todo:
        n = todo.pop()
        if n == k:
            return True
        if n in seen:
            continue
        seen.add(n)
        todo += [v[0] for v in q[n]["inputs"].values() if isinstance(v, list) and v and isinstance(v[0], str)]
    return False

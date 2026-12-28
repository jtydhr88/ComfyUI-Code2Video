from __future__ import annotations

import json
import math

import av
import cv2
import numpy as np

from tests.bench_harness import Piece, comfy  # noqa: F401
from tests.bench_measure import _box, _only, _rms_env, comfy_d, finish_tall  # noqa: F401
from tests.bench_pairs import ASSETS, _is, _reaches, finish

BOTH_BACKENDS = True


def test_b29_photo_gallery(comfy_d, tmp_path):
    P = Piece(comfy_d, "b29_photo_gallery", tmp_path)
    clip = P.render()
    q = P.prompt
    splits = [k for k, v in q.items() if v["class_type"] == "C2V_TileSplit"]
    g0 = splits[0]
    P.crit("6", len(splits) == 3 and all(q[k]["inputs"]["columns"] * q[k]["inputs"]["rows"] == 24 for k in splits),
           f"{len(splits)} Tile Split nodes of 6 x 4 tiles build the three photos (the first build had 72 masked copies "
           f"and 288 keyframe tracks); the workflow has {len(q)} nodes")

    def whole(e):
        e[g0] = {"class_type": "C2V_Transform", "inputs": {"target": e[g0]["inputs"]["layer"], "x": 0.5, "y": 0.48}}

    def bare(e):
        for c in [k for k, v in e.items() if v["class_type"] == "C2V_Camera"]:
            e[c]["inputs"]["preset"] = "none"
        for k in [k for k, v in e.items() if v["class_type"] == "C2V_TextLayer" or v["class_type"] == "C2V_CounterLayer"]:
            e[k]["inputs"]["color"] = "rgba(0,0,0,0)"
            e[k]["inputs"].pop("background", None)
    ts = [round(0.1 * i, 2) for i in range(1, 25)]
    tl, _ = P.stills(ts, edit=bare)
    ref, _ = P.stills([2.4], edit=lambda e: (bare(e), whole(e)))
    R = ref[2.4].astype(int)
    W, H = 1920, 1080
    x0, x1, y0, y1 = round((0.5 - 0.3) * W), round((0.5 + 0.3) * W), round((0.48 - 0.3) * H), round((0.48 + 0.3) * H)
    d = np.abs(tl[2.4].astype(int) - R).max(-1)[y0 + 3:y1 - 3, x0 + 3:x1 - 3]
    P.crit(1, d.mean() < 1 and np.percentile(d, 99) < 10,
           f"2.4 s, 24 masked tiles at home vs the photo as one Image Layer (camera still, text off), inside the photo "
           f"box: mean {d.mean():.2f}, 99th percentile {np.percentile(d, 99):.0f}, max {d.max()} levels (tile seams)")
    cw, ch = (x1 - x0) / 6, (y1 - y0) / 4
    arrive = []
    for j in range(4):
        for i in range(6):
            sl = (slice(round(y0 + j * ch + 4), round(y0 + (j + 1) * ch - 4)), slice(round(x0 + i * cw + 4), round(x0 + (i + 1) * cw - 4)))
            arrive.append(next((t for t in ts if np.abs(tl[t][sl].astype(int) - R[sl]).mean() < 3), None))
    P.crit(2, all(a is not None for a in arrive) and len(set(arrive)) >= 8 and min(a for a in arrive) >= 0.4,
           f"time each of the 24 tile cells first matches the assembled photo (0.1 s steps): {sorted(arrive)}; "
           f"{len(set(arrive))} different times (tiles fly in on their own schedules)")
    sc, _ = P.stills([0.3, 4.1], edit=bare)
    off = [float(np.abs(sc[t].astype(int)[y0:y1, x0:x1] - R[y0:y1, x0:x1]).mean()) for t in (0.3, 4.1)]
    P.crit(3, min(off) > 20, f"inside the photo box at 0.3 s (assembling) and 4.1 s (scattering): mean difference from "
                             f"the assembled photo {[round(o, 1) for o in off]} levels")
    clip.frames([0])
    P.crit(4, clip.n == round((3 * 4.4 - 2 * 0.8) * 30),
           f"{clip.n} frames = 3 scenes x 4.4 s - 2 transitions x 0.8 s at 30 fps")
    boxes = next(k for k, v in q.items() if v["class_type"] == "C2V_TextLayer" and v["inputs"].get("font") == "Bebas Neue")
    t_only = {}

    def box_only(e):
        world = next(k for k, v in e.items() if v["class_type"] == "C2V_Camera")
        w = e[world]["inputs"]["layer"][0]
        keep = [v for k2, v in e[w]["inputs"].items() if k2.startswith("layers.") and _reaches(e, v[0], lambda x: x is e[boxes])]
        e[w]["inputs"] = {"layers.layer0": keep[0]}
        bare_bg = next(k for k, v in e.items() if v["class_type"] == "C2V_BackgroundLayer")
        e[bare_bg]["inputs"]["fill"] = "#ff00ff"
    tbx, _ = P.stills([1.45, 1.55, 2.2], edit=box_only)
    for t in (1.45, 1.55, 2.2):
        m = np.abs(tbx[t].astype(int) - (255, 0, 255)).max(-1) > 40
        t_only[t] = (int(m.sum()), _box(m))
    w16, w22 = (t_only[t][1][1] - t_only[t][1][0] if t_only[t][1] else 0 for t in (1.55, 2.2))
    P.crit(5, t_only[1.45][0] == 0 and 0 < w16 < 0.5 * w22
              and abs(t_only[1.55][1][0] - t_only[2.2][1][0]) <= 25,
           f"title box px at 1.45 / 1.55 / 2.2 s: {[t_only[t][0] for t in (1.45, 1.55, 2.2)]}, boxes {t_only[1.55][1]} then "
           f"{t_only[2.2][1]} "
           "left edges within 25 px, the camera drifting (wipes in from the left at 1.5 s)")
    P.shared([1.0, 2.5, 4.0, 6.5, 10.5])
    P.crit("S3", None, "no hold marked: the camera drifts through every scene")
    finish(P, [(0.8, "ae16-3d-photo-gallery.mp4", 30.0, "photo assembling from tiles"),
               (2.5, "ae16-3d-photo-gallery.mp4", 32.5, "photo with title box"),
               (3.8, "ae16-3d-photo-gallery.mp4", 35.0, "tiles scatter"),
               (4.0, "ae16-3d-photo-gallery.mp4", 37.5, "transition"),
               (6.0, "ae16-3d-photo-gallery.mp4", 27.5, "next photo"),
               (10.5, "ae16-3d-photo-gallery.mp4", 41.25, "last photo")])


def _band_env(path, lo, hi, hop):
    with av.open(str(path)) as c:
        sr = c.streams.audio[0].rate
        x = np.concatenate([f.to_ndarray().reshape(-1, f.samples).mean(0) for f in c.decode(audio=0)])
    n, win = int(sr * hop), 4096
    idx = np.arange(0, len(x) - win, n)
    spec = np.abs(np.fft.rfft(x[idx[:, None] + np.arange(win)] * np.hanning(win), axis=1))
    f = np.fft.rfftfreq(win, 1 / sr)
    return spec[:, (f >= lo) & (f < hi)].sum(1), hop


def test_b30_particle_visualizer(comfy_d, tmp_path):
    P = Piece(comfy_d, "b30_particle_visualizer", tmp_path)
    clip = P.render()
    q = P.prompt
    ts = [round(1.0 + 0.2 * i, 2) for i in range(40)]
    spec = _is("C2V_SpectrumLayer")
    first = next(k for k, v in q.items() if v["class_type"] == "C2V_SpectrumLayer" and v["inputs"]["bands"] == 24)

    def ring_only(e):
        _only(spec, "#000000")(e)
        for k, v in e.items():
            if v["class_type"] == "C2V_SpectrumLayer" and k != first:
                v["inputs"]["fill"] = "rgba(0,0,0,0)"
    rs, _ = P.stills(ts, edit=ring_only)
    cx, cy = 960, 540
    yy, xx = np.mgrid[0:1080, 0:1920]
    rad = np.hypot(xx - cx, yy - cy)
    mean_r, sym, comps = [], [], []
    for t in ts:
        m = rs[t].max(-1) > 128
        mean_r.append(float(rad[m].mean()))
        bx = _box(m)
        sh = (bx[0] + bx[1]) - 1919
        mir = cv2.dilate(np.roll(m[:, ::-1], sh, axis=1).astype(np.uint8), np.ones((7, 7), np.uint8)) > 0
        sym.append(float((m & ~mir).sum() / max(m.sum(), 1)))
        comps.append(cv2.connectedComponents(m.astype(np.uint8))[0] - 1)
    env, _ = _rms_env(ASSETS / "c2v_particles_music.flac", 0.05)
    hop = 0.05
    loud = [float(env[int(t / hop)]) for t in ts]
    r = float(np.corrcoef(mean_r, loud)[0, 1])
    P.crit(1, r > 0.6, f"loop outline alone, 40 frames 1.0-8.8 s: mean radius {min(mean_r):.1f}-{max(mean_r):.1f} px; "
                       f"correlation with the music's loudness (Python, 50 ms RMS) {r:.3f}")
    P.crit(2, all(c == 1 for c in comps) and max(sym) < 0.08,
           f"the outline is one closed piece in every frame (components {sorted(set(comps))}) and mirror-symmetric "
           f"left to right about its own centre (outline px more than 3 px from the mirrored outline: at most {max(sym):.3f})")
    dust = _is("C2V_ParticlesLayer")
    ds, _ = P.stills(ts, edit=_only(dust, "#000000"))
    anim = next(k for k, v in q.items() if v["class_type"] == "C2V_Animate" and v["inputs"]["property"] == "params.opacity_scale")

    def steady(e):
        _only(dust, "#000000")(e)
        e[anim]["inputs"]["value"] = ["9970", 0]
        e["9970"] = {"class_type": "C2V_Keyframes", "inputs": {"keys": "0: 1", "easing": "linear"}}
    d1, _ = P.stills(ts, edit=steady)
    ratio = [float(ds[t].astype(float).sum() / max(d1[t].astype(float).sum(), 1)) for t in ts]
    lowenv, h2 = _band_env(ASSETS / "c2v_particles_music.flac", 20, 250, 0.01)
    sm, y = [], 0.0
    for x in np.sqrt(lowenv):
        y += (x - y) * (1 - math.exp(-h2 / (0.01 if x > y else 0.2)))
        sm.append(y)
    lowv = [float(sm[int(t / h2)]) for t in ts]
    r2 = float(np.corrcoef(ratio, lowv)[0, 1])
    P.crit(3, r2 > 0.6, f"particles alone, brightness with the audio-driven opacity_scale / with it fixed at 1, 40 frames: "
                        f"{min(ratio):.2f}-{max(ratio):.2f}; correlation with the music's 20-250 Hz level (Python, "
                        f"10 ms attack, 200 ms release as the Audio Feature) {r2:.3f}")
    tt = [0.5, 2.5, 5.0, 7.5, 9.9]
    fill = next(k for k, v in q.items() if v["class_type"] == "C2V_ShapeLayer" and v["inputs"]["fill"] == "#ffffff")
    bs, _ = P.stills(tt, edit=_only(lambda v: v["class_type"] == "C2V_ShapeLayer" and v["inputs"].get("fill") == "#ffffff", "#000000"))
    full_w = round(q[fill]["inputs"]["width"] * 1920)
    errs = []
    for t in tt:
        b = _box(bs[t].max(-1) > 128)
        w = (b[1] - b[0] + 1) if b else 0
        errs.append(round(w - full_w * t / 10.0, 1))
    P.crit(4, max(abs(e) for e in errs) <= 3, f"progress fill width minus {full_w} px x t / 10 at {tt}: {errs} px")
    words = next(k for k, v in q.items() if v["class_type"] == "C2V_Animate" and v["inputs"]["property"] == "y")
    ws, _ = P.stills([1.0, 3.0, 5.0, 7.0, 9.0], edit=_only(lambda v: v["class_type"] == "C2V_Animate" and v["inputs"]["property"] == "y", "#000000"))
    ys = []
    for t in (1.0, 3.0, 5.0, 7.0, 9.0):
        prof = ws[t][:, 1700:].max(-1).max(1).astype(float)
        ys.append(prof)
    shifts = []
    for a, b in zip(ys, ys[1:]):
        best = min(range(-260, 1), key=lambda s: float(np.abs(np.roll(a, s)[300:780] - b[300:780]).mean()))
        shifts.append(best)
    P.crit(5, max(shifts) - min(shifts) <= 1, f"vertical words: shift every 2 s {shifts} px (constant scroll)")
    clip.frames([0])
    adur = _rms_env(clip.path)[1]
    P.crit(6, abs(adur - clip.n / 30) < 0.1, f"audio {adur:.2f} s for {clip.n / 30:.2f} s of picture")
    P.shared([0.5, 3.0, 6.0, 9.5])
    P.crit("S3", None, "no hold marked")
    finish(P, [(0.3, "ae12-particle-audio-visualizer.mp4", 0.25, "window opens"),
               (1.2, "ae12-particle-audio-visualizer.mp4", 1.25, "title in"),
               (2.5, "ae12-particle-audio-visualizer.mp4", 2.5, "ring and particles"),
               (4.0, "ae12-particle-audio-visualizer.mp4", 4.0, ""),
               (5.9, "ae12-particle-audio-visualizer.mp4", 5.9, "end")])


def test_b31_year_review(comfy_d, tmp_path):
    P = Piece(comfy_d, "b31_year_review", tmp_path)
    P.render()
    q = P.prompt
    ts = [round(2.0 + 0.1 * i, 2) for i in range(11)] + [3.2, 3.6, 5.0]
    st, _ = P.stills(ts, edit=_only(lambda v: v["class_type"] == "C2V_Group" and v["inputs"].get("duration") == 6.4,
                                    "#000000"))
    win = (slice(round(0.2 * 1080 - 46), round(0.2 * 1080 + 46)), slice(560, 1000))
    steps = [int((np.abs(st[a][win].astype(int) - st[b][win].astype(int)).max(-1) > 30).sum())
             for a, b in zip(ts[:11], ts[1:11])]
    still = [int(np.abs(st[3.0][win].astype(int) - st[t][win].astype(int)).max()) for t in (3.2, 3.6, 5.0)]
    P.crit(1, max(still) <= 3 and steps[0] > 0,
           f"day slot window: max change from 3.0 s at 3.2 / 3.6 / 5.0 s {still} (settled; antialiasing only), moving before ({steps[0]} px "
           "changed 2.0-2.1 s)")
    P.crit(2, np.mean(steps[:5]) > 2 * np.mean(steps[5:]) and steps[-1] == 0,
           f"day slot px changed per 0.1 s from 2.0 to 3.0 s: {steps} (slowing down)")
    chart = _is("C2V_ChartLayer")
    cs, _ = P.stills([3.0, 4.0], edit=_only(chart, "#000000"))
    data = [int(r.split(",")[1]) for r in next(v for v in q.values() if v["class_type"] == "C2V_ChartLayer")["inputs"]["data"].split("\n")[1:]]
    ink = cs[3.0].max(-1) > 40
    ink[:540] = False
    bottoms = [int(np.nonzero(ink[:, x])[0].max()) for x in range(1080) if ink[:, x].any()]
    rows_lab = np.nonzero(ink.any(1))[0]
    bands = np.split(rows_lab, np.nonzero(np.diff(rows_lab) > 1)[0] + 1)
    base = int(bands[-2][-1]) if len(bands) > 1 else max(bottoms)
    bars = ink[:base + 1]
    cols = np.nonzero(bars.any(0))[0]
    cruns = np.split(cols, np.nonzero(np.diff(cols) > 1)[0] + 1)
    hts = [base + 1 - int(np.nonzero(bars[:, r].any(1))[0].min()) for r in cruns]
    nz = [d for d in data if d > 0]
    big = [(h, d) for h, d in zip(hts, nz) if d >= 5] if len(hts) == len(nz) else []
    ref_h, ref_d = max(big) if big else (1, 1)
    err = max(abs(h / ref_h * ref_d / d - 1) for h, d in big) if big else 9.0
    white =cs[4.0].min(-1) > 230
    P.crit(3, err <= 0.03 and white.any(1).sum() > 50,
           f"hourly bars at 3.0 s: {len(hts)} bars for {len(nz)} non-zero hours, heights vs data "
           f"largest relative error {err:.3f} (bars of 5 and more); at 4.0 s the highlighted bar is white "
           f"({int(white.sum())} px)")
    lines = [k for k, v in q.items() if v["class_type"] == "C2V_ShapeLayer" and v["inputs"].get("shape") == "path"
             and v["inputs"].get("stroke_color", "").startswith("rgba(123")]
    dists = []
    for li in lines[:4]:
        start = 6.0 + q[li]["inputs"]["start"]
        t = round(start + 0.6, 3)

        def one(e, li=li):
            g = next(k for k, v in e.items() if v["class_type"] == "C2V_Group" and any(
                _reaches(e, x[0], lambda w: w is e[li]) for n, x in v["inputs"].items() if n.startswith("layers.")
                and isinstance(x, list)) and sum(n.startswith("layers.") for n in v["inputs"]) > 10)
            ins = e[g]["inputs"]
            mine = [x for n, x in ins.items() if n.startswith("layers.")]
            i = next(j for j, x in enumerate(mine) if _reaches(e, x[0], lambda w: w is e[li]))
            for n in [n for n in ins if n.startswith("layers.")]:
                del ins[n]
            ins["layers.layer0"], ins["layers.layer1"] = mine[i], mine[i + 1]
            top = next(k for k, v in e.items() if v["class_type"] == "C2V_Group" and v["inputs"].get("start") == 6.0)
            e[top]["inputs"].pop("layers.layer2", None)
        a, _ = P.stills([t], edit=lambda e, li=li: (one(e, li), _only(lambda v: v["class_type"] == "C2V_Group" and v["inputs"].get("start") == 6.0, "#000000")(e)))
        f = a[t].astype(int)
        dot = (f[..., 0] > 120) & (f[..., 2] > 200) & (f[..., 1] > 100)
        lin = (f.max(-1) > 60) & ~cv2.dilate(dot.astype(np.uint8), np.ones((9, 9), np.uint8)).astype(bool)
        ys, xs = np.nonzero(dot)
        cy, cx = ys.mean(), xs.mean()
        ly, lx = np.nonzero(lin)
        dists.append(round(float(np.hypot(ly - cy, lx - cx).min()), 1))
    P.crit(4, max(dists) <= 20, f"4 pull-request dots, each alone with its line 0.6 s after it starts: distance from the "
                                f"dot centre to the nearest drawn line px {dists} (dot radius 14 px: the line ends at the dot)")
    bs, _ = P.stills([10.7, 11.9])
    box = (slice(400, 500), slice(470, 610))
    P.crit(5, int(np.abs(bs[10.7][box].astype(int) - bs[11.9][box].astype(int)).max()) <= 2,
           "counter area identical at 10.7 and 11.9 s (count finished at 238)")
    P.shared([2.0, 4.0, 7.5, 9.5, 11.5])
    P.crit("S3", None, "no hold marked")
    finish_tall(P, [(1.6, "rm-github-unwrapped.mp4", 26.25, "day / hour slots spin"),
               (3.6, "rm-github-unwrapped.mp4", 28.5, "settled, bar highlighted"),
               (7.6, "rm-github-unwrapped.mp4", 33.5, "dots fly in on lines"),
               (9.5, "rm-github-unwrapped.mp4", 35.5, "count rises"),
               (11.5, "rm-github-unwrapped.mp4", 37.5, "end")], 480, 480)


def test_b32_game_trailer(comfy_d, tmp_path):
    P = Piece(comfy_d, "b32_game_trailer", tmp_path)
    clip = P.render()
    q = P.prompt
    grid = next(k for k, v in q.items() if v["class_type"] == "C2V_BeatGrid")
    probe = {k: q[k] for k in q if _reaches(q, grid, lambda v, k=k: v is q[k])}
    probe["990"] = {"class_type": "PreviewAny", "inputs": {"source": [grid, 0]}}
    times = json.loads(P.comfy.run(probe)["outputs"]["990"]["text"][0])
    fps = 24
    comp = next(k for k, v in q.items() if v["class_type"] == "C2V_Composition")

    def no_flash(e):
        ins = e[comp]["inputs"]
        e[comp]["inputs"] = {k: v for k, v in ins.items() if k != "layers.layer2"}
    cuts = [t for t in times[1:5]]
    fr = sorted({round(t * fps) + d for t in cuts for d in range(-3, 4)})
    vs, _ = P.stills([f / fps for f in fr], edit=no_flash)
    found = []
    for t in cuts:
        c = round(t * fps)
        win = [c + d for d in range(-2, 4)]
        diffs = [float(np.abs(vs[f / fps].astype(int) - vs[(f - 1) / fps].astype(int)).mean()) for f in win]
        found.append((round(t * fps, 1), win[int(np.argmax(diffs))]))
    P.crit(1, all(abs(a - b) <= 1 for a, b in found),
           f"cuts (largest frame change near each Beat Grid time, every 4th beat, flashes off): (beat frame, cut frame) "
           f"{found}")
    pk = [round(t, 4) for t in cuts]
    after = [round(t + 8 / fps, 4) for t in cuts]
    with_f, _ = P.stills(pk + after)
    without, _ = P.stills(pk + after, edit=no_flash)
    peak = [round(float(with_f[t].mean() - without[t].mean()), 1) for t in pk]
    gone = [int(np.abs(with_f[t].astype(int) - without[t].astype(int)).max()) for t in after]
    P.crit(2, min(peak) > 60 and max(gone) == 0,
           f"flash: brightness added on the cut frames {peak} levels; 8 frames later the frames equal the ones without "
           f"flashes (max diff {gone})")
    knight = round(cuts[0] + 0.1, 4), round(cuts[0] + 0.8, 4)

    def calm(e):
        for k, v in e.items():
            if v["class_type"] == "C2V_Camera":
                v["inputs"].pop("shake_anim", None)
    sh, _ = P.stills(list(knight), edit=lambda e: (no_flash(e), calm(e)))
    ns, _ = P.stills(list(knight), edit=no_flash)
    d0 = [int(np.abs(sh[t].astype(int) - ns[t].astype(int)).max()) for t in knight]
    P.crit(3, d0[0] > 20 and d0[1] == 0, f"second shot with vs without its impact shake, 0.1 s and 0.8 s after the cut: max "
                                         f"difference {d0} (shake that dies out in 0.5 s)")
    stag = next(v for v in q.values() if v["class_type"] == "C2V_Stagger")["inputs"]
    card = times[5] if len(times) > 5 else round(times[-1] + stag["interval"], 4)
    ct = [round((round(card * fps) + d) / fps, 4) for d in range(-6, 7)] + [round((round(card * fps) + 14) / fps, 4)]
    ts, _ = P.stills(ct, edit=no_flash)
    top = {t: float(ts[t][60:300].mean()) for t in ct}
    first = next((t for t in ct if top[t] < 20), None)

    def gold(f):
        f = f.astype(int)
        return int(((f[..., 0] > 150) & (f[..., 2] < 140) & (f[..., 0] - f[..., 2] > 60))[380:620, 600:1320].sum())
    g0, g1 = (gold(ts[t]) for t in (first, ct[-1])) if first else (0, 0)
    P.crit(4, first is not None and abs(first - card) <= 1.01 / fps and g1 > 5000,
           f"title card: first black frame at {first} s for the 6th Stagger time {card:.3f} s (Beat Grid gives {len(times)} "
           f"times, the next is the last + interval); gold title px "
           f"{g0} on that frame, {g1} 14 frames later")
    env, dur = _rms_env(clip.path)
    clip.frames([0])
    tail = env[-int(1.2 / 0.05):]
    P.crit(5, abs(dur - clip.n / fps) < 0.1 and tail[-4:].mean() < 0.35 * tail[:4].mean(),
           f"audio {dur:.2f} s for {clip.n / fps:.2f} s of picture; last 1.2 s RMS falls to "
           f"{tail[-4:].mean() / tail[:4].mean():.2f} of its start (fade)")
    P.shared([1.0, 3.0, 7.0, 11.0, 12.5])
    P.crit("S3", None, "the title card's embers keep moving; not a still hold")
    finish(P, [(1.0, "libtv-game.mp4", 0.5, "golden sorceress"), (3.0, "libtv-game.mp4", 2.5, "helmet close-up"),
               (5.0, "libtv-game.mp4", 20.0, "ice"), (7.0, "libtv-game.mp4", 22.5, "dragon"),
               (9.0, "libtv-game.mp4", 28.75, "purple lightning"), (12.0, "libtv-game.mp4", 37.0, "title card")])

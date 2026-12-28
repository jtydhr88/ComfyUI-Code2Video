from __future__ import annotations

import colorsys
import sys

import av
import numpy as np
from scipy import ndimage

from tests.bench_harness import Piece, comfy  # noqa: F401

BOTH_BACKENDS = True


def near(f, rgb, tol=40):
    return np.abs(f[..., :3].astype(int) - np.array(rgb)).max(-1) < tol


def white(f, thr=200):
    return f[..., :3].min(-1) > thr


def first(seq, cond, default=None):
    return next((x for x in seq if cond(x)), default)


def test_b01_logo_sting(comfy, tmp_path):
    P = Piece(comfy, "b01_logo_sting", tmp_path)
    clip = P.render()
    fps = 60
    stats = {}
    idx = list(range(0, 600))
    frames = {}

    def every(i, f):
        t = i / fps
        g = f.astype(int)
        red = (g[..., 0] > 150) & (g[..., 1] < 110) & (g[..., 2] < 120)
        dark = (g.max(-1) < 90) & ~red
        s = {"dark": int(dark.sum()), "red": int(red.sum())}
        if 1.2 <= t <= 3.0 and red.any():
            cy, cx = np.argwhere(red).mean(0)
            r = np.sqrt(red.sum() / np.pi)
            ys, xs = np.nonzero(dark[int(cy - r - 6):int(cy + r + 6), int(cx - r - 6):int(cx + r + 6)])
            d = np.hypot(ys + int(cy - r - 6) - cy, xs + int(cx - r - 6) - cx)
            ring = d < r + 4
            ang = np.degrees(np.arctan2(ys[ring] + int(cy - r - 6) - cy, xs[ring] + int(cx - r - 6) - cx))
            s["ring"] = (int(ring.sum()), float(np.ptp(np.unwrap(np.radians(np.sort(ang))))) if ring.any() else 0.0)
        if 3.0 <= t <= 3.8:
            s["area"] = int(ndimage.binary_fill_holes(dark).sum())
        if 4.4 <= t <= 7.5:
            s["band"] = g[480:620].astype(np.int16)
        stats[i] = s
    with av.open(str(clip.path)) as c:
        for i, fr in enumerate(c.decode(video=0)):
            every(i, fr.to_ndarray(format="rgb24"))
    n = i + 1
    del frames, idx
    f = lambda t: stats[round(t * fps)]  # noqa: E731
    full = f(3.0)["dark"]
    grow = [f(1.2 + k / fps)["dark"] for k in range(0, 109)]
    disk = max(f(1.2 + k / fps)["red"] for k in range(5, 105))
    ok1 = n == 600 and grow[0] < 30 and all(b >= a - disk for a, b in zip(grow, grow[1:])) \
        and all(b >= a - 25 for a, b in zip(grow[::12], grow[12::12])) and 0.4 <= f(2.1)["dark"] / full <= 0.75
    P.crit(1, ok1, f"visible length at 2.1 s = {f(2.1)['dark'] / full:.2f} of full; frames {n}")
    rings = [f(t)["ring"] for t in np.arange(1.35, 2.5, 0.1)]
    P.crit(2, all(c > 0 and s < 2.2 for c, s in rings),
           "line meets the head circle from one side (angular spread of the line pixels round it < 2.2 rad); the "
           "2 px distance is measured in tests/test_shapes_text.py on the runtime")
    areas = [f(3.0 + k / fps)["area"] for k in range(0, 49)]
    P.crit(3, all(abs(b - a) <= 0.15 * a for a, b in zip(areas, areas[1:])) and min(areas) > 3 * full / 2,
           f"enclosed area per frame {min(areas)}-{max(areas)} px, largest step "
           f"{max(abs(b - a) / a for a, b in zip(areas, areas[1:])):.3f}")
    final = f(6.0)["band"]
    ink = final.max(-1) < 90
    cols = np.nonzero(ink.any(0))[0]
    runs = [r for r in np.split(cols, np.nonzero(np.diff(cols) > 8)[0] + 1) if len(r) > 10]
    starts = [first(range(round(4.4 * fps), round(6.0 * fps)),
                    lambda i, r=r: (stats[i]["band"][:, r[0]:r[-1] + 1].max(-1) < 160).sum() > 20) / fps for r in runs]
    top = np.nonzero(ink.any(1))[0]
    hh = top[-1] - top[0]
    over = min(np.nonzero((stats[i]["band"].max(-1) < 90).any(1))[0][0] - top[0]
               for i in range(round(4.6 * fps), round(6.0 * fps)) if (stats[i]["band"].max(-1) < 90).any())
    gaps = np.diff(starts)
    P.crit(4, len(runs) == 5 and np.all(np.abs(gaps - 0.12) <= 1.01 / fps) and over >= -0.05 * hh - 1,
           f"starts {[round(s, 3) for s in starts]}, highest point {over} px vs resting (5 % = {0.05 * hh:.1f})")
    hold = [np.abs(stats[i]["band"] - stats[i + 1]["band"]).mean() for i in range(round(6.0 * fps), round(7.5 * fps))]
    P.crit(5, max(hold) < 0.2, f"6.0-7.5 s largest mean difference of adjacent frames {max(hold):.3f}")
    P.shared([1.0, 2.1, 3.4, 5.2, 9.6])
    P.crit("S3", max(hold) < 0.2, "the 6.0-7.5 s hold (criterion 5)")
    P.finish([0.2, 0.6, 1.0, 1.6, 2.1, 2.8, 3.4, 4.2, 5.2, 6.5, 7.9, 9.6],
             ["libtv-brand.jpg", "libtv-brand-zoomA.jpg"])


def test_b02_kinetic_type(comfy, tmp_path):
    P = Piece(comfy, "b02_kinetic_type", tmp_path)
    clip = P.render()
    fps = 30
    keep_idx = set(range(0, 54)) | set(range(90, 180, 15)) | set(range(180, 271)) | set(range(270, 360))
    frames = {i: f[::2, ::2].copy() for i, f in clip.frames(keep_idx).items()}
    solid = frames[0].max(-1) > 200
    cols = np.nonzero(solid.any(0))[0]
    letters = [r for r in np.split(cols, np.nonzero(np.diff(cols) > 3)[0] + 1) if len(r) > 10]
    switch, inside = [], []
    for r in letters:
        inner = ndimage.binary_erosion(solid[:, r[0]:r[-1] + 1], iterations=6)
        means = [frames[i][:, r[0]:r[-1] + 1][inner].mean() for i in range(0, 54)]
        switch.append(first(range(54), lambda i, m=means: m[i] < 128) / fps)
        inside.append(float(frames[50][:, r[0]:r[-1] + 1][inner].mean()))
    P.crit(1, len(letters) == 4 and np.all(np.abs(np.diff(switch) - 0.08) <= 1.01 / fps) and max(inside) <= 3,
           f"switch times {[round(s, 3) for s in switch]}, inside mean {max(inside):.1f} (background 0)")
    st, _ = P.stills([3.5])
    f = st[3.5][::2, ::2].astype(int)
    rows = np.nonzero((f.max(-1) > 120).any(1))[0]
    bands = [b for b in np.split(rows, np.nonzero(np.diff(rows) > 4)[0] + 1) if len(b) > 20]
    tops = [b[0] for b in bands]
    lefts = [np.nonzero((f[b[0]:b[-1]].max(-1) > 120).any(0))[0][[0, -1]] for b in bands]
    P.crit(2, len(bands) == 5 and max(np.diff(tops)) - min(np.diff(tops)) <= 1
           and max(x[0] for x in lefts) - min(x[0] for x in lefts) <= 1,
           f"row tops {tops} (half size), lossless frame")
    loop, _ = P.stills([6.0, 7.0, 8.0])
    P.crit(3, np.array_equal(loop[6.0], loop[7.0]) and np.array_equal(loop[7.0], loop[8.0]),
           "lossless frames at 6.0, 7.0, 8.0 s identical (scroll period 1 s)")
    last = frames[359].max(-1) > 200
    cols = np.nonzero(last.any(0))[0]
    chars = [r for r in np.split(cols, np.nonzero(np.diff(cols) > 3)[0] + 1) if len(r) > 10]
    bottoms = [np.nonzero(last[:, r[0]:r[-1] + 1].any(1))[0][-1] for r in chars]
    arrive = [first(range(270, 360), lambda i, r=r: ((frames[i].max(-1) > 200)[:, r[0]:r[-1] + 1]
                                                     == last[:, r[0]:r[-1] + 1]).mean() > 0.995) for r in chars]
    P.crit(4, len(chars) == 4 and max(bottoms) - min(bottoms) <= 2 and len(set(arrive)) == 4,
           f"arrival frames {arrive}, baselines {bottoms}; narrowing while turning seen on the sheet")
    P.shared([0.75, 3.5, 7.0, 10.2])
    P.finish([0.3, 1.0, 2.2, 3.5, 4.5, 6.2, 7.5, 9.2, 9.8, 10.5, 11.9], ["ae01-kinetic-typography-pack-zoom.jpg"])


def _plate(img):
    band = img[780:888, 60:1100].astype(int)
    plate = near(band, (11, 11, 15), 6)
    ink = white(band)
    iy, ix = np.nonzero(ink[:, :700])
    il, ir = ix.min(), ix.max()
    ls, rs = [], []
    for y in sorted(set(iy.tolist())):
        x = il - 3
        while x > 0 and (plate[y, x - 1] or ink[y, x - 1]):
            x -= 1
        ls.append(x)
        x = ir + 3
        while x < plate.shape[1] - 1 and (plate[y, x + 1] or ink[y, x + 1]):
            x += 1
        rs.append(x)
    return int(np.median(ls)) + 60, int(np.median(rs)) + 60, il + 60, ir + 60


def test_b03_lower_third_callout(comfy, tmp_path):
    P = Piece(comfy, "b03_lower_third_callout", tmp_path)
    clip = P.render()
    st, _ = P.stills([1.4, 9.6667])
    pads = []
    for t in (1.4, 9.6667):
        pl, pr, il, ir = _plate(st[t])
        pads.append((il - pl, pr - ir))
    P.crit(1, all(abs(a - b) <= 2 for a, b in pads),
           f"ink padding left / right {pads[0]} for 'Mara Lindqvist', {pads[1]} for 'Jun Okafor-Lee' (lossless)")
    fr = clip.frames(range(20, 40))
    pl, pr, _, _ = _plate(st[1.4])
    right = {}
    for i in range(20, 40):
        band = fr[i][800:880, pl:pr + 1]
        w_ = np.nonzero(white(band).any(0))[0]
        right[i] = int(w_.max()) if len(w_) else -1
    s0 = first(range(20, 40), lambda i: right[i] >= 0)
    full = max(right.values())
    s1 = first(range(20, 40), lambda i: right[i] >= full - 2)
    P.crit(2, s0 is not None and s1 is not None and (s1 - s0) / 30 <= 0.3 + 1 / 30
           and all(right[i] <= right[i + 1] + 2 for i in range(s0, 39)),
           f"name ink from frame {s0} to the full width at frame {s1} ({(s1 - s0) / 30:.2f} s), never shrinking")
    co, _ = P.stills([8.0])
    img = co[8.0]
    reg = img[120:320, 1250:1920]
    wm = white(reg, 215)
    row = int(np.argmax(wm.sum(1)))
    xs = np.nonzero(wm[row])[0]
    runs = np.split(xs, np.nonzero(np.diff(xs) > 2)[0] + 1)
    sh = max(runs, key=len)
    title = wm[max(0, row - 60):row - 4]
    tx = np.nonzero(title.any(0))[0]
    P.crit(3, abs(int(sh[-1]) - int(tx.max())) <= 2,
           f"shoulder ends at x {sh[-1] + 1250}, title ink ends at x {tx.max() + 1250} (lossless, 8.0 s)")
    cf = clip.frames(range(160, 270))
    tx_, ty_ = round(0.62 * 1920), round(0.44 * 1080)
    ex, ey = round(0.7 * 1920), round(0.2 * 1080)
    wins = {"ring": (ty_ - 30, ty_ + 30, tx_ - 30, tx_ + 30),
            "leader": ((ty_ + ey) // 2 - 12, (ty_ + ey) // 2 + 12, (tx_ + ex) // 2 - 12, (tx_ + ex) // 2 + 12),
            "shoulder": (ey - 6, ey + 6, ex + 60, ex + 120),
            "title": (ey - 55, ey - 8, ex, ex + 200),
            "subtitle": (ey + 8, ey + 45, ex, ex + 200)}
    starts = {}
    for k, (y0, y1, x0, x1) in wins.items():
        base = cf[160][y0:y1, x0:x1].astype(int)
        starts[k] = first(range(160, 270), lambda i: (np.abs(cf[i][y0:y1, x0:x1].astype(int) - base).max(-1) > 60).sum() > 8)
    order = [starts[k] for k in ("ring", "leader", "shoulder", "title", "subtitle")]
    P.crit(4, None not in order and all(a <= b for a, b in zip(order, order[1:])), f"first frames {starts}")
    def video_only(q):
        for k in ("layers.layer1", "layers.layer2", "layers.layer3"):
            del q["31"]["inputs"][k]
    under, _ = P.stills([2.0, 3.0], edit=video_only)
    full_, _ = P.stills([2.0, 3.0])
    outside = np.ones((1080, 1920), bool)
    outside[700:1000, 0:1000] = False
    diffs = [int(np.abs(full_[t].astype(int) - under[t].astype(int)).max(-1)[outside].max()) for t in (2.0, 3.0)]
    P.crit(5, max(diffs) == 0, f"outside the lower third, max difference to the video alone {diffs} (lossless)")
    P.shared([1.4, 2.5, 6.6, 9.6667])
    P.crit("S3", None, "the hold (1.6-4.5 s) sits on moving video; the strip itself is checked by eye")
    P.finish([0.6, 0.9, 1.3, 2.5, 4.4, 5.0, 5.8, 6.6, 7.5, 8.8, 9.5, 9.67],
             ["ae03-dual-box-lower-third-zoom.jpg", "ae17-callout-point-zoom.jpg"])


ROWS = [("#e8553a", 46), ("#2f5bd3", 27), ("#f2a541", 17), ("#3aa17e", 10)]


def _rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def test_b04_data_card(comfy, tmp_path):
    P = Piece(comfy, "b04_data_card", tmp_path)
    clip = P.render()
    fps = 60
    card = clip.frames(range(0, 120))
    moving = [np.abs(card[i][150:760, 1250:1900].astype(int) - card[i + 1][150:760, 1250:1900].astype(int)).mean()
              for i in range(0, 119)]
    P.crit(1, max(moving[60:]) < 0.2 and max(moving[6:54]) > 1,
           f"card region still after 1.0 s (largest adjacent-frame mean difference {max(moving[60:]):.3f}); digits "
           "kept inside their cells is checked by eye")
    P.crit(2, None, "the big number's value needs OCR; the counter is computed from the same keyframes")
    last = clip.frames([659])[659]
    centres = []
    for col, _ in ROWS:
        ys, xs = np.nonzero(near(last[:, 380:1250], _rgb(col), 50))
        centres.append(int(np.median(ys)))
    tops = []
    for c in centres:
        ink = (last[c - 40:c + 40, 230:400].max(-1) < 90)
        tops.append(int(np.nonzero(ink.any(1))[0][0]) + c - 40)
    sp = np.diff(tops)
    P.crit(6, max(sp) - min(sp) <= 1 and any(v["class_type"] == "C2V_Group" and v["inputs"].get("layout") == "column"
                                            for v in P.prompt.values()),
           f"row tops {tops} from the Group column layout (no per-row y)")
    fr = clip.frames(range(420, 660))
    bad, right_x = [], {k: [] for k in range(4)}
    for i, f in fr.items():
        t = i / fps
        for k, ((col, pct), c) in enumerate(zip(ROWS, centres)):
            line = near(f[c - 2:c + 3, 380:1250], _rgb(col), 50).any(0)
            xs = np.nonzero(line)[0]
            lit = len(np.split(xs, np.nonzero(np.diff(xs) > 3)[0] + 1)) if len(xs) else 0
            e = min(max((t - (7.0 + 0.3 + 0.4 * k)) / 1.5, 0), 1)
            if e < 0.34:
                continue
            want = int(np.floor(int(np.floor(pct * e + 0.5)) * 20 / 100 + 0.5))
            if lit != want:
                bad.append((i, k, lit, want))
            pc = near(f[c - 30:c + 30, 1450:1700], _rgb(col), 70).any(0)
            if pc.any() and e > 0.2:
                right_x[k].append(int(np.nonzero(pc)[0].max()))
    P.crit(3, not bad, f"{len(bad)} row-frames off (frame, row, lit, round(pct x 20 / 100)): "
                             f"{bad[:4]}")
    jit = {k: (min(v), max(v)) for k, v in right_x.items() if v}
    P.crit(4, all(b - a <= 1 for a, b in jit.values()), f"right edge of the percent column per row {jit}")
    tot = sum(v["inputs"]["to"] for v in P.prompt.values() if v["class_type"] == "C2V_CounterLayer"
              and v["inputs"].get("suffix") == "%" and not v["inputs"].get("prefix"))
    P.crit(5, tot == 100, f"the four percent counters end at {tot}")
    P.shared([0.5, 3.0, 8.0, 10.9])
    P.finish([0.3, 0.8, 1.5, 2.5, 4.0, 5.5, 7.2, 7.8, 8.6, 9.5, 10.9], ["libtv-data.jpg", "libtv-data-zoomA.jpg"])


def test_b06_product_ui(comfy, tmp_path):
    P = Piece(comfy, "b06_product_ui", tmp_path)
    clip = P.render()
    fps = 30
    fr = clip.frames(range(180, 205))
    green = {i: int(near(f[300:800, 600:1300], (43, 182, 115), 40).sum()) for i, f in fr.items()}
    click = int(np.ceil(6.35 * fps))
    on = first(sorted(green), lambda i: green[i] > 200)
    P.crit(1, on is not None and click <= on <= click + 3,
           f"click at frame {click}, the switch turns green at frame {on}; the tip inside the switch box is checked by "
           "eye")
    P.crit(2, None, "cursor distance to the centre during the push-in is not measured")
    st, _ = P.stills([5.0])
    img = st[5.0].astype(int)
    bar = (img.max(-1) < 70) & (img.min(-1) > 15)
    cols = np.arange(700, 1200, 25)
    tops = [int(np.nonzero(bar[:, c])[0].min()) for c in cols if bar[:, c].any()]
    slope = np.degrees(np.arctan(np.polyfit(cols[:len(tops)], tops, 1)[0])) if len(tops) > 5 else 99
    P.crit(3, abs(slope) < 0.2, f"top edge of the window at 5.0 s tilted {slope:.3f} degrees (lossless)")
    yl = clip.frames(range(288, 307))
    cnt = [int(near(yl[i], (255, 209, 102), 50).sum()) for i in sorted(yl)]
    P.crit(4, all(b >= a - 30 for a, b in zip(cnt, cnt[1:])) and cnt[-1] > cnt[0] + 200,
           f"yellow (arrow, label) pixels 9.6-10.2 s {cnt[0]} -> {cnt[-1]}, never shrinking by more than H.264 noise "
           "(the bubble pops in after); the tip-to-button distance is checked by eye")
    url = clip.frames(range(375, 450))
    y0, y1 = round(0.66 * 1080) - 45, round(0.66 * 1080) + 45
    rights, caret = {}, {}
    for i, f in url.items():
        w_ = white(f[y0:y1, 1100:1919], 180)
        xs = np.nonzero(w_.any(0))[0]
        rights[i] = int(xs.max()) if len(xs) else -1
        tall = w_.sum(0)
        caret[i] = bool(len(xs)) and tall[xs.max()] >= 40
    typing = [rights[i] for i in range(379, 419)]
    steps = sum(1 for a, b in zip(typing, typing[1:]) if b > a)
    blink = [caret[i] for i in range(421, 450)]
    flips = [i for i, (a, b) in enumerate(zip(blink, blink[1:])) if a != b]
    P.crit(5, all(b >= a for a, b in zip(typing, typing[1:])) and steps >= 18
           and len(flips) >= 2 and all(6 <= b - a <= 9 for a, b in zip(flips, flips[1:])),
           f"the line grows on {steps} of 39 frames while typing (23 characters in 1.38 s); caret on / off flips at "
           f"frames {[421 + x for x in flips]} after typing (0.25 s = 7.5 frames)")
    P.shared([1.0, 3.0, 7.0, 10.0, 14.5])
    P.finish([0.8, 2.0, 3.0, 4.5, 6.0, 6.5, 8.0, 9.9, 10.6, 12.0, 13.3, 14.8],
             ["rm-supermotion.jpg", "ae05-website-promo.jpg"])


def test_b08_particles_glow_title(comfy, tmp_path):
    P = Piece(comfy, "b08_particles_glow_title", tmp_path)
    clip = P.render()
    base = P.shared([0.7, 2.25, 4.0, 6.3])

    def reseed(q):
        for k in ("2", "3", "4"):
            q[k]["inputs"]["seed"] += 100
    other, _ = P.stills([4.0], edit=reseed)
    P.crit(1, not np.array_equal(base[4.0], other[4.0]),
           f"same seed: identical (S2); seeds + 100: {int((np.abs(base[4.0].astype(int) - other[4.0].astype(int)).max(-1) > 30).sum())} px differ")
    P.crit(2, None, "dot count and blur tiers come from the params (rate x lifetime with prewarm, softness 0.1 / 0.5 "
                    "/ 0.9); not measured on pixels")
    last = clip.frames([60])[60]
    title = (last[400:560].astype(int).max(-1) > 170)
    cols = np.nonzero(title.sum(0) > 6)[0]
    letters = [r for r in np.split(cols, np.nonzero(np.diff(cols) > 6)[0] + 1) if len(r) > 15]

    def still_letters(q):
        for k in ("10", "13"):
            del q[k]["inputs"]["properties"]
        q["26"]["inputs"]["layers.layer5"] = ["24", 0]
        del q["26"]["inputs"]["layers.layer6"], q["26"]["inputs"]["layers.layer7"]
    ts = [n / 30 for n in range(6, 40)]
    fr, _ = P.stills(ts, edit=still_letters)
    appear = []
    for r in letters:
        full = title[:, r[0]:r[-1] + 1].sum()
        appear.append(first(range(6, 40), lambda i: (fr[i / 30][400:560, r[0]:r[-1] + 1].astype(int).max(-1) > 170).sum()
                            > 0.3 * full))
    P.crit(3, len(letters) == 6 and None not in appear and all(a < b for a, b in zip(appear, appear[1:])),
           f"{len(letters)} letters appear at frames {appear} (lossless, the same timing without the random start "
           "offsets and the sparks, which cover other letters' columns while they fly in)")
    nosweep, _ = P.stills([2.25], edit=lambda q: q["26"]["inputs"].update({"layers.layer4": ["18", 0]}))
    d = np.abs(base[2.25].astype(int) - nosweep[2.25].astype(int)).max(-1) > 0
    ys, xs = np.nonzero(title)
    box = np.zeros_like(d)
    box[400 + ys.min() - 40:400 + ys.max() + 41, xs.min() - 40:xs.max() + 41] = True
    P.crit(4, d.any() and not (d & ~box).any(),
           f"the sweep changes {int(d.sum())} px, {int((d & ~box).sum())} outside the title box + 40 px (lossless)")
    cf = clip.frames(range(180, 240))
    dist = []
    ex = np.zeros((1080, 1920), bool)
    ex[360:600, 560:1360] = True
    ex |= np.ptp(cf[180].astype(int), -1) > 110
    for i in range(181, 194):
        f = cf[i].astype(int)
        ys, xs = np.nonzero((np.ptp(f, -1) > 110) & ~ex)
        dist.append(float(np.hypot(xs - 960, ys - 734).mean()) if len(xs) else 0.0)
    gone = int((np.ptp(cf[239].astype(int), -1) > 110)[620:].sum())
    P.crit(5, all(b >= a - 1 for a, b in zip(dist, dist[1:])) and gone < 30,
           f"mean distance 6.03-6.43 s {dist[0]:.0f} -> {dist[-1]:.0f} px, increasing; after 6.43 s pieces leave the "
           f"bottom edge and the mean of what is visible stops being a measure; {gone} confetti px in the last frame")
    hues = []
    for r in (letters[0], letters[-1]):
        px = last[400:560, r[0]:r[-1] + 1][title[:, r[0]:r[-1] + 1]].mean(0) / 255
        hues.append(colorsys.rgb_to_hsv(*px)[0] * 360)
    P.crit(6, abs(hues[0] - hues[1]) > 60, f"mean hue of the first / last letter {hues[0]:.0f} / {hues[1]:.0f} deg; "
                                           "colour travelling with each letter is tested on the runtime "
                                           "(tests/test_shapes_text.py)")
    P.finish([0.2, 0.5, 0.7, 0.9, 1.2, 2.2, 3.5, 5.0, 5.8, 6.2, 6.6, 7.9],
             ["ae16-3d-texts-zoom.jpg", "ae08-particle-text-line.jpg"])


def test_b09_glitch_title(comfy, tmp_path):
    P = Piece(comfy, "b09_glitch_title", tmp_path)
    clip = P.render()
    fps = 30
    hold_t = [1.0, 1.5, 2.0]
    a, _ = P.stills(hold_t)

    def plain(q):
        q["30"]["inputs"]["layers.layer2"] = ["16", 0]
    b, _ = P.stills(hold_t, edit=plain)
    d = [int(np.abs(a[t].astype(int) - b[t].astype(int)).max()) for t in hold_t]
    P.crit(1, max(d) <= 2, f"title with its effects vs the plain title at {hold_t} s: max difference {d} (lossless)")
    times = [n / fps for n in range(63, 105)]
    g, _ = P.stills(times)
    same = [np.array_equal(g[x], g[y]) for x, y in zip(times, times[1:])]
    jumps = [i + 64 for i, s in enumerate(same) if not s]
    gaps = np.diff([63, *jumps])
    P.crit(2, len(jumps) >= 8 and all(3 <= x <= 4 for x in gaps[1:]),
           f"lossless frames 63-104: changes at frames {jumps}, identical in between (steps {sorted(set(gaps.tolist()))})")
    live = (slice(40, 115), slice(1700, 1880))
    tag = ndimage.binary_erosion(a[1.5][live].max(-1) > 40, iterations=1)
    ref = a[1.5][live][tag]
    P.crit(3, all(np.array_equal(g[t][live][tag], ref) for t in times),
           f"the LIVE tag ({int(tag.sum())} px) above the adjustment layer is identical in every lossless frame "
           "2.1-3.5 s and at 1.5 s")
    img = g[times[10]].astype(int)
    rows = slice(470, 610)
    edges = []
    for ch in range(3):
        m = img[rows, 500:1500, ch] > 128
        xs = np.nonzero(m.any(0))[0]
        edges.append(int(xs.min()) + 500 if len(xs) else -1)
    P.crit(4, len(set(edges)) == 3, f"left edge of the title per channel R, G, B: {edges} (lossless); the offset "
                                    "equal to the parameter is not measured (the split varies by band)")
    P.crit(5, any(v["class_type"] == "C2V_CustomEffect" and "effect(" in v["inputs"]["glsl"]
                  for v in P.prompt.values()), "the strips effect's GLSL is a string input in the API workflow")
    fr = clip.frames(range(27, 63))
    hold = [np.abs(fr[i].astype(int) - fr[i + 1].astype(int)).mean() for i in range(27, 62)]
    P.crit("S3", max(hold) < 0.2, f"0.9-2.1 s hold: largest adjacent-frame mean difference {max(hold):.3f}")
    P.shared([0.5, 2.5, 4.62, 7.2])
    P.finish([0.3, 0.6, 1.5, 2.2, 2.5, 2.9, 3.3, 4.62, 5.5, 6.5, 7.2, 7.9],
             ["ae09-glitch-lines-title-zoom.jpg", "ae09-glitch-lines-title.jpg"])


def test_b10_lines(comfy, tmp_path):
    from code2video.kinds.route import project
    P = Piece(comfy, "b10_lines", tmp_path)
    clip = P.render()
    fr = clip.frames(list(range(0, 120)) + list(range(270, 420)) + [264, 372])
    assert clip.n == 420
    chart = {i: fr[i][480:600, 420:540].max(-1) > 150 for i in range(120)}
    x0, y0 = 480 - 54, 540 - 54
    ax = np.zeros((120, 120), bool)
    ax[:, int(x0 + 10.8 - 420) - 4:int(x0 + 10.8 - 420) + 5] = True
    ax[int(y0 + 97.2 - 480) - 4:int(y0 + 97.2 - 480) + 5, :] = True
    box_ = np.zeros((120, 120), bool)
    box_[int(y0 - 480) + 6:int(y0 + 108 - 480) - 14, int(x0 - 420) + 16:int(x0 + 108 - 420) - 2] = True
    trend = box_ & ~ax
    full_axes = (chart[119] & ax).sum()
    t_axes = first(range(120), lambda i: (chart[i] & ax).sum() >= 0.97 * full_axes)
    t_trend = first(range(120), lambda i: (chart[i] & trend).sum() > 3)
    P.crit(1, t_trend >= t_axes - 1, f"chart icon: axes complete at frame {t_axes}, trend line starts at {t_trend}")
    P.crit(2, None, "the plane on the route head: distance and heading are not measured on pixels")
    P.crit(3, None, "the km counter and the route are driven by the same keyframes (Value Math x 3150); the shown "
                    "value needs OCR")
    f = fr[372].astype(int)
    wh = f.min(-1) > 235
    red = (f[..., 0] > 180) & (f[..., 1] < 110)
    teal = (f[..., 1] > 130) & (f[..., 0] < 90)
    near_ribbon = ndimage.binary_dilation(red | teal, iterations=8)
    wh[400:680, 600:1320] = False
    P.crit(4, wh.sum() > 2000 and (wh & ~near_ribbon).sum() < (0.01 if sys.platform == "win32" else 0.015) * wh.sum(),
           f"{int(wh.sum())} white text px, {int((wh & ~near_ribbon).sum())} off the ribbons at 12.4 s; constant arc "
           "speed is the path_offset keyframes (linear)")
    hand = {i: fr[i][400:680, 600:1320].astype(int).max(-1) < 120 for i in range(270, 420)}
    rights = [np.nonzero(hand[i].any(0))[0][-1] if hand[i].any() else -1 for i in range(270 + 54, 270 + 114, 6)]
    P.crit(5, all(b >= a - 2 for a, b in zip(rights, rights[1:])) and rights[-1] > rights[0] + 300
           and (hand[270 + 116] ^ hand[419]).sum() < 20, f"write-on right edge {rights}")
    st, _ = P.stills([8.8])
    img = st[8.8].astype(int)
    route = ((img[..., 0] > 180) & (img[..., 1] < 120) & (img[..., 2] < 130)) | near(img, (29, 53, 87), 40)
    pts = [(-9.14, 38.72), (-3.70, 40.42), (-0.88, 41.65), (2.17, 41.39), (4.84, 45.76), (6.14, 46.20),
           (8.54, 47.37), (11.58, 48.14), (14.42, 50.08), (13.40, 52.52)]
    miss = []
    for lon, lat in pts:
        x, y = project(lon, lat, [-12, 35, 20, 56], "mercator")
        cx, cy = round(x * 1920), round(y * 1080)
        if not route[cy - 3:cy + 4, cx - 3:cx + 4].any():
            miss.append((lon, lat))
    P.crit(6, not miss, f"route (or the plane marker on its end) within 3 px of every projected point (lossless, "
                        f"8.8 s); missed {miss}")
    P.shared([2.0, 6.0, 11.0, 13.9])
    P.finish([0.5, 1.2, 2.0, 3.5, 4.6, 6.0, 7.5, 8.8, 9.8, 11.0, 12.5, 13.9],
             ["ae17-map-route-zoom.jpg", "ae10-text-paths-poster-zoom.jpg", "ae10-handstroke-write-on.jpg"])

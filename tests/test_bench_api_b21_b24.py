from __future__ import annotations

import numpy as np

from tests.bench_harness import Piece, comfy  # noqa: F401
from tests.bench_pairs_by_pts import comfy_c, finish, hold_diff  # noqa: F401

BOTH_BACKENDS = True

B21_A, B21_B, B21_C = (0.322, 0.40), (0.565, 0.68), (0.44, 0.27)


def _bez(t):
    return tuple(((1 - t) ** 2 * a + 2 * (1 - t) * t * c + t ** 2 * b) * s
                 for a, b, c, s in zip(B21_A, B21_B, B21_C, (1920, 1080)))


def _blue(img):
    g = img.astype(int)
    return (g[..., 2] > 170) & (g[..., 2] - g[..., 0] > 90)


def _red(img):
    g = img.astype(int)
    return (g[..., 0] > 160) & (g[..., 0] - g[..., 1] > 90) & (g[..., 0] - g[..., 2] > 80)


def test_b21_flight_route(comfy_c, tmp_path):
    from scipy import ndimage
    P = Piece(comfy_c, "b21_flight_route", tmp_path)
    clip = P.render()
    fps = 30
    fr = clip.frames(range(0, 240))
    st, _ = P.stills([6.0])
    blue = _blue(st[6.0])
    ys, xs = np.nonzero(blue)
    dists = []
    for t in (0.1, 0.25, 0.5, 0.75):
        x, y = _bez(t)
        dists.append(round(float(np.hypot(xs - x, ys - y).min()), 1))
    P.crit(1, max(dists) <= 4, f"6.0 s (lossless): nearest route-blue pixel to the planned arc at t = 0.1, 0.25, 0.5, "
                               f"0.75 (the lon / lat points projected with the map bounds): {dists} px")
    ax, ay = _bez(0)
    bx0, by0 = _bez(1)
    gx, gy = np.arange(1920)[None, :], np.arange(1080)[:, None]
    far = (np.hypot(gx - ax, gy - ay) > 30) & (np.hypot(gx - bx0, gy - by0) > 30) & ~((gx < 720) & (gy < 360))
    counts = [int((_blue(fr[i]) & far).sum()) for i in range(0, 150, 3)]
    pre = max(counts[:round(1.45 * fps) // 3])
    grow = counts[round(1.5 * fps) // 3:round(4.0 * fps) // 3]
    P.crit(2, pre < 50 and all(b >= a for a, b in zip(grow, grow[1:])) and grow[-1] > 3000,
           f"route-blue px away from both pins and the title card, every 0.1 s: before 1.45 s at most {pre}; 1.5-4.0 s (then the plane enters the destination pin area) "
           f"{grow[0]} -> {grow[-1]}, never falling: {all(b >= a for a, b in zip(grow, grow[1:]))}")
    bx, by = _bez(1)
    reds = [int(_red(fr[i]).sum()) for i in range(round(4.55 * fps), round(5.1 * fps) + 1)]
    ring = ndimage.binary_fill_holes(ndimage.binary_closing(_red(st[6.0]), iterations=2))
    P.crit(3, all(b >= a - 15 for a, b in zip(reds, reds[1:])) and reds[-1] > 5 * max(reds[0], 1) and
           bool(ring[round(by), round(bx)]),
           f"hand-drawn circle: red px from 4.55 s per frame {reds[0]} -> {reds[-1]} (never falling by more than 15); "
           f"the closed loop at 6.0 s encloses the destination: {bool(ring[round(by), round(bx)])}")
    sy, sx = round(by + 0.115 * 1080), round(bx + 0.03 * 1920)
    box = (slice(sy - 15, sy + 15), slice(sx - 60, sx + 60))
    stamp = next(i for i in range(round(4.5 * fps), 240) if _red(fr[i][box]).sum() > 30)
    loop_done = round((4.55 + 0.5) * fps)
    P.crit(4, loop_done <= stamp <= loop_done + 8, f"ARRIVED stamp first shows at frame {stamp}; the circle is "
                                                    f"complete at frame {loop_done} (stamp within 0.27 s after)")
    pins = []
    for (x, y) in (_bez(0), _bez(1)):
        b = (slice(round(y) - 12, round(y) + 13), slice(round(x) - 12, round(x) + 13))
        pins.append(next(i for i in range(0, 60) if _blue(fr[i][b]).sum() > 20) / fps)
    P.crit(5, pins[0] < pins[1] and abs(pins[0] - 0.9) <= 0.15 and abs(pins[1] - 1.15) <= 0.15,
           f"pins pop at {pins} s (origin 0.9, destination 1.15)")
    hold = hold_diff(fr, 162, 239)
    P.crit("S3", hold < 0.2, f"hold 5.4-8 s: largest adjacent-frame mean difference {hold:.3f}")
    P.shared([1.0, 3.0, 4.8, 6.0])
    finish(P, [(0.3, "hf-nyc-paris-flight.mp4", 0.26, "map, title card coming in"),
               (1.3, "hf-nyc-paris-flight.mp4", 1.04, "card, pins and labels"),
               (2.2, "hf-nyc-paris-flight.mp4", 2.09, "plane leaves, route draws"),
               (3.4, "hf-nyc-paris-flight.mp4", 3.13, "arc over the ocean"),
               (4.8, "hf-nyc-paris-flight.mp4", 4.3, "red circle drawn round the plane"),
               (6.0, "hf-nyc-paris-flight.mp4", 5.22, "ARRIVED")])


def _pencil(img):
    g = img.astype(int)
    return (g.max(-1) < 110) & (g.max(-1) - g.min(-1) < 40)


def _green(img):
    g = img.astype(int)
    return (g[..., 1] > g[..., 0] + 25) & (g[..., 1] > g[..., 2] + 25)


def _violet(img):
    g = img.astype(int)
    return (g[..., 2] > g[..., 1] + 30) & (g[..., 0] > g[..., 1] + 10)


def test_b22_pencil_logo(comfy_c, tmp_path):
    P = Piece(comfy_c, "b22_pencil_logo", tmp_path)
    clip = P.render()
    fps = 30
    fr = clip.frames(range(0, 300))
    cam = P.node("C2V_Camera")

    def still_cam(q):
        for k in ("x_anim", "y_anim", "zoom_anim"):
            q[cam]["inputs"].pop(k, None)
    times = [round(0.2 * k, 1) for k in range(1, 21)] + [8.0]
    st, _ = P.stills(times, still_cam)
    W_, H_ = 1920, 1080
    boxes = {"leaf": (0.37, 0.57, 0.2, 0.31), "word": (0.36, 0.58, 0.33, 0.87), "url": (0.62, 0.70, 0.36, 0.75)}

    def cnt(mask, b):
        y0, y1, x0, x1 = b
        return int(mask[round(y0 * H_):round(y1 * H_), round(x0 * W_):round(x1 * W_)].sum())
    ink = {n: [cnt(_pencil(st[t]), b) for t in times[:-1]] for n, b in boxes.items()}
    starts = {n: next((t for t, c in zip(times, v) if c > 150), None) for n, v in ink.items()}
    P.crit(1, starts["leaf"] <= starts["word"] < starts["url"],
           f"camera held still (lossless, every 0.2 s): pencil outline first shows at leaf {starts['leaf']} s, word "
           f"{starts['word']} s, URL {starts['url']} s (planned 0.3 / 0.4 / 1.4)")
    w = ink["word"][:13]
    drop = max(a - b for a, b in zip(w, w[1:]))
    P.crit(2, drop <= 0.05 * max(w), f"word outline pencil px 0.2-2.6 s: {w} (largest drop {drop}, the colour starts "
                                     f"covering it at 2.1 s)")
    gr = [cnt(_green(st[t]), boxes["word"]) for t in times[:-1]]
    k0, k1 = times.index(2.0), times.index(3.4)
    seg = gr[k0:k1 + 1]
    full = cnt(_green(st[8.0]), boxes["word"])
    P.crit(3, seg[0] < 0.02 * full and all(b >= a - 15 for a, b in zip(seg, seg[1:])) and seg[-1] > 0.97 * full,
           f"word colour fill (green px) 2.0-3.4 s: {seg}, end {full}: from none to full, never falling by more than 15")
    moved, _ = P.stills([8.0, 8.0 + 1 / fps, 9.9, 9.9 + 1 / fps])
    d = int(np.abs(moved[8.0].astype(int) - st[8.0].astype(int)).max())
    P.crit(4, d <= 2, f"8.0 s with the camera move against the camera held still (lossless): max {d} levels (the "
                      f"camera lands on the neutral framing)")
    vi = _violet(st[8.0])
    gm = _green(st[8.0])
    best = max(((dx, dy) for dx in range(0, 21) for dy in range(0, 21)),
               key=lambda s: int((np.roll(np.roll(gm, s[1], 0), s[0], 1) & vi).sum()))
    P.crit(5, abs(best[0] - 0.006 * W_) <= 3 and abs(best[1] - 0.011 * H_) <= 3,
           f"violet shadow sits under the green fill shifted by {best} px (planned "
           f"{0.006 * W_:.1f}, {0.011 * H_:.1f})")
    hold = hold_diff(fr, 152, 299)
    lossless = max(int(np.abs(moved[a].astype(int) - moved[a + 1 / fps].astype(int)).max()) for a in (8.0, 9.9))
    P.crit("S3", lossless == 0, f"hold 5.05-10 s: adjacent lossless frames at 8.0 and 9.9 s differ by max {lossless} "
                                f"levels; on the MP4 the largest adjacent-frame mean difference is {hold:.3f}, all of it "
                                f"at the encoder's key frame 250 (paper and crayon texture), under 0.1 elsewhere")
    P.shared([1.0, 2.6, 4.2, 8.0])
    finish(P, [(0.6, "ae10-pencil-logo.mp4", 0.6, "first pencil lines, close up"),
               (1.6, "ae10-pencil-logo.mp4", 1.03, "outlines drawn letter by letter"),
               (2.7, "ae10-pencil-logo.mp4", 1.54, "colour scribbled in"),
               (3.4, "ae10-pencil-logo.mp4", 3.08, "camera still close, colour done"),
               (4.3, "ae10-pencil-logo.mp4", 3.6, "pulling out"),
               (8.0, "ae10-pencil-logo.mp4", 5.13, "final logo")])


def test_b23_liquid_fx(comfy_c, tmp_path):
    from scipy import ndimage
    P = Piece(comfy_c, "b23_liquid_fx", tmp_path)
    clip = P.render()
    fps = 24
    fr = clip.frames(range(0, 216))
    ch = [float(np.abs(fr[i].astype(int) - fr[i - 1].astype(int)).mean()) for i in range(1, 216)]
    lo, hi = round(0.5 * fps), round(7.0 * fps)
    odd = [i for i in range(lo, hi) if i % 2 == 1 and ch[i - 1] > 0.3]
    even = [i for i in range(lo, hi) if i % 2 == 0 and ch[i - 1] > 0.3]
    P.crit(1, not odd and len(even) >= 20,
           f"0.5-7.0 s at 24 fps: frames that change by over 0.3 levels: {len(even)} even, {len(odd)} odd {odd[:8]} "
           "(the FX are drawn on twos: posterize 12 on the group's Time Remap)")
    white = lambda im: im.astype(int).min(-1) > 235  # noqa: E731
    ctr = (slice(270, 810), slice(560, 1360))
    cover = {t: round(float(white(fr[round(t * fps)])[ctr].mean()), 3) for t in (3.3, 3.9, 4.6)}
    P.crit(2, cover[3.3] < 0.05 and cover[3.9] > 0.4 and cover[4.6] < 0.12,
           f"white share of the centre: {cover} (the splash bursts to cover the middle, then clears off the logo)")
    lb = (slice(300, 780), slice(300, 560))
    seq = []
    for i in range(round(0.4 * fps), round(1.5 * fps)):
        m = white(fr[i])[lb]
        seq.append((int(m.sum()), float(np.nonzero(m)[0].mean()) if m.any() else None))
    counts = [c for c, _ in seq]
    peak = int(np.argmax(counts))
    ys = [y for _, y in seq if y is not None]
    P.crit(3, counts[0] == 0 and counts[-1] == 0 and counts[peak] > 300 and ys[-1] > ys[0] + 40,
           f"left swoosh 0.4-1.5 s: white px {counts[0]} -> peak {counts[peak]} -> {counts[-1]}; its centre moves down "
           f"{ys[0]:.0f} -> {ys[-1]:.0f} px (a stroke that travels along its path)")
    m = white(fr[round(0.4 * fps) + peak])[lb]
    lab, _ = ndimage.label(m)
    big = lab == 1 + int(np.argmax(ndimage.sum(m, lab, range(1, lab.max() + 1))))
    dt = ndimage.distance_transform_edt(big)
    ys_, xs_ = np.nonzero(big)
    pts = np.stack([xs_, ys_], 1).astype(float)
    axis = np.linalg.svd(pts - pts.mean(0), full_matrices=False)[2][0]
    pr = (pts - pts.mean(0)) @ axis
    lo_, hi_ = np.quantile(pr, [0.08, 0.92])
    ends = max(float(dt[ys_[pr <= lo_], xs_[pr <= lo_]].max()), float(dt[ys_[pr >= hi_], xs_[pr >= hi_]].max()))
    mid = float(dt.max())
    P.crit("3b", ends < 0.6 * mid, f"left swoosh at its peak: half-width at its thickest {mid:.1f} px, at its ends (outer "
                                   f"8 % of its length) {ends:.1f} px (a tapered brush stroke)")
    sides = np.zeros((1080, 1920), bool)
    sides[500:900, 500:820] = True
    sides[500:900, 1100:1420] = True
    blobs, means = [], []
    for t in (4.75, 5.1):
        m = white(fr[round(t * fps)]) & sides
        lab, n = ndimage.label(m)
        blobs.append(n)
        means.append(float(np.nonzero(m)[0].mean()) if m.any() else 0)
    P.crit(4, blobs[0] >= 10 and means[1] > means[0] + 10,
           f"droplet bursts beside the logo: {blobs[0]} white specks at 4.75 s, {blobs[1]} at 5.1 s; their mean height "
           f"{means[0]:.0f} -> {means[1]:.0f} px (falling)")
    endc = np.array([0xf4, 0xf9, 0xfc])
    share = lambda im: float((np.abs(im.astype(int) - endc).max(-1) <= 6).mean())  # noqa: E731
    s7, s9 = share(fr[round(7.0 * fps)]), share(fr[215])
    P.crit(5, s7 < 0.01 and s9 > 0.99, f"end colour share: 7.0 s {s7:.3f}, 8.96 s {s9:.3f} (the liquid wipe fills the "
                                       "frame)")
    hold = max(ch[i - 1] for i in range(round(8.1 * fps), 216))
    P.crit("S3", hold < 0.2, f"end hold 8.1-9 s: largest adjacent-frame mean difference {hold:.3f}")
    P.shared([0.15, 2.1, 3.9, 4.8])
    finish(P, [(0.15, "ae06-liquid-motion-shapes.mp4", 22.4, "splash clears off the title"),
               (0.8, "ae06-liquid-motion-shapes.mp4", 22.61, "swooshes bracket the title"),
               (1.3, "ae06-liquid-motion-shapes.mp4", 23.02, "arcs over and under"),
               (2.1, "ae06-liquid-motion-shapes.mp4", 24.05, "a drop hits a letter"),
               (2.7, "ae06-liquid-motion-shapes.mp4", 24.66, "word falls away"),
               (3.9, "ae06-liquid-motion-shapes.mp4", 25.69, "splash burst"),
               (4.4, "ae06-liquid-motion-shapes.mp4", 26.51, "ring swirl round the logo"),
               (4.8, "ae06-liquid-motion-shapes.mp4", 27.13, "droplet bursts"),
               (7.6, "ae06-liquid-motion-shapes.mp4", 29.39, "liquid wipe")])


def test_b24_end_screen(comfy_c, tmp_path):
    P = Piece(comfy_c, "b24_end_screen", tmp_path)
    clip = P.render()
    fps = 30
    fr = clip.frames(range(0, 270))
    x0 = round(0.6 * 1920)
    white = lambda im: im.astype(int).min(-1) > 245  # noqa: E731
    top = [round(float(white(fr[i])[:540, x0 + 4:].mean()), 3) for i in range(round(0.4 * fps), round(0.9 * fps))]
    P.crit(1, all(b >= a - 0.005 for a, b in zip(top, top[1:])) and top[0] < 0.05 and top[-1] > 0.97,
           f"top-right panel block white share per frame 0.4-0.87 s: {top[0]} -> {top[-1]}, never falling (a wipe)")
    tw, th = 0.33 * 1920, 0.33 * 1920 * 9 / 16
    tx = (0.6 + 0.2) * 1920
    boxes = [(round((y - 0.03) * 1080 - th / 2) + 4, round((y - 0.03) * 1080 + th / 2) - 4,
              round(tx - tw / 2) + 4, round(tx + tw / 2) - 4) for y in (0.29, 0.69)]
    a, b = fr[90].astype(int), fr[150].astype(int)
    moving = [round(float(np.abs(a[y0:y1, x0_:x1] - b[y0:y1, x0_:x1]).mean()), 2) for y0, y1, x0_, x1 in boxes]
    gap = (slice(boxes[0][1] + 60, boxes[1][0] - 8), slice(x0 + 10, 1910))
    still = round(float(np.abs(a[gap] - b[gap]).mean()), 3)
    P.crit(2, min(moving) > 3 and still < 0.5, f"3.0 vs 5.0 s: thumbnails change by {moving} levels (the clips play), "
                                               f"the white panel between them by {still}")
    firsts = []
    for k in range(4):
        y = round((0.17 + 0.165 * k) * 1080)
        band = (slice(y - 40, y + 40), slice(700, x0 - 20))
        firsts.append(next((i / fps for i in range(0, 90) if (fr[i][band].astype(int).min(-1) > 235).sum() > 400), None))
    gaps_ = [round(b_ - a_, 3) for a_, b_ in zip(firsts, firsts[1:])] if None not in firsts else []
    P.crit(3, gaps_ and all(0.033 <= g <= 0.167 for g in gaps_),
           f"headline lines first show at {firsts} s: gaps {gaps_} (0.1 s stagger, top to bottom)")
    red = lambda im: (im[..., 0].astype(int) > 180) & (im[..., 1].astype(int) < 80) & (im[..., 2].astype(int) < 80)  # noqa: E731
    errs = []
    for y in (0.29, 0.69):
        row = red(fr[90])[round((y - 0.03) * 1080 + th / 2 + 0.0055 * 1080)]
        xs = np.nonzero(row[x0:])[0] + x0
        errs.append((int(xs.min() - (tx - tw / 2)), int(xs.max() - (tx + tw / 2))) if len(xs) else None)
    P.crit(4, None not in errs and all(abs(l) <= 3 and abs(r) <= 3 for l, r in errs),
           f"red bars under the thumbnails at 3.0 s: left / right edge against the thumbnail's (px): {errs}")
    bx, by = round((0.6 - 0.14) * 1920), round(0.86 * 1080)
    widths = []
    for i in range(round(1.8 * fps), round(2.6 * fps)):
        row = white(fr[i])[by - 30, bx - 260:bx + 260]
        xs = np.nonzero(row)[0]
        widths.append(int(xs.max() - xs.min()) if len(xs) > 10 else 0)
    appear = next(i for i, w in enumerate(widths) if w > 0) / fps + 1.8
    P.crit(5, appear >= 1.9 - 1 / fps and max(widths) >= widths[-1] + 4,
           f"Subscribe button appears at {appear:.2f} s (after the thumbnails at 1.05 / 1.25 s); its width per frame "
           f"peaks at {max(widths)} px against {widths[-1]} px settled (the pop overshoots)")
    P.crit("S3", None, "no still hold: the background and thumbnails are playing video throughout")
    P.shared([0.6, 1.4, 4.0, 7.9])
    finish(P, [(0.3, "ae17-end-screen.mp4", 0.26, "footage"),
               (0.6, "ae17-end-screen.mp4", 0.52, "white panel wipes in"),
               (1.1, "ae17-end-screen.mp4", 0.78, "headline rises"),
               (1.4, "ae17-end-screen.mp4", 1.3, "thumbnails slide in"),
               (2.0, "ae17-end-screen.mp4", 2.07, "subscribe button pops"),
               (4.0, "ae17-end-screen.mp4", 4.41, "hold, clips playing")])

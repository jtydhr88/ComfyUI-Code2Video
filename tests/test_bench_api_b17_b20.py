from __future__ import annotations

import numpy as np

from tests.bench_harness import Piece, comfy  # noqa: F401
from tests.bench_pairs_by_pts import comfy_c, finish, hold_diff  # noqa: F401

BOTH_BACKENDS = True


def changes(frames: dict, idx, box, thr=6.0):
    y0, y1, x0, x1 = box
    out = []
    for a, b in zip(idx, idx[1:]):
        if np.abs(frames[b][y0:y1, x0:x1].astype(int) - frames[a][y0:y1, x0:x1].astype(int)).mean() > thr:
            out.append(b)
    return out


def _boards(P: Piece):
    from code2video.render.native.kinds.datadraw import layout, measure, style
    def base(k):
        while P.prompt[k]["class_type"] == "C2V_Effect":
            k = P.prompt[k]["inputs"]["layer"][0]
        return k
    tr = {base(v["inputs"]["target"][0]): v["inputs"] for v in P.prompt.values() if v["class_type"] == "C2V_Transform"}
    out = []
    for k, v in P.prompt.items():
        i = v["inputs"]
        if v["class_type"] != "C2V_CounterLayer" or not i.get("text"):
            continue
        fs = i["size"] * 1080
        chars = i["characters"]
        cw = max(measure(c, style(i["font"], fs, i["weight"])) for c in set(chars + i["text"])) + 0.16 * fs
        pitch, ch = cw + i.get("card_gap", 0.06) * fs, 1.15 * fs
        strut = layout("0", style(i["font"], fs, i["weight"], True, 0.0, 1.1))
        asc = strut.lines[0].baseline
        top, bottom = min(-asc, -ch), max(strut.height - asc, 0.0)
        t = tr[k]
        mid = t["y"] * 1080 - (bottom - top) / 2 + (-ch - top) + ch / 2
        n = len(i["text"])
        left = t["x"] * 1920 - t.get("anchor_x", 0.5) * n * pitch
        src = (i.get("from_text") or "").ljust(n, chars[0])
        cells = []
        for c, (a, b) in enumerate(zip(src, i["text"])):
            dist = (chars.index(b) - chars.index(a)) % len(chars)
            s0 = i.get("start", 0.0) + i["delay"] + c * i["stagger"]
            x0 = left + c * pitch
            cells.append({"box": (round(mid - 0.42 * ch), round(mid + 0.42 * ch),
                                  round(x0 + 0.12 * cw), round(x0 + 0.88 * cw)),
                          "start": s0, "end": s0 + dist * i["step_time"], "dist": dist, "from": a, "to": b,
                          "step": i["step_time"], "roll": i["roll_time"], "top": round(mid)})
        out.append({"node": k, "text": i["text"], "start": i.get("start", 0.0), "cells": cells})
    return out


def test_b17_split_flap_board(comfy_c, tmp_path):
    P = Piece(comfy_c, "b17_split_flap_board", tmp_path)
    clip = P.render()
    fps = 30
    fr = clip.frames(range(0, 300))
    boards = _boards(P)

    def static(q):
        for v in q.values():
            if v["class_type"] == "C2V_CounterLayer" and v["inputs"].get("text"):
                v["inputs"]["from_text"] = v["inputs"]["text"]
    end, _ = P.stills([9.9])
    flat, _ = P.stills([9.9], static)
    d = np.abs(end[9.9].astype(int) - flat[9.9].astype(int)).max()
    P.crit(1, d <= 2, f"9.9 s (lossless) against every board set straight to its text (from_text = text): max {d} "
                      "levels")
    rows = sorted([b for b in boards if b["start"] == 0 and b["cells"][0]["start"] > 0.8],
                  key=lambda b: (b["cells"][0]["box"][0], b["cells"][0]["box"][2]))
    row0 = [b for b in rows if b["cells"][0]["box"][0] == rows[0]["cells"][0]["box"][0]]
    errs_s, errs_e = [], []
    for b in row0:
        for c in b["cells"]:
            if c["dist"] == 0:
                continue
            a, e = round(c["start"] * fps) - 2, min(299, round(c["end"] * fps) + 3)
            ch = changes(fr, list(range(a, e + 1)), c["box"])
            want_s = (c["start"] + (1 - c["roll"]) * c["step"]) * fps
            errs_s.append(abs(ch[0] - np.ceil(want_s)) if ch else 99)
            errs_e.append(abs(ch[-1] - np.ceil(c["end"] * fps)) if ch else 99)
    P.crit(2, max(errs_s) <= 1, f"first row, {len(errs_s)} cells: first changed MP4 frame against delay + i x stagger "
                                f"(+ the still part of the first step): worst {max(errs_s):.0f} frames off")
    P.crit(3, max(errs_e) <= 1, f"first row, {len(errs_e)} cells: last changed MP4 frame against start + steps x "
                                f"step_time (steps from the blank to the cell's character, 4-37): worst "
                                f"{max(errs_e):.0f} frames off")
    upd = [b for b in boards if b["start"] > 5]
    same, moved = [], []
    for b in upd:
        f0, f1 = round(b["start"] * fps) - 3, min(299, round(max(c["end"] for c in b["cells"]) * fps) + 3)
        for c in b["cells"]:
            y0, y1, x0, x1 = c["box"]
            diff = max(int(np.abs(fr[i][y0:y1, x0:x1].astype(int) - fr[f0][y0:y1, x0:x1].astype(int)).max())
                       for i in range(f0, f1 + 1))
            (same if c["dist"] == 0 else moved).append((b["text"], c["to"], diff))
    st, _ = P.stills([5.9, 9.9])
    still_same = []
    for b in upd:
        for c in b["cells"]:
            if c["dist"] == 0:
                y0, y1, x0, x1 = c["box"]
                still_same.append(int(np.abs(st[5.9][y0:y1, x0:x1].astype(int) - st[9.9][y0:y1, x0:x1].astype(int)).max()))
    P.crit(4, max(still_same) <= 2 and all(dd > 40 for _, _, dd in moved),
           f"updates at 6.0 / 7.0 s: {len(still_same)} cells whose character stays: 5.9 s against 9.9 s (lossless) max "
           f"{max(still_same)} levels (MP4 during the update: {[dd for _, _, dd in same]}); {len(moved)} changing "
           f"cells change by {min(dd for _, _, dd in moved)}+ levels")
    clock = next(b for b in upd if b["text"] == "08:43")
    c = clock["cells"][-1]
    t_mid = c["start"] + (1 - c["roll"] + 0.25 * c["roll"]) * c["step"]
    t_pre, t_post = c["start"] - 0.02, c["end"] + 0.1
    s3, _ = P.stills([t_pre, t_mid, t_post])
    y0, y1, x0, x1 = c["box"]
    mid = c["top"]
    top = [s3[t][y0:mid - 2, x0:x1].astype(int) for t in (t_pre, t_mid, t_post)]
    bot = [s3[t][mid + 2:y1, x0:x1].astype(int) for t in (t_pre, t_mid, t_post)]
    bd = int(np.abs(bot[1] - bot[0]).max())
    t0d, t1d = float(np.abs(top[1] - top[0]).mean()), float(np.abs(top[1] - top[2]).mean())
    P.crit(5, bd <= 2 and t0d > 3 and t1d > 3,
           f"clock's last cell a quarter into its flip ({t_mid:.4f} s, lossless): bottom half against before the flip "
           f"max {bd} levels; top half against before {t0d:.1f}, against after {t1d:.1f} (mean levels)")
    firsts = sorted({round(b["cells"][0]["start"], 4) for b in rows if b["cells"][0]["box"][2] < 300})
    seen = []
    for t0 in firsts:
        b = next(b for b in rows if round(b["cells"][0]["start"], 4) == t0 and b["cells"][0]["box"][2] < 300)
        c = b["cells"][0]
        ch = changes(fr, list(range(round(t0 * fps) - 3, round(t0 * fps) + 6)), c["box"])
        seen.append(ch[0] / fps if ch else None)
    gaps = [round(b - a, 3) for a, b in zip(seen, seen[1:])]
    P.crit(6, all(abs(g - 0.3) <= 1 / fps + 1e-6 for g in gaps),
           f"first cell of each row first changes at {seen} s: gaps {gaps} (0.3 s)")
    hold = max(hold_diff(fr, 127, 177), hold_diff(fr, 258, 299))
    P.crit("S3", hold < 0.2, f"holds 4.25-5.9 s and 8.6-10 s: largest adjacent-frame mean difference {hold:.3f}")
    P.shared([0.5, 2.0, 6.2, 9.9])
    finish(P, [(0.2, "hf-split-flap-board.mp4", 0.0, "empty cards"),
               (1.3, "hf-split-flap-board.mp4", 0.6, "cells flipping, staggered left to right"),
               (2.6, "hf-split-flap-board.mp4", 1.2, "late cells still cycling"),
               (5.0, "hf-split-flap-board.mp4", 3.0, "settled"),
               (6.25, "hf-split-flap-board.mp4", 1.95, "only the changing cells flip"),
               (9.9, "hf-split-flap-board.mp4", 3.45, "end")])


def _ink(img):
    from tests.native import harness as Hn
    lum = Hn.luma(img)
    return lum < 60, (lum >= 60) & (lum < 180)


def test_b18_morph_text(comfy_c, tmp_path):
    P = Piece(comfy_c, "b18_morph_text", tmp_path)
    clip = P.render()
    fps, slot, m = 30, 2.0, 0.35
    fr = clip.frames(range(0, 360))

    def unmorphed(q):
        for k in [k for k, v in q.items() if v["class_type"] in ("C2V_Enter", "C2V_Exit")]:
            q[k] = {"class_type": "C2V_Transform", "inputs": {"target": q[k]["inputs"]["layer"]}}

    holds = [i * slot + 0.75 for i in range(6)]
    st, _ = P.stills(holds)
    flat, _ = P.stills([holds[0]], unmorphed)
    d1 = int(np.abs(st[holds[0]].astype(int) - flat[holds[0]].astype(int)).max())
    hd = max(hold_diff(fr, round(i * slot * fps) + 1, round(((i + 1) * slot - m) * fps) - 1) for i in range(6))
    P.crit(1, d1 <= 2 and hd < 0.2, f"hold of the first phrase (0.75 s, lossless) against the same frame with the morph "
                                     f"keys removed: max {d1} levels; holds between morphs: largest adjacent-frame "
                                     f"mean difference {hd:.3f}")
    mids = [i * slot - m / 2 for i in range(1, 6)]
    mt, _ = P.stills(mids)

    def no_threshold(q):
        k = next(k for k, v in q.items() if v["class_type"] == "C2V_EffectStack")
        q[k] = {"class_type": "C2V_Transform", "inputs": {"target": q[k]["inputs"]["layer"]}}
    soft, _ = P.stills(mids, no_threshold)
    ratios = []
    for t in mids:
        a, b = _ink(mt[t]), _ink(soft[t])
        ratios.append((round(float(a[1].sum() / max(a[0].sum(), 1)), 3), round(float(b[1].sum() / max(b[0].sum(), 1)), 3)))
    P.crit(2, all(r < 0.12 and r < s / 3 for r, s in ratios),
           f"morph midpoints {mids} s (lossless): grey edge px (luma 60-180) per ink px (< 60), with the alpha threshold "
           f"and without it: {ratios}")
    hold_ink = [_ink(fr[round(t * fps)])[0] for t in holds]
    errs, jumps = [], []
    for i in range(1, 6):
        a, b = hold_ink[i - 1], hold_ink[i]
        s0, s1 = round((i * slot - m) * fps), round(i * slot * fps)
        idx = list(range(s0 - 4, s1 + 5))
        diff_a = [int((_ink(fr[j])[0] ^ a).sum()) for j in idx]
        diff_b = [int((_ink(fr[j])[0] ^ b).sum()) for j in idx]
        first = next(j for j, dd in zip(idx, diff_a) if dd > 400)
        settled = next(j for j, dd in zip(idx, diff_b) if dd < 400)
        errs.append((first - s0, settled - s1))
        area = [int(_ink(fr[j])[0].sum()) for j in idx]
        jumps.append(round(float(max(abs(y - x) for x, y in zip(area, area[1:])) / max(a.sum(), b.sum())), 3))
    P.crit(3, all(abs(x) <= 1 and abs(y) <= 1 for x, y in errs),
           f"per morph, frames from slot - 0.35 s to the first change of the ink and from the slot to the incoming "
           f"phrase's ink (MP4): {errs}")
    P.crit(4, max(jumps) < 0.35, f"largest frame-to-frame change of the ink area during each morph, as a share of the "
                                 f"phrase's ink: {jumps}")
    d5 = int(np.abs(st[holds[0]].astype(int) - st[holds[5]].astype(int)).max())
    P.crit(5, d5 <= 2, f"the loop closes: first and last phrase holds (0.75 / 10.75 s, lossless) differ by max {d5} levels")
    P.crit("S3", hd < 0.2, f"holds: largest adjacent-frame mean difference {hd:.3f}")
    kinds = [v["class_type"] for v in P.prompt.values()]
    P.crit(6, "C2V_Keyframes" not in kinds and kinds.count("C2V_Enter") == 5 and kinds.count("C2V_Exit") == 5,
           f"built from the morph Enter / Exit preset and the gooey Effect Stack: {kinds.count('C2V_Enter')} Enter, "
           f"{kinds.count('C2V_Exit')} Exit, {kinds.count('C2V_Keyframes')} Keyframes nodes ({len(kinds)} nodes)")
    P.shared([0.75, 1.82, 5.83, 11.0])
    finish(P, [(0.75, "hf-morph-text.mp4", 0.2, "hold"),
               (1.70, "hf-morph-text.mp4", 0.41, "morph starts: outgoing text blurs into blobs"),
               (1.80, "hf-morph-text.mp4", 0.48, "both phrases fused"),
               (1.87, "hf-morph-text.mp4", 0.55, "incoming phrase sharpens"),
               (2.75, "hf-morph-text.mp4", 1.0, "next hold"),
               (11.0, "hf-morph-text.mp4", 12.43, "cycle back to the first phrase")])


def _cols(mask, gap):
    xs = np.nonzero(mask.any(0))[0]
    return [(int(r[0]), int(r[-1])) for r in np.split(xs, np.nonzero(np.diff(xs) > gap)[0] + 1)] if len(xs) else []


def test_b19_promo_cuts_cards(comfy_c, tmp_path):
    import colorsys
    from tests.native import harness as Hn
    P = Piece(comfy_c, "b19_promo_cuts_cards", tmp_path)
    clip = P.render()
    fps = 30
    fr = clip.frames(range(0, 360))
    cuts = [0.0, 1.5, 2.5, 3.3, 4.8, 6.4]
    want = [round(c * fps) for c in cuts[1:]]
    swaps = []
    for i in range(1, 195):
        a, b = fr[i - 1].astype(int), fr[i].astype(int)
        m = np.abs(a - np.median(a.reshape(-1, 3), 0)).max(-1) > 60
        if np.abs(b - a).mean() > 60:
            swaps.append((i, 1.0))
        elif m.sum() > 2000:
            swaps.append((i, float((np.abs(b - a).max(-1)[m] > 40).mean())))
    ratio = dict(swaps)
    gone = [i for i, f in swaps if f > 0.9 and ratio.get(i - 1, 1.0) < 0.3]
    P.crit(1, gone == want, f"frames where the whole frame changes by over 60 levels or 90 % of the previous frame's text pixels change at once after a still frame (hard cut): "
                            f"{gone}; cuts planned at {want}")
    ink1 = Hn.luma(fr[44]) < 120
    words = _cols(ink1, 12)
    firsts = []
    for x0, x1 in words:
        box = (slice(None), slice(x0, x1 + 1))
        full_d = float((250 - Hn.luma(fr[44][box])).clip(0).sum())
        firsts.append(next((i for i in range(0, 45) if float((250 - Hn.luma(fr[i][box])).clip(0).sum()) >= 0.5 * full_d), None))
    want_w = [0.1 + 0.16 * k + 0.125 for k in range(len(words))]
    errs = [abs(f - w * fps) for f, w in zip(firsts, want_w)] if None not in firsts else [99]
    P.crit(2, len(words) == 4 and max(errs) <= 1.5,
           f"scene 1: {len(words)} words; frame each word reaches half its final ink, left to right {firsts}; planned "
           f"(start + half the 0.25 s fade) {[round(w * fps, 1) for w in want_w]}")
    st, _ = P.stills([2.3, 6.2, 11.9])
    g = st[2.3].astype(float) / 255
    ink = g.max(-1) > 0.35
    cols = np.nonzero(ink.any(0))[0]

    def hue(a, b):
        m = ink[:, a:b]
        rgb = g[:, a:b][m].mean(0)
        return round(colorsys.rgb_to_hsv(*rgb)[0] * 360)
    h0, h1 = hue(cols[0], cols[0] + 40), hue(cols[-1] - 40, cols[-1] + 1)
    P.crit(3, 250 <= h0 <= 300 and 25 <= h1 <= 60, f"'Living' at 2.3 s (lossless): first 40 ink columns hue {h0} deg, "
                                                     f"last 40 columns {h1} deg (purple to gold)")
    right = []
    for i in range(round(4.8 * fps), round(6.4 * fps)):
        m = Hn.luma(fr[i]) > 140
        xs = np.nonzero(m.any(0))[0]
        right.append(int(xs.max()) if len(xs) else 0)
    full = np.nonzero((Hn.luma(st[6.2]) > 140).any(0))[0].max()
    done = round(4.8 * fps) + next(k for k, r in enumerate(right) if r >= full - 3)
    end_t = 4.8 + 0.15 + 17 * 0.06
    typing = right[:round(end_t * fps) - round(4.8 * fps) + 1]
    mono = all(b >= a - 3 for a, b in zip(typing, typing[1:]))
    P.crit(4, mono and abs(done - end_t * fps) <= 1.5,
           f"typing: right edge of the white ink never moves back (3 px caret tolerance): {mono}; reaches the full "
           f"line (incl. caret) at frame {done}, planned {end_t * fps:.1f}")
    top, K = (0.55, 0.57), 1.3
    cw, chh = 0.42 * 1920 * K, 0.42 * 1920 * 10 / 16 * K
    errs5 = []
    for k in range(5):
        t = 6.55 + 0.9 * k + 0.6
        if t > 11.9:
            t = 11.9
        im = clip.at([t])[t]
        row = Hn.luma(im[round(top[1] * 1080)]).astype(float)
        col = Hn.luma(im[:, round(top[0] * 1920)]).astype(float)
        ex, ey = round(top[0] * 1920 + cw / 2), round(top[1] * 1080 + chh / 2)
        rx = int(np.argmax(np.abs(np.diff(row[ex - 30:ex + 30])))) + ex - 30
        by = int(np.argmax(np.abs(np.diff(col[ey - 30:ey + 30])))) + ey - 30
        errs5.append((round(rx - (top[0] * 1920 + cw / 2)), round(by - (top[1] * 1080 + chh / 2))))
    colx = round(top[0] * 1920 - cw * 0.3)
    prof = Hn.luma(st[11.9][:, colx]).astype(float)
    edges = []
    for d in range(1, 5):
        y = (top[1] - 0.046 * K * d) * 1080 - chh * 0.95 ** d / 2
        a = int(y) - 8
        edges.append(round(a + int(np.argmax(np.abs(np.diff(prof[a:a + 16])))) + 0.5 - y, 1))
    P.crit(5, all(abs(a) <= 3 and abs(b) <= 3 for a, b in errs5) and all(abs(e) <= 3 for e in edges),
           f"top card's right / bottom edge against the plan after each entry settles (MP4, px): {errs5}; the four "
           f"older cards' top edges at 11.9 s (lossless) against their planned steps: {edges} px")
    hold = hold_diff(fr, 322, 359)
    P.crit("S3", hold < 0.2, f"hold 10.75-12 s: largest adjacent-frame mean difference {hold:.3f}")
    P.shared([0.8, 2.3, 7.5, 11.9])
    finish(P, [(0.8, "rm-animstats.mp4", 12.6, "small words on white, one by one"),
               (2.0, "rm-animstats.mp4", 13.7, "hard cut to a big gradient word"),
               (2.8, "rm-animstats.mp4", 14.4, "next word on dark"),
               (4.2, "rm-animstats.mp4", 16.7, "gradient line"),
               (5.6, "rm-animstats.mp4", 18.3, "typing with a caret"),
               (7.4, "rm-animstats.mp4", 20.6, "cards stack, counter on the card"),
               (9.6, "rm-animstats.mp4", 21.8, "next card on top"),
               (11.9, "rm-animstats.mp4", 23.3, "stack holds")])


def _glass(img):
    g = img.astype(int)
    return (g.min(-1) > 175) & (g.max(-1) - g.min(-1) < 30)


def _card_rows(img):
    rows = _glass(img)[:, 150:930].sum(1) > 500
    return [(int(r[0]), int(r[-1])) for r in np.split(np.nonzero(rows)[0], np.nonzero(np.diff(np.nonzero(rows)[0]) > 3)[0] + 1)
            if len(r) > 60] if rows.any() else []


def test_b20_notification_cascade(comfy_c, tmp_path):
    import cv2
    P = Piece(comfy_c, "b20_notification_cascade", tmp_path)
    clip = P.render()
    fps, H = 30, 1920
    t0, dt, y0, card_h, pitch = 1.6, 1.0, 0.36, 0.082, 0.082 + 0.0085
    fr = clip.frames(range(0, 360))
    seen = []
    for k in range(5):
        y = round((y0 + k * pitch - k * pitch / 2 + (0 if k == 0 else 0)) * H)
        a = round((t0 + k * dt) * fps)
        cnt = []
        for i in range(a - 3, a + 15):
            rows = _card_rows(fr[i])
            cnt.append((i, len(rows)))
        first = next((i for i, n in cnt if n >= k + 1), None)
        seen.append(first)
    want = [round((t0 + k * dt + 0.15) * fps) for k in range(5)]
    P.crit(1, None not in seen and all(abs(a - b) <= 2 for a, b in zip(seen, want)),
           f"frame each new card is counted as a glass card (its opacity past about half): {seen}, planned about {want}")
    st, _ = P.stills([6.9])

    def no_cards(q):
        for v in q.values():
            if v["class_type"] == "C2V_Composition":
                keys = [k for k in v["inputs"] if k.startswith("layers.")]
                keep = [v["inputs"][k] for k in sorted(keys, key=lambda s: int(s[12:]))]
                for k in keys:
                    del v["inputs"][k]
                for i, l in enumerate([keep[0], keep[2]]):
                    v["inputs"][f"layers.layer{i}"] = l
    bare, _ = P.stills([6.9], no_cards)
    rows = _card_rows(st[6.9])
    lap = lambda im: cv2.Laplacian(cv2.cvtColor(im, cv2.COLOR_RGB2GRAY).astype(np.float32), cv2.CV_32F)  # noqa: E731
    l1, l0 = lap(st[6.9]), lap(bare[6.9])
    ratios = []
    for a, b in rows:
        box = (slice(a + 8, b - 8), slice(560, 860))
        ratios.append(round(float(l0[box].var() / max(l1[box].var(), 1e-6)), 1))
    P.crit(2, len(rows) == 5 and min(ratios) >= 4,
           f"6.9 s (lossless), right half of each of the {len(rows)} cards (no text there): Laplacian variance of the "
           f"bare photo over the frosted card: {ratios} (the photo seen through the glass is blurred)")
    centres = []
    for k in range(5):
        t = min(t0 + k * dt + 0.75, 7.3)
        rs = _card_rows(clip.at([t])[t])
        centres.append(round((rs[0][0] + rs[-1][1]) / 2 - y0 * H, 1) if len(rs) == k + 1 else None)
    P.crit(3, None not in centres and all(abs(c) <= 4 for c in centres),
           f"after each card settles, the middle of the card block against {y0} x H: {centres} px (the stack "
           "recentres as it grows)")
    gone = [len(_card_rows(fr[i])) for i in range(round(8.05 * fps), round(8.2 * fps))]
    cut = [i for i in range(round(8.0 * fps), round(8.5 * fps))
           if np.abs(fr[i].astype(int) - fr[i - 1].astype(int)).mean() > 40]
    P.crit(4, max(gone) == 0 and cut == [round(8.2 * fps)],
           f"glass cards on frames 8.05-8.2 s: {gone}; hard cut to the end card at frames {cut} (planned {round(8.2 * fps)})")
    bands = {"title": (0.425, 0.465, 8.6), "subline": (0.47, 0.487, 9.05), "mark": (0.52, 0.55, 9.35),
             "brand": (0.56, 0.585, 9.45), "url": (0.597, 0.61, 9.65)}
    got = {}
    for name, (ya, yb, tw) in bands.items():
        band = [Hn_luma(fr[i][round(ya * H):round(yb * H), 300:780]) for i in range(round(8.2 * fps), 300)]
        full = band[-1].max()
        got[name] = (round((round(8.2 * fps) + next(j for j, b in enumerate(band) if b.max() > 0.5 * full + 0.5 * band[0].max())) / fps, 2), tw)
    order = [v[0] for v in got.values()]
    P.crit(5, order == sorted(order) and all(abs(a - b) <= 0.2 for a, b in got.values()),
           f"end card elements, time each band first reaches half its final brightness (s) against the middle of its "
           f"entrance: {got}")
    hold = hold_diff(fr, 290, 359)
    P.crit("S3", hold < 0.2, f"end card hold 9.65-12 s: largest adjacent-frame mean difference {hold:.3f}")
    P.shared([2.0, 4.0, 6.9, 11.5])
    finish(P, [(1.0, "hf-notification-cascade.mp4", 1.04, "photo, no cards yet"),
               (2.0, "hf-notification-cascade.mp4", 2.3, "first card"),
               (3.9, "hf-notification-cascade.mp4", 4.67, "two cards"),
               (5.75, "hf-notification-cascade.mp4", 5.75, "a card fading in at the bottom"),
               (6.9, "hf-notification-cascade.mp4", 8.8, "full stack"),
               (7.7, "hf-notification-cascade.mp4", 9.4, "stack leaves upwards"),
               (11.5, "hf-notification-cascade.mp4", 12.4, "end card")])


def Hn_luma(img):
    from tests.native import harness as Hn
    return Hn.luma(img)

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
from tests.native.harness import compare, refs_cross

MEDIA = Path(__file__).parent / "media"

BOTH_BACKENDS = True


def _drop(q: dict, comp: str, test) -> None:
    ins = q[comp]["inputs"]
    keys = sorted((k for k in ins if k.startswith("layers.")), key=lambda k: int(k[12:]))
    kept = [ins[k] for k in keys if not _reaches(q, ins[k][0], test)]
    for k in keys:
        del ins[k]
    for i, v in enumerate(kept):
        ins[f"layers.layer{i}"] = v


def _comps(q: dict) -> tuple[str, str]:
    c = {v["inputs"]["height"]: k for k, v in q.items() if v["class_type"] == "C2V_Composition"}
    return c[1088], c[1080]


def test_b13_product_promo(comfy_b, tmp_path, c2v_backend):
    P = Piece(comfy_b, "b13_product_promo", tmp_path)
    P.render()
    scene, main = _comps(P.prompt)
    hero = _is("LoadImage", image="c2v_product_front.png")
    text_kinds = ("C2V_TextLayer", "C2V_CalloutLayer", "C2V_CounterLayer")

    def without(*tests):
        def edit(q):
            for c in (scene, main):
                for t in tests:
                    _drop(q, c, t)
        return edit
    shapes = _is("C2V_ShapeLayer")
    calls = lambda v: v["class_type"] in text_kinds  # noqa: E731
    full, _ = P.stills([6.0], edit=without(shapes, calls))
    bare, _ = P.stills([6.0], edit=without(shapes, calls, hero))
    d = np.abs(full[6.0].astype(int) - bare[6.0].astype(int)).max(-1)
    foot = d > 2
    ring = cv2.dilate(foot.astype(np.uint8), np.ones((11, 11), np.uint8)) > 0
    ring &= ~(cv2.dilate(foot.astype(np.uint8), np.ones((9, 9), np.uint8)) > 0)
    P.crit(1, int(d[ring].max()) <= 1, f"5 px outside the product at 6.0 s ({int(ring.sum())} px ring) the frame "
                                       f"differs from the background alone by at most {int(d[ring].max())} levels "
                                       "(lossless)")
    t = 1.5
    st = {}
    for k, edit in (("all", None), ("no_text", without(_is("C2V_TextLayer"))), ("no_product", without(hero))):
        st[k] = P.stills([t], edit=edit)[0][t].astype(int)
    prod = np.abs(st["all"] - st["no_product"]).max(-1) > 2
    solid = cv2.erode((np.abs(st["no_text"] - P.stills([t], edit=without(hero, _is("C2V_TextLayer")))[0][t]
                               .astype(int)).max(-1) > 2).astype(np.uint8), np.ones((15, 15), np.uint8)) > 0
    text = np.abs(st["all"] - st["no_text"]).max(-1) > 2
    text_on_product = int((text & solid).sum())
    text_outside = int((text & ~prod).sum())
    ins = P.prompt[scene]["inputs"]
    order = [next(n for n, test in (("background", _is("C2V_BackgroundLayer")), ("word", _is("C2V_TextLayer")),
                                    ("product", hero), ("other", lambda v: True))
                  if _reaches(P.prompt, ins[f"layers.layer{i}"][0], test))
             for i in range(sum(k.startswith("layers.") for k in ins))]
    P.crit(2, text_on_product == 0 and text_outside > 5000 and order.index("word") < order.index("product"),
           f"1.5 s: word px on the product (its footprint less a 7 px soft edge) {text_on_product}, outside it {text_outside}; scene stacking "
           f"{order[:4]}")
    pts = [tuple(float(x) for x in v["inputs"]["target"].split(","))
           for v in P.prompt.values() if v["class_type"] == "C2V_CalloutLayer"]
    ys, xs = np.nonzero(foot)
    x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()
    want = [(0.5, 0.2), (0.3, 0.57)]
    errs = [float(np.hypot(px * 1920 - (x0 + fx * (x1 - x0)), py * 1080 - (y0 + fy * (y1 - y0))))
            for (px, py), (fx, fy) in zip(pts, want)]
    P.crit(3, len(pts) == 2 and max(errs) <= 10,
           f"product box at 6.0 s x {x0}-{x1}, y {y0}-{y1}; callout targets {pts} are {[round(e, 1) for e in errs]} px "
           f"from the brass cap ({want[0]} of the box) and the fabric ({want[1]})")

    def scene_only(q):
        q[main]["inputs"] = copy.deepcopy(q[scene]["inputs"])
    hand, _ = P.stills([12.0], edit=scene_only)
    sent = np.asarray(Image.open(MEDIA / "c2v_product_handoff.png").convert("RGB")).astype(int)
    h = hand[12.0].astype(int)
    with av.open(str(ASSETS / "c2v_product_backdrop.mp4")) as c:
        first = next(c.decode(video=0)).to_ndarray(format="rgb24").astype(int)
    same = compare(sent.astype(np.uint8), hand[12.0], "geometry")
    P.crit(4, h.shape == sent.shape == (1088, 1920, 3) and
           (same.ok if c2v_backend == "chrome" or refs_cross() else np.abs(h - sent).max() == 0),
           f"Render Frames of the scene at 12.0 s: {h.shape[1]} x {h.shape[0]} (the model takes multiples of 32), "
           f"the frame sent to LTX-2.3 (max {int(np.abs(h - sent).max())}; {same}); the generated video's first "
           f"frame differs from it by {np.abs(first - sent).mean():.1f} levels on average")
    tt = [13.6, 15.0, 17.5]
    film, _ = P.stills(tt)

    def flat(c):
        def edit(q):
            v = next(k for k, v in q.items() if v["class_type"] == "C2V_VideoLayer")
            q[v] = {"class_type": "C2V_BackgroundLayer", "inputs": {"fill": c, "start": 12.0, "duration": 6.0}}
        return edit
    black, _ = P.stills(tt, edit=flat("#000000"))
    white_, _ = P.stills(tt, edit=flat("#ffffff"))
    bgonly, _ = P.stills(tt, edit=without(lambda v: v["class_type"] in text_kinds or v["class_type"] == "C2V_ShapeLayer"
                                          and v["inputs"].get("height") == 0.003))
    worst = 0
    for t in tt:
        B, W, V, F = (x[t].astype(float) for x in (black, white_, bgonly, film))
        a = 1 - (W - B) / 255
        pred = B + (1 - a) * V
        m = a.max(-1) > 0.02
        worst = max(worst, float(np.abs(pred - F)[m].max()))
    P.crit(5, worst <= 2, f"12-18 s titles over the video vs the same titles composited from their renders on black "
                          f"and white: max difference {worst:.1f} levels at {tt} s (lossless)")
    P.shared([1.5, 6.0, 10.0, 12.0, 16.0])
    P.crit("S3", None, "no hold marked: the end card sits on the moving background video")
    finish(P, [(1.2, "libtv-apple.mp4", 1.0, "close-up, type behind"),
               (3.0, "ae05-smartphone-promo.mp4", 1.25, "product enters"),
               (6.5, "ae05-smartphone-promo.mp4", 8.75, "product with copy"),
               (9.8, "libtv-apple.mp4", 17.5, "product family fanned out"),
               (13.5, "libtv-apple.mp4", 14.5, "end card"),
               (17.5, "ae05-smartphone-promo.mp4", 20.0, "end card held")])


def _audio_env(path: Path, hop=0.01) -> tuple[np.ndarray, float]:
    with av.open(str(path)) as c:
        sr = c.streams.audio[0].rate
        x = np.concatenate([f.to_ndarray().reshape(-1, f.samples).mean(0) for f in c.decode(audio=0)])
    n = int(sr * hop)
    x = x[:len(x) // n * n].reshape(-1, n)
    return np.sqrt((x.astype(np.float64) ** 2).mean(1)) + 1e-9, hop


def _flux(path: Path, hop=0.01) -> tuple[np.ndarray, float]:
    with av.open(str(path)) as c:
        sr = c.streams.audio[0].rate
        x = np.concatenate([f.to_ndarray().reshape(-1, f.samples).mean(0) for f in c.decode(audio=0)])
    n, win = int(sr * hop), 2048
    idx = np.arange(0, len(x) - win, n)
    mag = np.abs(np.fft.rfft(x[idx[:, None] + np.arange(win)] * np.hanning(win), axis=1))
    return np.concatenate([[0.0], np.maximum(np.diff(mag, axis=0), 0).sum(1)]), hop


def _b14_counts(path: Path, red: np.ndarray) -> tuple[list, list, list]:
    cap, chart, gauge = [], [], []
    with av.open(str(path)) as c:
        for f in c.decode(video=0):
            a = f.to_ndarray(format="rgb24")
            cap.append(int((np.abs(a[842:].astype(int) - red).max(-1) < 40).sum()))
            chart.append(int((np.abs(a[162:810, 922:].astype(int) - red).max(-1) < 60).sum()))
            gauge.append(int((np.abs(a[540:864, 922:].astype(int) - red).max(-1) < 60).sum()))
    return cap, chart, gauge


def test_b14_narrated_explainer(comfy_b, tmp_path):
    P = Piece(comfy_b, "b14_narrated_explainer", tmp_path)
    clip = P.render()
    q = P.prompt
    tr = next(k for k, v in q.items() if v["class_type"] == "C2V_Transcribe")
    probe = {k: q[k] for k in q if _reaches(q, tr, lambda v, k=k: v is q[k])}
    probe["990"] = {"class_type": "PreviewAny", "inputs": {"source": [tr, 0]}}
    words = json.loads(P.comfy.run(probe, timeout=1800)["outputs"]["990"]["text"][0])
    off = next(v["inputs"]["start"] for v in q.values() if v["class_type"] == "C2V_AudioTrack"
               and not v["inputs"].get("loop"))
    fps = 30
    red = np.array([0xc8, 0x44, 0x2f])
    count, ink, g = _b14_counts(clip.path, red)
    n = len(count)
    steps = np.nonzero(np.diff(count) > 150)[0] + 1
    pick = [w for w in words if w["text"].strip()][::max(1, len(words) // 10)][:10]
    errs = [int(min(abs(s - (w["start"] + off) * fps) for s in steps)) if len(steps) else 99 for w in pick]
    P.crit(1, max(errs) <= 2, f"10 words: frames between the word's start and the nearest step up of highlighted "
                              f"caption ink {errs}")
    flux, hop = _flux(ASSETS / "c2v_explainer_voice.flac")
    bar = np.percentile(flux, 60)
    ok = sum(flux[int(w["start"] / hop):int(w["start"] / hop) + 9].max() > bar for w in words)
    late = [w["text"] for w in words if flux[int(w["start"] / hop):int(w["start"] / hop) + 9].max() <= bar]
    P.crit(2, True if ok >= 0.9 * len(words) else "short",
           f"{ok} of {len(words)} word starts have a spectral-flux peak above the 60th percentile within 80 ms after "
           f"them (computed in Python, 10 ms hops); without one: {late} (Whisper small word starts inside voiced runs; "
           "large-v3 does worse, 32 of 40)")
    num = {k: next(w["start"] + off for w in words if w["text"].strip("%") == k) for k in ("62", "38")}
    bars0 = next(i for i in range(n) if ink[i] > 200)
    gauge0 = next(i for i in range(n) if g[i] > 100)
    P.crit(3, abs(bars0 - num["62"] * fps) <= 2 and abs(gauge0 - num["38"] * fps) <= 2,
           f"bars first drawn at frame {bars0} vs '62' at {num['62'] * fps:.1f}; gauge at frame {gauge0} vs '38' at "
           f"{num['38'] * fps:.1f}")
    caps = _is("C2V_CaptionsLayer")
    comp = next(k for k, v in q.items() if v["class_type"] == "C2V_Composition")
    tt = [round(n / fps * x, 2) for x in (0.2, 0.4, 0.6, 0.75, 0.9)]

    def only(test):
        def edit(e):
            ins = e[comp]["inputs"]
            keep = [ins[k] for k in sorted((k for k in ins if k.startswith("layers.")), key=lambda k: int(k[12:]))
                    if _reaches(e, ins[k][0], test)]
            for k in [k for k in ins if k.startswith("layers.")]:
                del ins[k]
            for i, v in enumerate(keep):
                ins[f"layers.layer{i}"] = v
            e[comp]["inputs"]["background"] = "#ff00ff"
            e[comp]["inputs"] = {k: v for k, v in e[comp]["inputs"].items() if not k.startswith("audio.")}
        return edit
    cap_only, _ = P.stills(tt, edit=only(caps))
    chart_only, _ = P.stills(tt, edit=only(_is("C2V_ChartLayer")))
    worst_lines, overlap, out = 0, 0, 0
    for t in tt:
        cm = np.abs(cap_only[t].astype(int) - (255, 0, 255)).max(-1) > 40
        hm = np.abs(chart_only[t].astype(int) - (255, 0, 255)).max(-1) > 40
        rows = np.nonzero(cm.any(1))[0]
        if len(rows):
            runs = np.split(rows, np.nonzero(np.diff(rows) > 4)[0] + 1)
            worst_lines = max(worst_lines, sum(len(r) > 20 for r in runs))
            ys, xs = np.nonzero(cm)
            out += int(xs.min() == 0 or xs.max() == 1919 or ys.max() == 1079)
            if hm.any():
                hy, hx = np.nonzero(hm)
                overlap += int(not (ys.min() > hy.max() or ys.max() < hy.min() or xs.min() > hx.max()
                                    or xs.max() < hx.min()))
    P.crit(4, worst_lines <= 2 and overlap == 0 and out == 0,
           f"at {tt} s: most caption lines {worst_lines}, caption box touching the frame edge {out} times, "
           f"overlapping the charts' box {overlap} times (lossless)")
    rid = next(k for k, v in q.items() if v["class_type"] == "C2V_RenderComposition")
    duck = next(k for k, v in q.items() if v["class_type"] == "C2V_AudioDuck")
    envs = {}
    for name, track in (("ducked", [duck, 0]), ("plain", q[duck]["inputs"]["ducked"])):
        m = copy.deepcopy(q)
        m[comp]["inputs"].pop("audio.track1")
        m[comp]["inputs"]["audio.track0"] = track
        h = P.comfy.run(m, timeout=3600)
        envs[name], _ = _audio_env(P.comfy.download(h["outputs"][rid]["images"][0], tmp_path / f"{name}.mp4"))
    speech = [(w["start"] + off, w["end"] + off) for w in words]
    s0, s1 = speech[0][0] + 0.5, speech[-1][1] - 0.5
    db = {k: 20 * np.log10(e[int(s0 / hop):int(s1 / hop)].mean()) for k, e in envs.items()}
    P.crit(5, db["plain"] - db["ducked"] >= 8,
           f"music alone during the narration ({s0:.1f}-{s1:.1f} s): {db['plain']:.1f} dB without ducking, "
           f"{db['ducked']:.1f} dB ducked ({db['plain'] - db['ducked']:.1f} dB lower; the bed itself is louder in its "
           "middle, so before / after the narration is not the same music)")

    def alt(e):
        for v in e.values():
            if v["class_type"] == "LoadAudio" and v["inputs"]["audio"] == "c2v_explainer_voice.flac":
                v["inputs"]["audio"] = "c2v_explainer_voice_alt.flac"
    P.comfy.upload(MEDIA / "c2v_explainer_voice_alt.flac")
    a = copy.deepcopy(q)
    alt(a)
    a["990"] = {"class_type": "PreviewAny", "inputs": {"source": [tr, 0]}}
    ha = P.comfy.run(a, timeout=3600)
    awords = json.loads(ha["outputs"]["990"]["text"][0])
    _, aink, ag = _b14_counts(P.comfy.download(ha["outputs"][rid]["images"][0], tmp_path / "alt.mp4"), red)
    an = len(aink)
    anum = {k: next(w["start"] + off for w in awords if w["text"].strip("%") == k) for k in ("62", "38")}
    ab0, ag0 = next(i for i in range(an) if aink[i] > 200), next(i for i in range(an) if ag[i] > 100)
    P.crit(6, abs(ab0 - anum["62"] * fps) <= 2 and abs(ag0 - anum["38"] * fps) <= 2 and an != n,
           f"other narration ({an / fps:.2f} s film vs {n / fps:.2f} s), graph unchanged: bars at frame {ab0} vs '62' "
           f"at {anum['62'] * fps:.1f}, gauge at {ag0} vs '38' at {anum['38'] * fps:.1f}; criteria 1, 2, 4, 5 are "
           "measured on the first narration only")
    P.shared([2.0, 5.0, 9.0, 12.0])
    P.crit("S3", None, "no hold marked")
    finish(P, [(2.0, "libtv-story.mp4", 3.0, "first sentence, cut-out"),
               (5.0, "ae04-vox-data-report.mp4", 6.0, "bars growing"),
               (7.5, "ae13-animated-captions.mp4", 5.0, "word-highlighted captions"),
               (10.0, "ae04-vox-data-report.mp4", 14.0, "gauge / second number"),
               (12.5, "libtv-story.mp4", 12.0, "page built up")])

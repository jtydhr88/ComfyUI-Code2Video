from __future__ import annotations

import copy
import json

import av
import numpy as np
import pytest
from PIL import Image
from scipy import ndimage

from tests.bench_media_a import B05_VALUES_B, write_bench_media_a
from tests.native import harness as Hn
from tests.bench_harness import Clip, Piece, comfy  # noqa: F401

BOTH_BACKENDS = True


@pytest.fixture(scope="module", autouse=True)
def media_a(comfy, tmp_path_factory):  # noqa: F811
    for f in write_bench_media_a(tmp_path_factory.mktemp("media_a")):
        comfy.upload(f)


def stills_with(P: Piece, times, values: dict | None = None):
    q = copy.deepcopy(P.shipped if values else P.prompt)
    for k in [k for k, v in q.items() if v["class_type"] == "C2V_RenderComposition"]:
        del q[k]
    q["900"] = {"class_type": "C2V_RenderFrames", "inputs": {"composition": P.comp,
                                                              "times": ",".join(f"{t:.5f}" for t in times),
                                                              "param_values": json.dumps(values or {})}}
    q["901"] = {"class_type": "PreviewImage", "inputs": {"images": ["900", 0]}}
    h = P.comfy.run(q, timeout=3600)
    assert h["status"]["status_str"] == "success", json.dumps(h["status"]["messages"])[-3000:]
    out = []
    for i, it in enumerate(h["outputs"]["901"]["images"]):
        p = P.comfy.download(it, P.tmp / f"{P.name}-v-{len(list(P.tmp.iterdir()))}-{i}.png")
        out.append(np.asarray(Image.open(p).convert("RGB")))
    return dict(zip(times, out))


def render_with(P: Piece, values: dict) -> Clip:
    q = copy.deepcopy(P.shipped)
    q[P.node("C2V_RenderComposition")]["inputs"]["param_values"] = json.dumps(values)
    h = P.comfy.run(q, timeout=3600)
    assert h["status"]["status_str"] == "success", json.dumps(h["status"]["messages"])[-3000:]
    return Clip(P.comfy.download(h["outputs"][P.node("C2V_RenderComposition")]["images"][0],
                                 P.tmp / f"{P.name}-values.mp4"))


def runs(mask_1d, min_len=1, gap=1):
    xs = np.nonzero(mask_1d)[0]
    if not len(xs):
        return []
    return [r for r in np.split(xs, np.nonzero(np.diff(xs) > gap)[0] + 1) if len(r) >= min_len]


def hold_diff(clip: Clip, a: int, b: int) -> float:
    fr = clip.frames(range(a, b + 1))
    return max(np.abs(fr[i].astype(int) - fr[i + 1].astype(int)).mean() for i in range(a, b))


def _race_bars(img, x0=None):
    g = img.astype(int)
    bar = (g.max(-1) < 70) | ((g[..., 0] > 170) & (g[..., 1] < 120) & (g[..., 2] < 110))
    if x0 is None:
        x0 = next(c for c in range(130, 400) if bar[180:1000, c].sum() > 300)
    rows = runs(bar[:, x0 + 3], min_len=20)
    out = []
    for r in rows:
        y = int(r.mean())
        line = bar[y, x0:]
        end = int(np.argmin(line)) if not line.all() else len(line)
        out.append((y, end))
    return out, x0


def _race_ok(img, values):
    bars, _ = _race_bars(img)
    want = sorted(values, reverse=True)
    lens = [b[1] for b in bars]
    if len(lens) != len(want):
        return False, f"{len(lens)} bars"
    err = max(abs(a / lens[0] - b / want[0]) for a, b in zip(lens, want))
    return all(a >= b for a, b in zip(lens, lens[1:])) and err <= 0.01, f"max ratio error {err:.4f}"


def _months(img, values):
    g = img.astype(int)
    sat = (g.max(-1) - g.min(-1)) > 60
    base = max(y for y in range(600, 1000) if sat[y, 300:1700].sum() > 600) + 1
    cols = runs(sat[base - 4, :], min_len=20)
    heights, tops = [], []
    for r in cols:
        c = int(r.mean())
        y = base - 1
        while sat[y, c] and y > 0:
            y -= 1
        heights.append(base - 1 - y)
        tops.append((y + 1, int(r[0]), int(r[-1])))
    err = max(abs(h / max(heights) - v / max(values)) for h, v in zip(heights, values)) if len(heights) == 12 else 9
    y8, l8, r8 = tops[7]
    dark = g.max(-1) < 60
    ys, xs = np.nonzero(dark[y8 - 80:y8 + 2, l8 - 40:r8 + 40])
    tip_y = int(ys.max()) + y8 - 80
    tip_x = float(xs[ys == ys.max()].mean()) + l8 - 40
    tip = float(np.hypot(tip_y - y8, tip_x - (l8 + r8) / 2))
    return len(heights) == 12 and err <= 0.01, err, tip


def test_b05_data_charts(comfy, tmp_path):  # noqa: F811
    P = Piece(comfy, "b05_data_charts", tmp_path)
    clip = P.render()
    params = json.loads(next(v for v in P.prompt.values()
                             if v["class_type"] == "C2V_CompositionParams")["inputs"]["params"])
    A = {k: v["default"] for k, v in params.items()}
    B = B05_VALUES_B
    ends = [0.3 + 1.2 * k for k in range(1, 7)]
    notes = {}
    for tag, vals in (("A", A), ("B", B)):
        st = stills_with(P, ends + [13.9], vals)
        race = [_race_ok(st[t], [s["values"][k] for s in vals["race"]["series"]]) for k, t in zip(range(1, 7), ends)]
        x0 = _race_bars(st[ends[-1]])[1]
        months = _months(st[13.9], vals["bars"]["series"][0]["values"])
        c = clip if tag == "A" else render_with(P, vals)
        fr = c.frames(range(36, 228))
        merged, longest = 0, 0
        for i in range(36, 228):
            bars, _ = _race_bars(fr[i], x0)
            merged = merged + 1 if len(bars) < 6 else 0
            longest = max(longest, merged)
        notes[tag] = (race, months, longest)
    for tag in ("A", "B"):
        race, months, longest = notes[tag]
        n = 1 if tag == "A" else 5
        if tag == "B":
            P.crit(5, all(ok for ok, _ in race) and months[0] and months[2] <= 3 and longest <= 10,
                   f"second data set from param_values: step ends {[e for _, e in race]}, month bars max error "
                   f"{months[1]:.4f}, tooltip tip {months[2]:.1f} px from the 8th bar's top centre, longest overlap "
                   f"{longest} frames")
            continue
        P.crit(n, all(ok for ok, _ in race), f"bar lengths at the end of each step (lossless, {ends} s), descending: "
                                             f"{[e for _, e in race]}")
        P.crit(2, longest <= 10, f"two bars overlap at most {longest} consecutive frames (0.3 s = 9 frames)")
        P.crit(3, months[0], f"month bar heights on the last frame (lossless): max ratio error {months[1]:.4f}")
        P.crit(4, months[2] <= 3, f"tooltip tip {months[2]:.1f} px from the top centre of the 8th bar (lossless)")
    hold = max(hold_diff(clip, 228, 239), hold_diff(clip, 340, 419))
    P.crit("S3", hold < 0.2, f"holds 7.6-8.0 s and 11.3-14.0 s: largest adjacent-frame mean difference {hold:.3f}")
    P.shared([1.5, 4.6, 9.0, 13.9])
    P.finish([0.2, 0.8, 1.6, 2.1, 3.0, 4.6, 6.2, 7.9, 8.4, 9.0, 10.3, 13.9],
             ["hf-bar-chart-race.jpg", "ae04-infographic-charts-pack-zoom.jpg", "hf-data-chart.jpg"])


def passes(P: Piece, layer: str, t: float, index: int = -1):
    q = {k: v for k, v in copy.deepcopy(P.prompt).items() if v["class_type"] != "C2V_RenderComposition"}
    q["910"] = {"class_type": "C2V_3DPasses", "inputs": {"source": [layer, 0], "times": f"{t:.5f}", "width": 1920,
                                                          "height": 1080, "object_index": index}}
    q["911"] = {"class_type": "PreviewImage", "inputs": {"images": ["910", 1]}}
    q["912"] = {"class_type": "MaskToImage", "inputs": {"mask": ["910", 2]}}
    q["913"] = {"class_type": "PreviewImage", "inputs": {"images": ["912", 0]}}
    h = P.comfy.run(q, timeout=3600)
    assert h["status"]["status_str"] == "success", json.dumps(h["status"]["messages"])[-3000:]
    im = []
    for node in ("911", "913"):
        p = P.comfy.download(h["outputs"][node]["images"][0], P.tmp / f"{P.name}-pass-{node}-{len(list(P.tmp.iterdir()))}.png")
        im.append(np.asarray(Image.open(p).convert("RGB")).astype(float) / 255)
    return im[0] * 2 - 1, im[1][..., 0] > 0.5


def shifts(frames):
    out = []
    lum = [Hn.luma(f[::2, ::2]) for f in frames]
    win = np.outer(np.hanning(lum[0].shape[0]), np.hanning(lum[0].shape[1]))
    for a, b in zip(lum, lum[1:]):
        A, B = np.fft.fft2((a - a.mean()) * win), np.fft.fft2((b - b.mean()) * win)
        r = np.fft.ifft2(A * B.conj() / (np.abs(A * B.conj()) + 1e-9)).real
        y, x = np.unravel_index(np.argmax(r), r.shape)
        y, x = (y if y < r.shape[0] // 2 else y - r.shape[0]), (x if x < r.shape[1] // 2 else x - r.shape[1])
        out.append((2 * x, 2 * y))
    return out


def edge_sharpness(img, mask):
    g = Hn.luma(img)
    gy, gx = np.gradient(g)
    mag = np.hypot(gx, gy)
    ring = ndimage.binary_dilation(mask, iterations=3) & ~ndimage.binary_erosion(mask, iterations=3)
    v = np.sort(mag[ring])
    return float(v[-max(1, len(v) // 5):].mean()) if len(v) else 0.0


def test_b12_3d(comfy, tmp_path):  # noqa: F811
    from tests.bench_media_a import box_face
    P = Piece(comfy, "b12_3d", tmp_path)
    clip = P.render()
    st = stills_with(P, [2.55, 5.0, 11.6])
    img = st[2.55].astype(int)
    yellow = (img[..., 0] > 150) & (img[..., 1] > 120) & (img[..., 2] < 110)
    red = (img[..., 0] > 150) & (img[..., 1] < 90) & (img[..., 2] < 100)
    ys, xs = np.nonzero(ndimage.binary_closing(yellow, iterations=8))
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    crop = st[2.55][y0:y1, x0:x1]
    flat = np.asarray(box_face().resize((x1 - x0, y1 - y0), Image.LANCZOS))
    s = Hn.ssim(crop, flat)
    reds = int(red[y0 - 20:y1 + 20, x0 - 20:x1 + 20].sum())
    P.crit(1, s > 0.9 and reds < 50,
           f"at 2.55 s (lossless) the lettered face against its flat texture: SSIM {s:.3f}; side-colour pixels around "
           f"the frontal face {reds} (no hidden face shows); other frames checked by eye")
    n, m = passes(P, "303", 1.0)
    front = m & (n[..., 2] > 0.9)
    side = m & (np.abs(n[..., 0]) > 0.7)
    lum = Hn.luma(st[5.0])
    fl, sl = float(lum[front].mean()), float(lum[side].mean())

    def dark(q):
        q["301"]["inputs"]["intensity"] = 0.0
    q = copy.deepcopy(P.prompt)
    dark(q)
    P2 = copy.copy(P)
    P2.prompt = q
    off = stills_with(P2, [5.0])[5.0]
    letters = front | side
    on_l, off_l = float(lum[letters].mean()), float(Hn.luma(off)[letters].mean())
    P.crit(2, side.sum() > 2000 and sl < fl and off_l < 0.5 * on_l,
           f"5.0 s, letters by the 3D Passes normals: {int(front.sum())} front px at luma {fl:.0f}, {int(side.sum())} "
           f"side px at {sl:.0f}; main light off: letters {on_l:.0f} -> {off_l:.0f}")
    fr = clip.frames(list(range(78, 120)) + list(range(240, 291)) + list(range(305, 360)))
    jumps = []
    for a, b in ((78, 119), (240, 290), (305, 359)):
        sh = shifts([fr[i] for i in range(a, b + 1)])
        jumps += [float(np.hypot(p[0] - q[0], p[1] - q[1])) for p, q in zip(sh, sh[1:])]
    P.crit(3, max(jumps) <= 4, f"frame-to-frame image shift changes by at most {max(jumps):.1f} px between "
                               "neighbouring frames (box yaw 2.6-4.0 s, photos 8.0-9.7 s and 10.2-12.0 s); segment 2 "
                               "is not measured this way (the letters fall while the camera moves)")
    sharp = []
    for k in range(3):
        _, mk = passes(P, "452", 3.6, 3 * k + 1)
        sharp.append(edge_sharpness(st[11.6], mk) if mk.sum() > 500 else None)
    others = [x for i, x in enumerate(sharp) if i != 1 and x]
    P.crit(4, others and sharp[1] >= 2 * max(others),
           f"11.6 s photo edge sharpness (top fifth of the gradient along each photo's outline, lossless): "
           f"{[None if x is None else round(x, 1) for x in sharp]} (focus on the second)")
    P.crit(5, not any(v["class_type"] in ("Load3D", "CreateCameraInfo") for v in P.prompt.values())
           and all(isinstance(json.loads(v["inputs"]["keys_json"]), list) for v in P.prompt.values()
                   if v["class_type"] == "C2V_3DCamera"),
           "cameras are numeric keys_json; the piece renders from the API prompt alone")
    P.crit("S3", None, "no hold in this piece's shot description")
    P.shared([1.0, 5.0, 11.6])
    P.finish([0.3, 0.9, 1.6, 2.6, 3.9, 4.3, 5.6, 6.4, 7.9, 8.8, 9.95, 11.6],
             ["ae16-3d-box-heading.jpg", "hf-film-3d-type.jpg", "ae14-photo-frame-slideshow.jpg"])


B07_BG = {"one": (255, 90, 54), "two": (29, 53, 87), "three": (42, 157, 143), "four": (244, 211, 94)}


def _present(img, tol=10, min_px=4000):
    return {k for k, c in B07_BG.items() if (np.abs(img.astype(int) - c).max(-1) <= tol).sum() >= min_px}


def test_b07_transitions(comfy, tmp_path):  # noqa: F811
    P = Piece(comfy, "b07_transitions", tmp_path)
    clip = P.render()
    seq = next(v for v in P.prompt.values() if v["class_type"] == "C2V_Sequence")
    seams = json.loads(seq["inputs"]["transitions"])
    groups = [P.prompt[seq["inputs"][f"scenes.scene{k}"][0]]["inputs"]["duration"] for k in range(4)]
    want = sum(groups) - sum(s["duration"] for s in seams)
    fr = clip.frames(range(0, 360))
    P.crit(1, clip.n == round(want * 30) and abs(want - 12) < 1e-9,
           f"{clip.n} frames = {clip.n / 30:.3f} s; scenes {groups} s minus transitions "
           f"{[s['duration'] for s in seams]} s = {want:.3f} s")
    starts = [0.0]
    for g, s in zip(groups, seams):
        starts.append(starts[-1] + g - s["duration"])
    mids = [starts[k + 1] + seams[k]["duration"] / 2 for k in range(3)]
    st = stills_with(P, mids + [6.22, 6.3, 6.38])
    seen = [_present(st[t]) for t in mids]
    ok_mid = seen[0] >= {"one", "two"} and not seen[1] and not seen[2]
    outside = {1.5: "one", 4.5: "two", 7.5: "three", 10.5: "four"}
    alone = {t: _present(fr[round(t * 30)], tol=14) for t in outside}
    P.crit(2, ok_mid and all(v == {outside[t]} for t, v in alone.items()),
           f"scene colours at the seam midpoints {[round(m, 3) for m in mids]} s (lossless): "
           f"{[sorted(s) for s in seen]} (whip: both; tiles and blob: neither); away from seams: "
           f"{ {t: sorted(v) for t, v in alone.items()} }")
    w = Hn.luma(st[mids[0]])
    gx, gy = float((np.diff(w, axis=1) ** 2).sum()), float((np.diff(w, axis=0) ** 2).sum())
    P.crit(3, gx < 0.5 * gy, f"whip midpoint ({mids[0]:.3f} s, lossless): horizontal gradient energy {gx:.3g}, "
                             f"vertical {gy:.3g}, ratio {gx / gy:.2f}")
    flat = []
    for t in (6.22, 6.3, 6.38):
        f = st[t].astype(int)
        jump = max(int(np.abs(np.diff(f, axis=0)).max()), int(np.abs(np.diff(f, axis=1)).max()))
        flat.append((jump, sorted(_present(st[t], tol=8, min_px=50))))
    P.crit(4, all(j <= 2 and not s for j, s in flat),
           f"full cover of the tiles (6.22 / 6.30 / 6.38 s, lossless): largest step between neighbouring pixels and "
           f"scene colours showing {flat}")
    y0 = int(0.8 * 1080)

    def ball_x(i):
        band = fr[i][y0 - 70:y0 + 70].astype(int)
        m = np.abs(band - (11, 61, 54)).max(-1) <= 12
        return float(np.nonzero(m)[1].mean()) if m.sum() > 200 else None
    def steps(a, b):
        xs = [ball_x(i) for i in range(a, b + 1)]
        return float(np.mean(np.diff([x for x in xs if x is not None])))
    s0 = round((starts[2] + 0.95) * 30)
    normal = steps(s0, s0 + 9)
    slow = steps(round((starts[2] + 1.35) * 30), round((starts[2] + 1.95) * 30))
    after = steps(round((starts[2] + 2.05) * 30), round((starts[2] + 2.5) * 30))
    r = slow / normal
    P.crit(5, abs(r - 0.25) <= 0.025 and abs(after / normal - 1) <= 0.1,
           f"ball px per frame: normal {normal:.2f}, slowed {slow:.2f} (ratio {r:.3f}), after {after:.2f}")
    P.crit("S3", None, "no hold in this piece's shot description")
    P.shared([1.5, mids[0], 6.3, 9.8])
    P.finish([1.5, 3.25, 3.375, 3.5, 5.0, 5.95, 6.3, 6.55, 7.6, 8.7, 8.925, 9.2],
             ["videoflow-transitions.jpg", "hf-whip-pan.jpg", "ae11-grid-grow-transition.jpg",
              "ae06-liquid-transition.jpg"])


def _audio_of(path):
    with av.open(str(path)) as c:
        s = c.streams.audio[0]
        sr, ch = s.rate, s.channels
        chunks = [f.to_ndarray() for f in c.decode(audio=0)]
    a = np.concatenate(chunks, axis=1).astype(np.float32)
    if a.shape[0] == 1 and ch > 1:
        a = a.reshape(-1, ch).T
    y = a.mean(0)
    return y / (32768.0 if np.abs(y).max() > 2 else 1.0), sr


def _follow(env, rate, attack, release):
    out, ka, kr = np.empty_like(env), np.exp(-1 / (attack * rate)), np.exp(-1 / (release * rate))
    v = 0.0
    for i, e in enumerate(env):
        v = e + (v - e) * (ka if e > v else kr)
        out[i] = v
    return out


def _per_frame(series, rate, start, fps, frames):
    out = []
    for n in range(frames):
        a = int(np.ceil((n / fps - start) * rate - 1e-9))
        b = int(np.ceil(((n + 1) / fps - start) * rate - 1e-9))
        out.append(series[max(a, 0):min(max(b, a + 1), len(series))].max(0) if b > 0 else series[0] * 0)
    return np.array(out)


def test_b11_audio_visualizer(comfy, tmp_path):  # noqa: F811
    from code2video import audiofeatures as af
    from tests.bench_media_a import ASSETS, bg_scale
    P = Piece(comfy, "b11_audio_visualizer", tmp_path)
    clip = P.render()
    fps, start = 30, 0.3
    music, msr = _audio_of(ASSETS / "c2v_visualizer_music.flac")
    out, osr = _audio_of(clip.path)
    vdur = clip.frames([0]) and clip.n / fps
    adur = len(out) / osr
    src = np.zeros(int(12 * osr))
    o0 = int(start * osr)
    src[o0:] = np.interp(np.arange(len(src) - o0) / osr, np.arange(len(music)) / msr, music)
    w = osr // 10
    gain = [float(np.sqrt((out[i * w:(i + 1) * w] ** 2).mean() / max((src[i * w:(i + 1) * w] ** 2).mean(), 1e-12)))
            for i in range(110, 120)]
    P.crit(1, abs(adur - vdur) <= 0.05 and abs(vdur - 12) < 1e-6 and all(b < a for a, b in zip(gain, gain[1:])),
           f"audio {adur:.3f} s, video {vdur:.3f} s; output / source level in 0.1 s steps over 11-12 s: "
           f"{[round(g, 2) for g in gain]}")
    fr = clip.frames(range(0, 360))
    cx, cy = 540, round(0.4 * 1080)
    radius = []
    for i in range(360):
        g = fr[i].astype(float).min(-1)
        rs = []
        for dx, dy in ((0, -1), (-1, 0), (1, 0)):
            wgt = np.clip(np.array([g[cy + dy * r, cx + dx * r] for r in range(225, 268)]) - 150, 0, None)
            if wgt.sum():
                rs.append(225 + (wgt * np.arange(43)).sum() / wgt.sum())
        radius.append(np.mean(rs) if rs else np.nan)
    radius = np.array(radius)
    from scipy.signal import butter, sosfiltfilt
    lo = sosfiltfilt(butter(4, [20.0, 250.0], btype="bandpass", fs=msr, output="sos"), music)
    rate = 200
    hop = msr // rate
    env = np.sqrt([float((lo[max(0, i * hop - hop // 2):i * hop + hop // 2] ** 2).mean()) for i in range(len(lo) // hop)])
    env = _follow(env, rate, 0.03, 0.12)
    t = np.arange(360) / fps
    e = _per_frame(env, rate, start, fps, 360)
    ok = ~np.isnan(radius) & (t > start + 0.1)
    corr = float(np.corrcoef(radius[ok], e[ok])[0, 1])
    P.crit(2, corr > 0.9, f"ring radius (brightness-weighted centre of the stroke between 225 and 268 px, inside the outer ring; MP4) against the 20-250 Hz envelope computed here (10 ms RMS, attack 0.03 s, release 0.12 s, each frame the peak of its 1 / 30 s, as the renderer samples audio values): r = {corr:.3f}")
    y0, y1 = round(0.735 * 1080 - 0.06 * 1080) - 4, round(0.735 * 1080 + 0.06 * 1080) + 4
    cols = runs((fr[3][y0:y1].astype(int).min(-1) > 150).sum(0) >= 3, min_len=2)
    def tallest(m):
        r = runs(m, min_len=1)
        return max((len(x) for x in r), default=0)
    heights = np.array([[tallest(fr[i][y0:y1, (c[0] + c[-1]) // 2].astype(int).min(-1) > 150) for c in cols]
                        for i in range(360)])
    edges = np.geomspace(40.0, 12000.0, 25)
    nwin, srate = 2048, 200
    bins = np.clip(np.searchsorted(np.fft.rfftfreq(nwin, 1 / msr), edges), 0, nwin // 2)
    padded = np.concatenate([np.zeros(nwin // 2), music, np.zeros(nwin)])
    amp = []
    for j in range(int(len(music) / msr * srate)):
        c0 = round(j * msr / srate)
        S = np.abs(np.fft.rfft(padded[c0:c0 + nwin] * np.hanning(nwin))) ** 2
        amp.append([np.sqrt(S[a:max(b, a + 1)].mean()) for a, b in zip(bins, bins[1:])])
    amp = np.array(amp)
    db = np.clip((20 * np.log10(np.maximum(amp / amp.max(0), 1e-12)) + 48) / 48, 0, 1)
    db = np.stack([_follow(db[:, b], srate, 0.03, 0.12) for b in range(24)], 1)
    energies = _per_frame(db, srate, start, fps, 360)
    live = t > start + 0.2
    order = np.argsort([c.mean() for c in cols])
    corrs = []
    for k, ci in enumerate(order):
        b = int(abs(k - 23.5) - 0.5) if len(cols) == 48 else k
        h = heights[live, ci]
        corrs.append(float(np.corrcoef(h, energies[live, b])[0, 1]) if h.std() > 0 else 0.0)
    silent = heights[3]
    P.crit(3, len(cols) == 48 and min(corrs) > 0.8 and silent.max() == silent.min(),
           f"{len(cols)} bars; height against the band's energy computed here (24 log bands 40-12000 Hz, per-band dB over 48 dB, attack 0.03 s, release 0.12 s, "
           f"mirrored): r from {min(corrs):.3f} to {max(corrs):.3f}; silent frame 3: heights "
           f"{silent.min()}-{silent.max()} px (tallest white run down each bar's centre column)")
    g = af.beat_grid(music, msr, method="builtin", beats_per_bar=4, bpm_hint=120.0)
    downs = [d + start for d in g["downbeats"]]
    q = copy.deepcopy(P.prompt)
    node = next(k for k, v in q.items() if v["class_type"] == "C2V_Composition")
    q[node]["inputs"] = {k: v for k, v in q[node]["inputs"].items()
                         if not k.startswith("layers.") or k == "layers.layer0"}
    P2 = copy.copy(P)
    P2.prompt = q
    peaks, cuts = [], {}
    for d in downs:
        k = round(d * fps)
        if k + 24 >= 360:
            continue
        ts = [(k + j) / fps for j in range(-3, 5)] + [(k + 24) / fps]
        st = stills_with(P2, ts)
        sc = [bg_scale(st[x], st[ts[-1]]) for x in ts[:-1]]
        peaks.append((k, k - 3 + int(np.argmax(sc))))
        cuts[k] = float(np.abs(st[ts[3]].astype(int) - st[ts[2]].astype(int)).mean())
    keys = next(v["inputs"]["keys"] for v in P.prompt.values()
                if v["class_type"] == "C2V_Keyframes" and "1 hold" in v["inputs"]["keys"])
    cut_frames = [round(float(x.split(":")[0]) * fps) for x in keys.splitlines()][1:]
    on_beat = all(any(abs(c - round(d * fps)) <= 1 for d in downs) for c in cut_frames)
    P.crit(4, all(abs(a - b) <= 1 for a, b in peaks) and on_beat and all(cuts.get(c, 99) > 5 for c in cut_frames),
           f"background zoom peaks (beat frame, frame of the largest zoom; lossless, background alone): {peaks}; "
           f"cuts at frames {cut_frames}, Beat Grid downbeats at frames {[round(d * fps) for d in downs]}; mean "
           f"change across the beat frame {[(k, round(v, 1)) for k, v in cuts.items()]}")
    bar_y, bx0, bw = round(0.94 * 1080), round(0.16 * 1080), 0.6 * 1080
    errs = []
    for i in range(0, 360, 7):
        row = fr[i][bar_y - 1:bar_y + 2, bx0 - 2:bx0 + int(bw) + 3].astype(int).min(-1).max(0) > 200
        width = float(np.nonzero(row)[0].max() - 1) if row.any() else 0.0
        errs.append(abs(width - bw * i / fps / 12))
    digit = [fr[i][bar_y - 20:bar_y + 20, 70:165] for i in range(360)]
    flips = [i for i in range(1, 360) if np.abs(digit[i].astype(int) - digit[i - 1].astype(int)).max() > 60]
    P.crit(5, max(errs) <= 3 and flips == [30 * s for s in range(1, 12)],
           f"progress fill width off t / 12 by at most {max(errs):.1f} px; the timer changes at frames {flips} "
           "(30 x each whole second) and nowhere else")
    P.crit("S3", None, "no hold in this piece's shot description")
    P.shared([0.2, 2.8, 6.0, 11.5])
    P.finish([0.1, 0.8, 1.6, 2.8, 3.0, 4.8, 6.8, 7.5, 8.8, 10.0, 11.2, 11.9],
             ["ae12-minimal-audio-visualizer-zoom.jpg", "ae12-particle-audio-visualizer.jpg", "rm-banger-show.jpg"])

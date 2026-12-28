from __future__ import annotations

import json
import shutil
from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image, ImageDraw

from tests.bench_harness import OUT, Piece, comfy  # noqa: F401
from tests.bench_pairs import ASSETS, _reaches, ref_frames

BOTH_BACKENDS = True


@pytest.fixture(scope="module")
def comfy_e(comfy):  # noqa: F811
    for f in sorted(ASSETS.iterdir()):
        comfy.upload(f)
    return comfy


def sheet(P: Piece, pairs) -> None:
    w, h = 640, 360
    ours = P.clip.at([p[0] for p in pairs])
    refs = {v: ref_frames(v, [p[2] for p in pairs if p[1] == v]) for v in {p[1] for p in pairs}}
    s = Image.new("RGB", (2 * w + 12, 28 + len(pairs) * (h + 22)), (16, 16, 16))
    d = ImageDraw.Draw(s)
    d.text((6, 8), f"{P.name}: ours (MP4) left, reference right, at matching moments", fill=(255, 255, 255))

    def fit(a, x, y):
        im = Image.fromarray(a)
        k = min(w / im.width, h / im.height)
        im = im.resize((round(im.width * k), round(im.height * k)))
        s.paste(im, (x + (w - im.width) // 2, y))
    for k, (t, v, rt, note) in enumerate(pairs):
        y = 28 + k * (h + 22)
        d.text((6, y + 4), f"ours {t:.2f} s", fill=(255, 255, 255))
        d.text((w + 18, y + 4), f"{v} {rt:.2f} s  {note}", fill=(255, 220, 120))
        if t in ours:
            fit(ours[t], 0, y + 20)
        if rt in refs[v]:
            fit(refs[v][rt], w + 12, y + 20)
    s.save(Path(OUT) / f"{P.name.split('_')[0]}.jpg", quality=86)


def finish(P: Piece, pairs) -> None:
    if OUT:
        Path(OUT).mkdir(parents=True, exist_ok=True)
        sheet(P, pairs)
        (Path(OUT) / "videos").mkdir(parents=True, exist_ok=True)
        shutil.copy(P.clip.path, Path(OUT) / "videos" / f"{P.name.split('_')[0]}.mp4")
    bad = [r for r in P.rows if r[1] == "fail"]
    assert not bad, bad


def keep_layers(test, bg="#000000"):
    def edit(q):
        comp = next(x["inputs"]["composition"][0] for x in q.values() if x["class_type"] == "C2V_RenderComposition")
        while q[comp]["class_type"] == "C2V_MotionBlur":
            comp = q[comp]["inputs"]["composition"][0]
        for node in [comp] + [k for k, v in q.items() if v["class_type"] == "C2V_Group" and _reaches(q, k, test)
                              and _reaches(q, comp, lambda n, k=k: n is q[k])]:
            ins = q[node]["inputs"]
            keys = sorted((k for k in ins if k.startswith("layers.")), key=lambda k: int(k[12:]))
            keep = [ins[k] for k in keys if _reaches(q, ins[k][0], test)]
            for k in keys:
                del ins[k]
            for i, v in enumerate(keep):
                ins[f"layers.layer{i}"] = v
        q[comp]["inputs"]["background"] = bg
    return edit


def no_glow(q):
    for v in q.values():
        if v["class_type"] == "C2V_Effect" and v["inputs"].get("effect") in ("glow", "bloom"):
            v["inputs"].update(effect="brightness", params=json.dumps({"amount": 1.0}))
            for k in ("value_params", "values.value0"):
                v["inputs"].pop(k, None)


def set_inputs(cls, **kv):
    def edit(q):
        for v in q.values():
            if v["class_type"] == cls:
                v["inputs"].update(kv)
    return edit


def chain(*edits):
    def edit(q):
        for e in edits:
            e(q)
    return edit


def is3d(v):
    return v["class_type"] == "C2V_3DScene"


def box(mask):
    ys, xs = np.nonzero(mask)
    return (int(xs.min()), int(xs.max()), int(ys.min()), int(ys.max())) if len(xs) else None


def edge95(img, mask):
    g = luma(img).astype(np.float32)
    mag = np.hypot(cv2.Sobel(g, cv2.CV_32F, 1, 0), cv2.Sobel(g, cv2.CV_32F, 0, 1))
    m = cv2.dilate(mask.astype(np.uint8), np.ones((9, 9), np.uint8)) > 0
    return float(np.percentile(mag[m], 95)) if m.any() else 0.0


def luma(img):
    return cv2.cvtColor(img, cv2.COLOR_RGB2GRAY).astype(float)


def test_b33_logo_reveal_3d(comfy_e, tmp_path):
    P = Piece(comfy_e, "b33_logo_reveal_3d", tmp_path)
    P.render()
    only3d = keep_layers(is3d, "#ffffff")
    ts = [0.3, 0.6, 0.9, 1.2, 1.5, 1.8, 2.1, 2.6]
    st, _ = P.stills(ts, edit=chain(only3d, set_inputs("C2V_3DScene", reflection=0.0)))
    ink = {t: luma(st[t]) < 150 for t in ts}
    widths = [(lambda b: b[1] - b[0] if b else 0)(box(ink[t])) for t in ts]
    grow = all(b >= a * 0.98 for a, b in zip(widths[:5], widths[1:6]))
    P.crit(1, widths[0] < 0.35 * max(widths) and grow,
           f"logo ink width (3D layer alone, no reflection) at {ts} s: {widths} px; turns from edge-on and grows "
           "up to 1.8 s (then the extrusion flattens and the side walls go)")
    on, _ = P.stills([4.0], edit=only3d)
    off = P.stills([4.0], edit=chain(only3d, set_inputs("C2V_3DScene", reflection=0.0)))[0][4.0]
    logo = box(luma(off) < 235)
    diff = np.abs(luma(on[4.0]) - luma(off)) > 6
    diff[:logo[3] + 1] = False
    rb = box(diff)
    ok = rb is not None and abs((rb[1] - rb[0]) - (logo[1] - logo[0])) <= 0.05 * (logo[1] - logo[0]) and \
        rb[2] - logo[3] < 200
    P.crit(2, ok, f"reflection: pixels that change when the scene's reflection is on, below the logo, span x "
                  f"{rb and (rb[0], rb[1])} vs the logo's {logo[0], logo[1]} and start {rb and rb[2] - logo[3]} px "
                  f"under it, mirrored in the floor 0.5 units below the letters (4.0 s)")
    ring = lambda v: v["class_type"] == "C2V_ShapeLayer" and v["inputs"].get("shape") == "ellipse" and \
        v["inputs"].get("width", 0) > 0.3  # noqa: E731
    arcs, _ = P.stills([1.2, 3.2], edit=chain(keep_layers(ring, "#ffffff"), set_inputs("C2V_MotionBlur", samples=1)))
    full, _ = P.stills([1.2], edit=set_inputs("C2V_MotionBlur", samples=1))
    m = luma(arcs[1.2]) < 225
    over = m & (luma(st[1.2]) < 150)
    top = float((np.abs(full[1.2].astype(int) - arcs[1.2].astype(int)).max(-1)[over] < 40).mean()) if over.any() else 0
    P.crit(3, int(m.sum()) > 2000 and int((luma(arcs[3.2]) < 225).sum()) == 0 and top > 0.8,
           f"2D rings around the 3D logo: {int(m.sum())} ring px at 1.2 s, {int((luma(arcs[3.2]) < 225).sum())} at "
           f"3.2 s; where a ring crosses the logo it is drawn on top in {top:.0%} of {int(over.sum())} px")
    url = lambda v: v["class_type"] == "C2V_TextLayer"  # noqa: E731
    ut = [6.3, 6.6, 6.9, 7.2, 7.5, 7.9]
    us, _ = P.stills(ut, edit=keep_layers(url, "#ffffff"))
    uink = [int((luma(us[t]) < 128).sum()) for t in ut]
    P.crit(4, uink[0] == 0 and all(b >= a for a, b in zip(uink, uink[1:])) and uink[-1] == uink[-2],
           f"URL typed: dark pixels at {ut} s: {uink}")
    hold, _ = P.stills([4.0, 5.0], edit=only3d)
    d = float(np.abs(hold[4.0].astype(int) - hold[5.0].astype(int)).mean())
    P.crit("S3", d < 0.2, f"3D logo holds 4.0-5.0 s: mean difference {d:.3f}")
    P.shared([0.5, 1.5, 3.0, 7.5])
    finish(P, [(0.3, "ae02-3d-logo-reveal.mp4", 0.3, "edge-on, far"), (0.8, "ae02-3d-logo-reveal.mp4", 0.8, "turning"),
               (1.2, "ae02-3d-logo-reveal.mp4", 1.2, "rings"), (1.7, "ae02-3d-logo-reveal.mp4", 1.7, "front"),
               (2.4, "ae02-3d-logo-reveal.mp4", 2.4, "flat, shapes"), (4.5, "ae02-3d-logo-reveal.mp4", 4.5, "hold, reflection"),
               (7.6, "ae02-3d-logo-reveal.mp4", 7.6, "URL")])


def test_b34_box_heading_3d(comfy_e, tmp_path):
    P = Piece(comfy_e, "b34_box_heading_3d", tmp_path)
    P.render()
    only = keep_layers(is3d, "#000000")
    ts = [0.75, 1.6, 3.0, 5.5]
    st, _ = P.stills(ts, edit=only)
    red = {t: (np.abs(st[t].astype(int) - [226, 38, 46]).max(-1) < 40) for t in ts}
    yel = {t: (np.abs(st[t].astype(int) - [245, 184, 61]).max(-1) < 40) for t in ts}
    area = {t: int((red[t] | yel[t]).sum()) for t in ts}
    P.crit(1, red[1.6].sum() > 0.95 * area[1.6],
           f"after the half turn (1.6 s) the box shows its red back face: red {int(red[1.6].sum())} of "
           f"{area[1.6]} box px")
    mask = red[0.75] | yel[0.75]
    b = box(mask)
    cols = mask.sum(0)
    near_edge, hl, hr = int(cols.max()), int(cols[b[0] + 3]), int(cols[b[1] - 3])
    seam = int(np.argmax(cols))
    mid = (b[2] + b[3]) // 2
    sides = (bool(red[0.75][mid, max(seam - 12, 0):seam].any() or yel[0.75][mid, max(seam - 12, 0):seam].any()),
             bool(red[0.75][mid, seam + 1:seam + 13].any() or yel[0.75][mid, seam + 1:seam + 13].any()))
    P.crit(2, red[0.75].sum() > 1000 and yel[0.75].sum() > 1000 and near_edge >= 1.04 * max(hl, hr) and all(sides),
           f"mid turn (0.75 s): red {int(red[0.75].sum())} and yellow {int(yel[0.75].sum())} px; the near vertical "
           f"edge (x {seam}) is {near_edge} px tall, the far edges {hl} / {hr} px (perspective, not a flat card)")
    q = P.prompt
    face = next(k for k, v in q.items() if v["class_type"] == "C2V_RenderFrames")
    probe = {k: q[k] for k in q if _reaches(q, face, lambda v, k=k: v is q[k])}
    probe["990"] = {"class_type": "PreviewImage", "inputs": {"images": [face, 0]}}
    h = P.comfy.run(probe, timeout=600)
    flat = np.asarray(Image.open(P.comfy.download(h["outputs"]["990"]["images"][0], tmp_path / "face.png"))
                      .convert("RGB"))
    fb = box(red[3.0] | yel[3.0] | (luma(st[3.0]) > 230))
    crop = st[3.0][fb[2]:fb[3] + 1, fb[0]:fb[1] + 1]
    ref = cv2.resize(flat, (crop.shape[1], crop.shape[0]), interpolation=cv2.INTER_AREA)
    r = float(np.corrcoef(luma(crop).ravel(), luma(ref).ravel())[0, 1])
    P.crit(3, r > 0.9, f"the text face at 3.0 s against the flat face texture (Render Frames of its composition), "
                       f"grey correlation {r:.3f}")
    text = lambda v: v["class_type"] == "C2V_TextLayer" and v["inputs"]["text"] in ("#soundcrate", "Shop Now")  # noqa: E731
    full, _ = P.stills([2.3, 2.9, 3.4, 4.5], edit=keep_layers(text, "#000000"))
    tag = {t: int((full[t][:1500].min(-1) > 200).sum()) for t in full}
    cta = {t: int((full[t][1500:].min(-1) > 200).sum()) for t in full}
    P.crit(4, tag[2.3] == 0 and tag[2.9] > 50 and cta[3.4] == 0 and cta[4.5] > 50,
           f"hashtag white px {tag}; Shop Now white px {cta} (hashtag after the flip, call to action last)")
    P.crit("S3", None, "the video background moves under the whole piece")
    P.shared([0.5, 2.0, 4.5])
    finish(P, [(0.12, "ae16-3d-box-heading.mp4", 0.12, "small"), (0.73, "ae16-3d-box-heading.mp4", 0.73, "turn"),
               (1.1, "ae16-3d-box-heading.mp4", 1.15, "half turn"), (2.35, "ae16-3d-box-heading.mp4", 2.41, "flip"),
               (3.0, "ae16-3d-box-heading.mp4", 3.04, "text face"), (5.0, "ae16-3d-box-heading.mp4", 4.93, "end")])


def test_b35_metal_type_3d(comfy_e, tmp_path):
    P = Piece(comfy_e, "b35_metal_type_3d", tmp_path)
    clip = P.render()
    fr = clip.frames(list(range(56, 64)) + list(range(116, 124)) + list(range(176, 184)))
    jumps = {}
    for a in (60, 120, 180):
        d = {i: float(np.abs(fr[i].astype(int) - fr[i - 1].astype(int)).mean()) for i in range(a - 3, a + 3)}
        jumps[a] = max(d, key=d.get)
    P.crit(1, all(jumps[a] == a for a in jumps), f"largest change between frames near each 2 s cut: {jumps}")
    only = keep_layers(is3d, "#000000")
    ts = [1.0, 3.0, 5.0, 7.0]
    metal, _ = P.stills(ts, edit=chain(only, no_glow))
    matte, _ = P.stills(ts, edit=chain(only, no_glow, set_inputs("C2V_3DPrimitive", metalness=0.0, roughness=0.6,
                                                                                  surface="none")))
    bands = []
    for t in ts:
        m = cv2.erode((luma(matte[t]) > 12).astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
        lm, lt = luma(metal[t])[m], luma(matte[t])[m]
        bands.append(tuple(int(x) for x in (np.percentile(lm, 10), np.percentile(lm, 90), np.percentile(lt, 10),
                                            np.percentile(lt, 90))))
    P.crit(2, all(c90 - c10 >= 1.3 * (m90 - m10) and c90 - c10 >= 90 for c10, c90, m10, m90 in bands),
           f"chrome letters show the studio map's dark and bright bands: letter luma 10th / 90th percentile per shot, "
           f"chrome then the same letters matte under the same lights: {bands}")
    fl = clip.frames([60, 63, 69, 90])
    mean = {i: round(float(luma(fl[i]).mean()), 1) for i in fl}
    P.crit(3, mean[60] - mean[90] > 60 and mean[69] - mean[90] < 25,
           f"each word flashes in: mean frame luma at frames 60 (cut), 63, 69, 90: {mean} (white flash and glow "
           "decay within 0.3 s)")
    pb, _ = P.stills([0.3, 1.95], edit=chain(only, no_glow))
    wd = [(lambda bb: bb[1] - bb[0])(box(luma(pb[t]) > 12)) for t in (0.3, 1.95)]
    P.crit(4, 0.8 < wd[1] / wd[0] < 0.97, f"camera pulls back: word width {wd} px at 0.3 / 1.95 s")
    P.crit("S3", None, "no hold: every shot has a camera move and falling particles")
    P.shared([1.0, 3.0, 5.0, 7.0])
    finish(P, [(0.1, "ae16-3d-texts.mp4", 1.6, "flash in"), (1.0, "ae16-3d-texts.mp4", 2.3, "red chrome"),
               (3.0, "ae16-3d-texts.mp4", 3.7, "steel, teal"), (4.8, "ae16-3d-texts.mp4", 4.6, "NO"),
               (7.0, "ae16-3d-texts.mp4", 6.0, "blue chrome, flare")])


def test_b36_film_type_3d(comfy_e, tmp_path):
    P = Piece(comfy_e, "b36_film_type_3d", tmp_path)
    clip = P.render()
    q = P.prompt
    cam1 = next(k for k, v in q.items() if v["class_type"] == "C2V_3DCamera")
    key0 = json.loads(q[cam1]["inputs"]["keys_json"])[:1]

    def still_cam(e):
        e[cam1]["inputs"]["keys_json"] = json.dumps(key0)
    letters = lambda v: v["class_type"] == "C2V_3DPrimitive" and v["inputs"].get("shape") == "text"  # noqa: E731
    tint = [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0)]

    def flat_letters(e):
        for v in e.values():
            if letters(v) and v["inputs"]["text"] in "THEY" and v["inputs"].get("metalness", 0) == 0:
                v["inputs"].update(material="basic", color="#%02x%02x%02x" % tint["THEY".index(v["inputs"]["text"])])
    ts = [round(0.05 * i, 2) for i in range(0, 33)]
    st, _ = P.stills(ts, edit=chain(keep_layers(is3d, "#000000"), still_cam, flat_letters, no_air,
                                    set_inputs("C2V_3DScene", reflection=0.0, shadows="off", tone_mapping="none",
                                               fog=""),
                                    set_inputs("C2V_3DCamera", dof=False)))
    end = [np.abs(st[ts[-1]].astype(int) - c).max(-1) < 30 for c in tint]
    first = []
    for c, m in zip(tint, end):
        rows = np.nonzero(m.any(1))[0]
        base = slice(rows.max() - 45, rows.max() + 1)
        hit = [t for t in ts if (np.abs(st[t][base].astype(int) - c).max(-1) < 30)[m[base]].mean() > 0.3]
        first.append(hit[0] if hit else None)
    plan = [round(-0.2 + 0.34 * i + 0.42, 2) for i in range(4)]
    P.crit(1, len(first) == 4 and all(f is not None and abs(f - p) <= 0.12 for f, p in zip(first, plan)),
           f"letters land one after another (camera held, floor band of each letter): first ink at {first} s, "
           f"planned landings {plan} s")
    t = [2.6]
    only = keep_layers(is3d, "#000000")
    on, _ = P.stills(t, edit=only)
    nore, _ = P.stills(t, edit=chain(only, set_inputs("C2V_3DScene", reflection=0.0)))
    word = box(luma(nore[2.6]) > 60)
    band = slice(word[3] + 4, min(word[3] + 160, 1079))
    gain = float((luma(on[2.6])[band, word[0]:word[1]] - luma(nore[2.6])[band, word[0]:word[1]]).mean())
    ref_on = luma(on[2.6])[band, word[0]:word[1]]
    P.crit(2, gain > 2.0, f"the word mirrors in the glossy floor: under it {gain:.2f} levels brighter than with "
                          f"the reflection off (2.6 s), up to {ref_on.max():.0f}")
    rocks_only = chain(keep_layers(is3d, "#000000"), still_cam, no_air,
                       lambda e: [v["inputs"].update(opacity=0.0) for v in e.values() if letters(v)])
    rs, _ = P.stills([0.15, 0.5, 0.8], edit=rocks_only)
    n = {tt: int(cv2.connectedComponents(((luma(rs[tt]) > 25) & (luma(rs[tt]) < 120)).astype(np.uint8))[0] - 1)
         for tt in rs}
    P.crit(3, n[0.15] < n[0.5] and n[0.5] > 3, f"debris thrown up as letters land: separate rock blobs {n} "
                                                 "(letters hidden, camera held)")
    fr = clip.frames([97, 98, 99, 100, 101])
    d = {i: float(np.abs(fr[i].astype(int) - fr[i - 1].astype(int)).mean()) for i in (98, 99, 100, 101)}
    P.crit(4, max(d, key=d.get) == 99, f"cut to the chrome shot at 3.3 s (frame 99): frame changes {d}")
    P.crit("S3", None, "no hold: the camera tracks through both shots")
    P.shared([0.6, 2.4, 5.0])
    finish(P, [(0.2, "hf-film-3d-type.mp4", 0.17, "first letter"), (0.7, "hf-film-3d-type.mp4", 0.83, "falling"),
               (1.5, "hf-film-3d-type.mp4", 1.5, "word"), (2.9, "hf-film-3d-type.mp4", 1.83, "rocks"),
               (4.0, "hf-film-3d-type.mp4", 2.6, "chrome word"), (6.5, "hf-film-3d-type.mp4", 3.17, "chrome, DOF")])


def test_b37_photo_tiles_3d(comfy_e, tmp_path):
    P = Piece(comfy_e, "b37_photo_tiles_3d", tmp_path)
    P.render()
    def no_strays(q):
        for v in q.values():
            t = v["inputs"].get("template")
            if v["class_type"] == "C2V_3DInstances" and q[t[0]]["inputs"].get("side") == "double":
                v["inputs"]["opacity"] = 0.0
    only = chain(keep_layers(is3d, "#000000"), no_strays)
    srcs = ["c2v_photo_harbour.jpg", "c2v_photo_man_in_hat.jpg", "c2v_photo_fisherman.jpg"]
    aligned = [1.6, 5.2, 9.5]
    st, _ = P.stills(aligned + [3.0, 6.6], edit=only)
    errs = []
    for t, src in zip(aligned, srcs):
        img = st[t]
        b = box(img.max(-1) > 0)
        full = cv2.resize(np.asarray(Image.open(ASSETS / src).convert("RGB")), (b[1] - b[0] + 1, b[3] - b[2] + 1),
                          interpolation=cv2.INTER_AREA).astype(float)
        crop = img[b[2]:b[3] + 1, b[0]:b[1] + 1].astype(float)[3:-3, 3:-3]
        ref = full[3:-3, 3:-3]
        errs.append(round(float(np.abs(crop - ref).mean()), 2))
    P.crit(1, max(errs) < 12, f"from the aligned camera the tiles make the photo: mean difference to the photo "
                              f"{errs} levels at {aligned} s (seams included)")
    spread = []
    for t in (3.0, 6.6):
        spread.append(round(float((st[t].max(-1) > 0).mean()), 3))
    tiles_px = [round(float((st[t].max(-1) > 0).mean()), 3) for t in aligned]
    P.crit(2, all(s < 0.9 * min(tiles_px) or s > 1.1 * max(tiles_px) for s in spread),
           f"between the aligned moments the tiles are apart: covered fraction {spread} at 3.0 / 6.6 s vs "
           f"{tiles_px} aligned")
    titles = lambda v: v["class_type"] == "C2V_TextLayer" and v["inputs"].get("font") == "Bebas Neue"  # noqa: E731
    tt, _ = P.stills([0.5, 1.6, 3.0, 5.2, 9.5], edit=keep_layers(titles, "#000000"))
    on = {t: int((tt[t].min(-1) > 200).sum()) for t in tt}
    P.crit(3, on[0.5] == 0 and on[3.0] == 0 and on[1.6] > 300 and on[5.2] > 300 and on[9.5] > 300,
           f"title plates only while a photo is aligned: white px {on}")
    P.crit("S3", None, "the last photo holds 8.2-11.3 s with drifting text around it")
    P.shared([0.6, 2.8, 9.0])
    finish(P, [(0.4, "ae16-3d-photo-gallery.mp4", 16.6, "tiles converge"),
               (1.6, "ae16-3d-photo-gallery.mp4", 17.9, "aligned + title"),
               (3.0, "ae16-3d-photo-gallery.mp4", 18.7, "fly-through"),
               (4.2, "ae16-3d-photo-gallery.mp4", 19.1, "next converges"),
               (5.2, "ae16-3d-photo-gallery.mp4", 19.5, "aligned"),
               (9.5, "ae16-3d-photo-gallery.mp4", 22.0, "last photo")])


def no_air(q):
    for v in q.values():
        if v["class_type"] == "C2V_3DLights" and v["inputs"].get("lights_json"):
            v["inputs"]["lights_json"] = json.dumps([{k: x for k, x in L.items() if k != "volume"}
                                                    for L in json.loads(v["inputs"]["lights_json"])])


def hide_scene(q):
    for k, v in list(q.items()):
        if v["class_type"] == "C2V_LayerId":
            q[f"{k}9"] = {"class_type": "C2V_Transform", "inputs": {"target": v["inputs"]["layer"], "opacity": 0.0}}
            v["inputs"]["layer"] = [f"{k}9", 0]


def no_catcher(q):
    for v in q.values():
        if v["class_type"] == "C2V_3DPrimitive" and v["inputs"].get("material") == "shadow":
            v["inputs"]["opacity"] = 0.0


def test_b38_turntable_3d(comfy_e, tmp_path):
    P = Piece(comfy_e, "b38_turntable_3d", tmp_path)
    P.render()
    only = chain(keep_layers(is3d, "#ffffff"), no_catcher)
    ts = [1.0, 2.6, 3.0, 3.4, 3.8, 4.2, 5.0]
    st, _ = P.stills(ts, edit=only)
    wd = [(lambda b: b[1] - b[0])(box(luma(st[t]) < 200)) for t in ts]
    area = [int((luma(st[t]) < 200).sum()) for t in ts]
    P.crit(1, min(area[1:6]) < 0.6 * area[0] and abs(wd[-1] - wd[0]) <= 0.03 * wd[0],
           f"turntable: model area at {ts} s: {area} px (small side-on: lenses edge-on, thin temples), width at 1.0 "
           f"and 5.0 s {wd[0]} / {wd[-1]} px (back to the front view)")
    col, _ = P.stills([1.5, 7.0], edit=only)
    hue = {}
    for t in (1.5, 7.0):
        m = luma(col[t]) < 200
        hsv = cv2.cvtColor(col[t], cv2.COLOR_RGB2HSV)
        hue[t] = (round(float(hsv[..., 1][m].mean()), 1), round(float(hsv[..., 2][m].mean()), 1))
    P.crit(2, hue[7.0][0] > hue[1.5][0] + 30 and hue[7.0][1] > hue[1.5][1] + 40,
           f"Midnight -> Lemon: saturation, value of the model {hue}")
    names = lambda v: v["class_type"] == "C2V_TextLayer"  # noqa: E731
    nt = [0.3, 0.6, 0.8, 1.0, 1.4, 1.6]
    ns, _ = P.stills(nt, edit=keep_layers(names, "#ffffff"))
    ink = [int((luma(ns[t]) < 150).sum()) for t in nt]
    P.crit(3, ink[0] < ink[2] < ink[-1] and ink[-1] == ink[-2],
           f"name letters come in one after another from the centre: dark px at {nt} s: {ink}")
    P.crit("S3", None, "the model always moves")
    P.shared([0.6, 3.5, 7.5])
    finish(P, [(0.6, "libtv-360.mp4", 5.8, "front"), (1.5, "libtv-360.mp4", 6.5, "name"),
               (3.2, "libtv-360.mp4", 7.2, "side"), (5.0, "libtv-360.mp4", 9.8, "front, light sweep"),
               (6.4, "libtv-360.mp4", 11.2, "second colour, tumble"), (8.5, "libtv-360.mp4", 12.5, "")])


def test_b39_phone_3d(comfy_e, tmp_path):
    P = Piece(comfy_e, "b39_phone_3d", tmp_path)
    P.render()
    only = chain(keep_layers(is3d, "#ffffff"), no_catcher)

    def drop_screen(q):
        for v in q.values():
            if v["class_type"] == "C2V_DeviceMockup":
                v["inputs"].pop("screen", None)
    ts = [0.25, 3.5]
    a, _ = P.stills(ts, edit=only)
    b, _ = P.stills(ts, edit=chain(only, drop_screen))
    walls, outside = [], []
    for t in ts:
        body = luma(b[t]) < 200
        screen = np.abs(a[t].astype(int) - b[t].astype(int)).max(-1) > 8
        outside.append(int((screen & ~cv2.dilate(body.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)).sum()))
        bb = box(screen)
        row = body[(bb[2] + bb[3]) // 2]
        xs = np.nonzero(row)[0]
        walls.append((int(bb[0] - xs.min()), int(xs.max() - bb[1])))
    lo, hi = sorted(walls[1])
    P.crit(1, hi >= 2 * max(lo, 1) and hi >= 20,
           f"thickness: body bands left / right of the screen at mid height {walls} px at {ts} s; at 3.5 s (turned "
           "about 15 degrees) the far side shows the side wall")
    P.crit(2, max(outside) == 0, f"the video stays inside the phone body: screen pixels outside it {outside}")
    v, _ = P.stills([3.0, 3.5], edit=only)
    d = float(np.abs(v[3.0].astype(int) - v[3.5].astype(int)).mean())
    P.crit(3, d > 1.0, f"the screen plays the video: frames 3.0 / 3.5 s differ by {d:.2f} on average")
    end, _ = P.stills([7.95])
    bgc = np.array([0x35, 0x3a, 0x78])
    left = float((np.abs(end[7.95].astype(int) - bgc).max(-1) > 6).mean())
    P.crit(4, left < 0.005, f"the phone has left at 7.95 s: {left:.4f} of the frame differs from the background")
    P.crit("S3", None, "the phone sways for the whole piece")
    P.shared([0.8, 3.0, 6.0])
    finish(P, [(0.3, "ae05-smartphone-promo.mp4", 4.25, "phone turns in"),
               (0.8, "ae05-smartphone-promo.mp4", 4.85, "circle grows"),
               (1.6, "ae05-smartphone-promo.mp4", 6.65, "settled"),
               (3.0, "ae05-smartphone-promo.mp4", 7.6, "title, body"),
               (5.5, "ae05-smartphone-promo.mp4", 9.4, "sway"),
               (7.3, "ae05-smartphone-promo.mp4", 11.2, "exit")])


def test_b40_focus_pull_3d(comfy_e, tmp_path):
    P = Piece(comfy_e, "b40_focus_pull_3d", tmp_path)
    P.render()
    only = keep_layers(is3d, "#ffffff")
    ts = [1.0, 3.5]
    st, _ = P.stills(ts, edit=only)
    crisp, _ = P.stills(ts, edit=chain(only, set_inputs("C2V_3DCamera", dof=False)))
    sharp = {}
    for t in ts:
        ink = luma(crisp[t]) < 235
        half = ink.shape[1] // 2
        la, lb = np.zeros_like(ink), np.zeros_like(ink)
        la[:, :half], lb[:, half:] = ink[:, :half], ink[:, half:]
        sharp[t] = tuple(round(edge95(st[t], m) / max(edge95(crisp[t], m), 1e-6), 2) for m in (la, lb))
    P.crit(1, min(sharp[1.0][0], sharp[3.5][1]) >= 3 * max(sharp[1.0][1], sharp[3.5][0]),
           f"focus pull: 95th percentile edge gradient with depth of field / without it, (near left butterfly, far right butterfly) "
           f"{sharp}")
    corners = lambda v: v["class_type"] == "C2V_ShapeLayer"  # noqa: E731
    br, _ = P.stills(ts, edit=keep_layers(corners, "#ffffff"))
    cx = {}
    for t in ts:
        bb = box(np.abs(br[t].astype(int) - [0x2f, 0x6b, 0xff]).max(-1) < 60)
        cx[t] = round((bb[0] + bb[1]) / 2 / 1920, 3)
    P.crit(2, cx[1.0] < 0.35 and cx[3.5] > 0.6, f"focus brackets follow the subject in focus: centre x {cx}")
    labels = lambda v: v["class_type"] == "C2V_TextLayer"  # noqa: E731
    lt = [1.5, 2.3, 3.5]
    ls, _ = P.stills(lt, edit=keep_layers(labels, "#ffffff"))
    xs = {t: (lambda b: b and round((b[0] + b[1]) / 2 / 1920, 3))(box(luma(ls[t]) < 128)) for t in lt}
    P.crit(3, xs[1.5] and xs[1.5] < 0.35 and xs[2.3] is None and xs[3.5] and xs[3.5] > 0.6,
           f"distance label under the subject in focus, none while the focus moves: centre x {xs}")
    P.crit("S3", None, "the butterflies flap and drift for the whole piece")
    P.shared([0.5, 3.0, 6.5])
    finish(P, [(1.0, "libtv-feature.mp4", 14.75, "near in focus, 0.5m"),
               (2.3, "libtv-feature.mp4", 15.3, "focus moves"),
               (3.5, "libtv-feature.mp4", 15.9, "far in focus, 3m"),
               (5.6, "libtv-feature.mp4", 16.4, "subject comes forward"),
               (6.8, "libtv-feature.mp4", 16.9, "end")])


def test_e_assets_are_current(tmp_path):
    from tests.bench_media_e import write_bench_media_e
    made = write_bench_media_e(tmp_path)
    for p in made:
        read = (lambda f: Image.open(f).tobytes()) if p.suffix == ".png" else Path.read_bytes
        assert read(ASSETS / p.name) == read(p), f"{p.name}: run python -m tests.bench_media_e"

from __future__ import annotations

import shutil
from pathlib import Path

import av
import numpy as np
import pytest
from PIL import Image, ImageDraw

from tests.bench_harness import OUT, REFS, Piece

ASSETS = Path(__file__).resolve().parents[1] / "examples" / "media"
REF_VIDEOS = REFS / "videos"


@pytest.fixture(scope="module")
def comfy_c(comfy):
    for f in sorted(ASSETS.iterdir()):
        comfy.upload(f)
    return comfy


def ref_frames(video: str, times) -> dict[float, np.ndarray]:
    out = {}
    with av.open(str(REF_VIDEOS / video)) as c:
        s = c.streams.video[0]
        want = sorted(times)
        k = 0
        for f in c.decode(video=0):
            t = float(f.pts * s.time_base)
            while k < len(want) and t + 1e-3 >= want[k]:
                out[want[k]] = f.to_ndarray(format="rgb24")
                k += 1
            if k >= len(want):
                break
    return out


def fit(img: np.ndarray, w: int, h: int) -> Image.Image:
    im = Image.fromarray(img)
    s = min(w / im.width, h / im.height)
    im = im.resize((max(1, round(im.width * s)), max(1, round(im.height * s))))
    box = Image.new("RGB", (w, h), (0, 0, 0))
    box.paste(im, ((w - im.width) // 2, (h - im.height) // 2))
    return box


def pair_sheet(P: Piece, pairs, out: Path) -> None:
    w, h = 640, 360
    ours = P.clip.at([p[0] for p in pairs])
    refs = {v: ref_frames(v, [p[2] for p in pairs if p[1] == v]) for v in {p[1] for p in pairs}}
    s = Image.new("RGB", (2 * w + 12, 28 + len(pairs) * (h + 22)), (16, 16, 16))
    d = ImageDraw.Draw(s)
    d.text((6, 8), f"{P.name}: ours (MP4) left, reference right, at matching moments", fill=(255, 255, 255))
    for k, (t, v, rt, note) in enumerate(pairs):
        y = 28 + k * (h + 22)
        d.text((6, y + 4), f"ours {t:.2f} s", fill=(255, 255, 255))
        d.text((w + 18, y + 4), f"{v} {rt:.2f} s  {note}", fill=(255, 220, 120))
        if t in ours:
            s.paste(fit(ours[t], w, h), (0, y + 20))
        if rt in refs[v]:
            s.paste(fit(refs[v][rt], w, h), (w + 12, y + 20))
    s.save(out, quality=86)


def finish(P: Piece, pairs) -> None:
    if OUT:
        pid = P.name.split('_')[0]
        pair_sheet(P, pairs, Path(OUT) / f"{pid}.jpg")
        (Path(OUT) / "videos").mkdir(parents=True, exist_ok=True)
        shutil.copy(P.clip.path, Path(OUT) / "videos" / f"{pid}.mp4")
    bad = [r for r in P.rows if r[1] == "fail"]
    assert not bad, bad


def hold_diff(frames: dict, a: int, b: int) -> float:
    return max(float(np.abs(frames[i].astype(int) - frames[i + 1].astype(int)).mean()) for i in range(a, b))

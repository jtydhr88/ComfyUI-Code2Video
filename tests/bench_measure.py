from __future__ import annotations

import shutil
from pathlib import Path

import av
import numpy as np
import pytest
from PIL import Image, ImageDraw

from tests.bench_harness import OUT, Piece
from tests.bench_pairs import ASSETS, _reaches, ref_frames


@pytest.fixture(scope="module")
def comfy_d(comfy):
    for f in sorted(ASSETS.iterdir()):
        comfy.upload(f)
    return comfy


def _box(mask: np.ndarray):
    ys, xs = np.nonzero(mask)
    return (int(xs.min()), int(xs.max()), int(ys.min()), int(ys.max())) if len(xs) else None


def _only(test, bg="#ff00ff"):
    def edit(q):
        comp = next(k for k, v in q.items() if v["class_type"] == "C2V_Composition")
        ins = q[comp]["inputs"]
        keep = [ins[k] for k in sorted((k for k in ins if k.startswith("layers.")), key=lambda k: int(k[12:]))
                if _reaches(q, ins[k][0], test)]
        for k in [k for k in ins if k.startswith("layers.")]:
            del ins[k]
        for i, v in enumerate(keep):
            ins[f"layers.layer{i}"] = v
        ins["background"] = bg
    return edit


def _rms_env(path, hop=0.05):
    with av.open(str(path)) as c:
        sr = c.streams.audio[0].rate
        x = np.concatenate([f.to_ndarray().reshape(-1, f.samples).mean(0) for f in c.decode(audio=0)])
    n = int(sr * hop)
    x = x[:len(x) // n * n].reshape(-1, n)
    return np.sqrt((x.astype(np.float64) ** 2).mean(1)), len(x) * hop


def finish_tall(P: Piece, pairs, w=360, h=640) -> None:
    if OUT:
        ours = P.clip.at([p[0] for p in pairs])
        s = Image.new("RGB", (len(pairs) * (2 * w + 16), h + 44), (16, 16, 16))
        d = ImageDraw.Draw(s)
        d.text((6, 6), f"{P.name}: ours (MP4) left, reference right in each pair", fill=(255, 255, 255))
        for k, (t, v, rt, note) in enumerate(pairs):
            x = k * (2 * w + 16)
            ref = ref_frames(v, [rt]).get(rt)
            d.text((x + 4, 24), f"ours {t:.2f} s | {rt:.2f} s {note}", fill=(255, 220, 120))
            if t in ours:
                s.paste(Image.fromarray(ours[t]).resize((w, h)), (x, 44))
            if ref is not None:
                s.paste(Image.fromarray(ref).resize((w, h)), (x + w, 44))
        s.save(Path(OUT) / f"{P.name.split('_')[0]}.jpg", quality=86)
        (Path(OUT) / "videos").mkdir(parents=True, exist_ok=True)
        shutil.copy(P.clip.path, Path(OUT) / "videos" / f"{P.name.split('_')[0]}.mp4")
    bad = [r for r in P.rows if r[1] == "fail"]
    assert not bad, bad

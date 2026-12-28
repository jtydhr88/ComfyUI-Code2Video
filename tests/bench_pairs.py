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
def comfy_b(comfy):
    for f in sorted(ASSETS.iterdir()):
        comfy.upload(f)
    return comfy


def ref_frames(video: str, times) -> dict[float, np.ndarray]:
    out = {}
    with av.open(str(REF_VIDEOS / video)) as c:
        fps = float(c.streams.video[0].average_rate)
        want = {round(t * fps): t for t in times}
        for i, f in enumerate(c.decode(video=0)):
            if i in want:
                out[want[i]] = f.to_ndarray(format="rgb24")
            if i >= max(want):
                break
    return out


def pair_sheet(P: Piece, pairs, out: Path) -> None:
    w, h = 640, 360
    ours = P.clip.at([p[0] for p in pairs])
    refs = {}
    for v in {p[1] for p in pairs}:
        refs[v] = ref_frames(v, [p[2] for p in pairs if p[1] == v])
    s = Image.new("RGB", (2 * w + 12, 28 + len(pairs) * (h + 22)), (16, 16, 16))
    d = ImageDraw.Draw(s)
    d.text((6, 8), f"{P.name}: ours (MP4) left, reference right, at matching moments", fill=(255, 255, 255))
    for k, (t, v, rt, note) in enumerate(pairs):
        y = 28 + k * (h + 22)
        d.text((6, y + 4), f"ours {t:.2f} s", fill=(255, 255, 255))
        d.text((w + 18, y + 4), f"{v} {rt:.2f} s  {note}", fill=(255, 220, 120))
        if t in ours:
            s.paste(Image.fromarray(ours[t]).resize((w, h)), (0, y + 20))
        if rt in refs[v]:
            r = Image.fromarray(refs[v][rt])
            s.paste(r.resize((w, round(r.height * w / r.width))).crop((0, 0, w, h)), (w + 12, y + 20))
    s.save(out, quality=86)


def finish(P: Piece, pairs) -> None:
    if OUT:
        pid = P.name.split('_')[0]
        pair_sheet(P, pairs, Path(OUT) / f"{pid}.jpg")
        (Path(OUT) / "videos").mkdir(parents=True, exist_ok=True)
        shutil.copy(P.clip.path, Path(OUT) / "videos" / f"{pid}.mp4")
    bad = [r for r in P.rows if r[1] == "fail"]
    assert not bad, bad


def _reaches(q: dict, k: str, test) -> bool:
    seen, todo = set(), [k]
    while todo:
        k = todo.pop()
        if k in seen or k not in q:
            continue
        seen.add(k)
        if test(q[k]):
            return True
        todo += [v[0] for v in q[k]["inputs"].values() if isinstance(v, list) and v and isinstance(v[0], str)]
    return False


def _is(cls, **kv):
    return lambda v: v["class_type"] == cls and all(v["inputs"].get(k) == x for k, x in kv.items())

from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
MEDIA = ROOT / "examples" / "media"
EXAMPLES = sorted([*(ROOT / "examples" / "api").rglob("*.json"), *(ROOT / "example_workflows").glob("*.json")])


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_example_media_is_shipped(path):
    names = set(re.findall(r"c2v_[\w.-]+\.\w+", path.read_text(encoding="utf-8")))
    assert not sorted(n for n in names if not (MEDIA / n).is_file())


@pytest.mark.neutral
def test_drive_model_holds_every_triangle_facing_out(tmp_path):
    from code2video.render.native.raycast import gltf_read
    from tests.bench_media_g import drive_glb, ring
    shipped = MEDIA / "c2v_hard_drive.glb"
    assert shipped.read_bytes() == drive_glb(tmp_path / "drive.glb").read_bytes()
    doc = gltf_read.parse_container(shipped.read_bytes())[0]
    count = {n["name"]: doc["accessors"][doc["meshes"][n["mesh"]]["primitives"][0]["indices"]]["count"]
             for n in doc["nodes"]}
    assert count["Platter"] == count["Clamp"] == 96 * 8 * 3
    pos, nrm, idx = ring(1.15, 0.3, 0.04)
    a, b, c = pos[idx.reshape(-1, 3)].transpose(1, 0, 2)
    assert (np.einsum("ij,ij->i", np.cross(b - a, c - a), nrm[idx[::3]]) > 0).all()


def test_preview_and_render_extract_the_same_clip_at_once(tmp_path):
    from code2video.media import extract_frames
    with ThreadPoolExecutor(4) as pool:
        got = list(pool.map(lambda _: extract_frames(MEDIA / "c2v_test_video.mp4", tmp_path), range(4)))
    assert all(g == got[0] for g in got)
    assert len(list(Path(got[0]["dir"]).glob("*.jpg"))) == got[0]["count"]

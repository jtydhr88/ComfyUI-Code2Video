import ast
import json
import os
import shutil
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from code2video.catalogue import _comfy_on_path
from code2video.media import MediaResolver
from code2video.render import render_range, render_video, reuse
from code2video.render.shots import RECORD, folder_of
from tests.native.scenes import comp, kf
from tests.native.scenes_3d import anim, o, s3d
from tests.native.test_blender_models import blender
from tests.native.test_blender_reuse import frames  # noqa: F401
from tests.native.test_blender_scene import DAY, close_workers, needs_blender  # noqa: F401

_comfy_on_path()

pytestmark = pytest.mark.native_only
FRAMES = 4


def film(end=1.0):
    view = o("camera", [anim("x", kf((0, 0, "linear"), (0.2, 0.5, "linear"), (0.3, end, "linear")))], position=[0, 1, 6], target=[0, 0, 0], fov=35)
    objects = [o("primitive", shape="box", texture="input:wood.png"), o("model", src="input:values.blend", position=[0, 0, -2]), view, DAY]
    c = comp([s3d(objects, engine="blender", samples=4)], w=64, h=36, duration=0.4)
    c["canvas"]["fps"] = 10
    return c


@pytest.fixture(scope="module")
def inputs(tmp_path_factory):
    folder = tmp_path_factory.mktemp("inputs")
    blender("blender_timed.py", folder)
    for f in folder.iterdir():
        if f.name != "values.blend":
            f.unlink()
    Image.fromarray(np.random.default_rng(0).integers(0, 255, (32, 32, 3), np.uint8)).save(folder / "wood.png")
    return folder


def resolver(folder, store):
    return MediaResolver(roots={"input": folder}, store=store)


def drawn(c, folder, tmp, store):
    return render_range(c, list(range(FRAMES)), transparent=False, resolver=resolver(folder, tmp), store=store, backend="native").images


def names(folder: Path) -> set[str]:
    return {p.name for p in folder.rglob("*") if p.is_file() and len(p.name) == 64}


@needs_blender
def test_the_same_film_from_another_folder_or_with_touched_files_finds_the_same_frames(inputs, tmp_path, frames):  # noqa: F811
    there = tmp_path / "somewhere" / "else"
    shutil.copytree(inputs, there)
    first = drawn(film(), inputs, tmp_path / "a", tmp_path / "layers")
    kept = names(tmp_path / "layers")
    assert len(frames) == FRAMES == len(kept)
    for f in there.iterdir():
        os.utime(f, (1_000_000_000, 1_000_000_000))
    second = drawn(film(), there, tmp_path / "b", tmp_path / "layers")
    assert len(frames) == FRAMES and names(tmp_path / "layers") == kept and all(map(np.array_equal, first, second))
    assert reuse.key(film(), resolver(inputs, tmp_path / "a")) == reuse.key(film(), resolver(there, tmp_path / "b"))
    Image.new("RGB", (32, 32), "#00ff00").save(there / "wood.png")
    drawn(film(), there, tmp_path / "b", tmp_path / "layers")
    assert len(frames) == 2 * FRAMES and reuse.key(film(), resolver(inputs, tmp_path / "a")) != reuse.key(film(), resolver(there, tmp_path / "b"))


@needs_blender
def test_a_frame_drawn_elsewhere_is_used_from_where_it_is_put(inputs, tmp_path, frames):  # noqa: F811
    drawn(film(), inputs, tmp_path / "a", tmp_path / "other machine")
    group = next((tmp_path / "other machine").iterdir())
    shutil.copytree(group, tmp_path / "layers" / group.name)
    frames.clear()
    drawn(film(), inputs, tmp_path / "a", tmp_path / "layers")
    assert frames == []
    shot = tmp_path / "output" / "shots" / "one"
    (shot / "v1").mkdir(parents=True)
    for f in group.iterdir():
        shutil.copyfile(f, shot / "v1" / f.name)
    render_video(film(), tmp_path / "a.mp4", resolver=resolver(inputs, tmp_path / "a"), store=tmp_path / "empty", shot=shot, backend="native")
    assert frames == [] and (shot / "v1" / RECORD).is_file()


def test_the_digest_of_the_renderer_is_its_content_and_nothing_else(tmp_path, monkeypatch):
    for name, end in (("one", b"\n"), ("two", b"\r\n")):
        root = tmp_path / name
        (root / "code2video/render/blender").mkdir(parents=True)
        (root / "code2video/render/blender/stage.py").write_bytes(b"A = 1" + end)
        (root / "requirements.txt").write_text("av\n", encoding="utf-8")
    (tmp_path / "two/README.md").write_text("another text", encoding="utf-8")
    seen = []
    for name in ("one", "two"):
        monkeypatch.setattr(reuse, "PACK", tmp_path / name)
        reuse.digest.cache_clear()
        seen.append(reuse.digest("blender"))
    (tmp_path / "two/code2video/render/blender/stage.py").write_bytes(b"A = 2\n")
    reuse.digest.cache_clear()
    seen.append(reuse.digest("blender"))
    monkeypatch.undo()
    reuse.digest.cache_clear()
    assert seen[0] == seen[1] != seen[2]


def test_a_shot_has_a_folder_of_its_film_and_part():
    out = Path("output")
    assert folder_of(out, "code2video/reef/Reef - Dive", "Act 1/Dive/Descent") == out / "code2video/reef/shots/Act 1/Dive/Descent"
    assert folder_of(out, "code2video/reef/Reef - Dive", "") == out / "code2video/reef/shots/Reef - Dive"
    assert folder_of(out, "code2video/render", "") is None


@needs_blender
def test_finished_frames_stay_in_the_versions_of_their_shot(inputs, tmp_path, frames):  # noqa: F811
    shot = tmp_path / "output" / "shots" / "Dive"

    def render(c, name):
        frames.clear()
        render_video(c, tmp_path / f"{name}.mp4", resolver=resolver(inputs, tmp_path / "a"), store=tmp_path / "layers", shot=shot, determinism=False,
                     backend="native")
        return len(frames)
    assert render(film(), "a") == FRAMES and len(names(shot / "v1")) == FRAMES and names(tmp_path / "layers") == set()
    shutil.rmtree(tmp_path / "layers", ignore_errors=True)
    assert render(film(), "b") == 0 and [p.name for p in shot.iterdir()] == ["v1"]
    assert render(film(end=2.0), "c") == 1 and len(names(shot / "v2")) == 1
    record = json.loads((shot / "v2" / RECORD).read_text(encoding="utf-8"))
    assert list(record["frames"]) == ["0", "1", "2", "3"] and set(record["kept_in"].values()) == {"Dive/v1"} and len(record["kept_in"]) == 3
    assert render(film(), "d") == 0


def test_the_key_of_a_frame_knows_every_file_that_draws_it():
    folder, seen, todo = reuse.PACK / "code2video/render/blender", set(), ["stage", "handler"]
    while todo:
        seen.add(name := todo.pop())
        for n in ast.walk(ast.parse((folder / f"{name}.py").read_text(encoding="utf-8"))):
            if isinstance(n, ast.ImportFrom) and n.level == 1:
                todo += {n.module or x.name for x in n.names} - seen - {"export", "seen"}
    assert {f"code2video/render/blender/{n}.py" for n in seen} <= {*reuse.SOURCES["blender"]}

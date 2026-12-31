from __future__ import annotations

import gc
import json
import os
import shutil
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pytest

from code2video import modelcache
from code2video.catalogue import _comfy_on_path
from code2video.media import MediaResolver
from code2video.render import prepare, reuse
from code2video.render.blender import convert, find, timed_file
from tests.native.scenes import comp
from tests.native.scenes_3d import o, s3d

_comfy_on_path()

pytestmark = pytest.mark.neutral
MB = 1 << 20


class Blender:
    version = (5, 3, 1)


@pytest.fixture
def media(tmp_path, monkeypatch):
    import folder_paths
    for name in ("user", "input", "output", "temp"):
        monkeypatch.setattr(folder_paths, f"{name}_directory", str(tmp_path / name))
        (tmp_path / name).mkdir()
    return tmp_path / "user/__code2video/models"


def cap(tmp_path, mb):
    file = tmp_path / "user/default/comfy.settings.json"
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(json.dumps({modelcache.SETTING: mb / 1024}), encoding="utf-8")


def add(folder, name, used):
    folder.mkdir(parents=True, exist_ok=True)
    files = [folder / f"{name}{x}" for x in (".glb", ".blend", ".time")]
    for f in files:
        f.write_bytes(bytes(MB))
        os.utime(f, (used, 1000))
    return files


def names(folder):
    return sorted({f.stem for f in folder.iterdir() if f.suffix in modelcache.MADE})


@pytest.fixture
def blender(monkeypatch):
    made = []

    def call(worker, name, op, args, *rest):
        made.append(args["src"])
        w = timed_file.Writer(args["time"])
        w.close({"count": 1, "fps": 24, "start": 0, "nodes": {}, "told": [], "only": [], "air": ""})
        for key in ("glb", "blend"):
            with open(args[key], "wb") as f:
                f.write(key.encode() + bytes(MB))
        return {"files": []}, None
    monkeypatch.setattr(convert, "find_blender", Blender)
    monkeypatch.setattr(convert, "watched", call)
    monkeypatch.setattr(convert.BLENDER, "start", lambda: None)
    return made


def shown(name, tmp_path):
    (tmp_path / "input" / name).write_bytes(name.encode())
    return prepare(comp([s3d([o("model", src=f"input:{name}")], engine="blender")]), check=False)


def test_a_look_at_a_model_stores_it_once(media, blender, tmp_path):
    prep = shown("a.blend", tmp_path)
    assert sorted(f.suffix for f in media.rglob("*") if f.is_file() and f.stat().st_size > MB) == [".blend", ".glb"]
    p = prep.composition["layers"][0]["params"]["objects"][0]["params"]
    for ref in (p["src"], p["blend_file"]):
        path = prep.files[prep.options["media"][ref].lstrip("/")]
        assert path.parent == media and path.is_file() and prep.resolver.resolve(ref) == path


def test_the_models_used_longest_ago_go_first(media, tmp_path):
    folder = media
    for name, used in (("b", 3000), ("a", 5000), ("c", 4000), ("d", 2000)):
        add(folder, name, used)
    cap(tmp_path, 7)
    modelcache.trim(folder)
    assert names(folder) == ["a", "c"]


def test_using_a_model_again_keeps_it_and_leaves_its_time_of_change(media, tmp_path):
    folder = media
    old = add(folder, "old", 2000)
    add(folder, "new", 3000)
    assert modelcache.hold(old, None)
    assert {f.stat().st_mtime for f in old} == {1000}
    cap(tmp_path, 4)
    modelcache.trim(folder)
    assert names(folder) == ["old"]


def test_a_model_in_use_stays_until_its_user_is_gone(media, blender, tmp_path):
    cap(tmp_path, 1)
    folder = media
    first = shown("a.blend", tmp_path)
    second = shown("b.blend", tmp_path)
    assert len(names(folder)) == 2 and all(f.is_file() for f in (*first.files.values(), *second.files.values()))
    del first
    modelcache.trim(folder)
    assert [n[0] for n in names(folder)] == ["b"]
    del second
    modelcache.trim(folder)
    assert names(folder) == [] and not list(folder.glob("*.hold"))


def test_a_model_whose_user_is_done_and_waits_for_the_garbage_collector_goes(media, blender, tmp_path):
    gc.disable()
    cap(tmp_path, 1)
    first = shown("a.blend", tmp_path)
    first.drawn["itself"] = first
    del first
    try:
        shown("b.blend", tmp_path)
    finally:
        gc.enable()
    assert [n[0] for n in names(media)] == ["b"]


def test_a_moving_model_that_was_drawn_goes_when_it_is_over_the_limit(media, tmp_path):
    *_, file = add(media, "moving", 2000)
    w = timed_file.Writer(file)
    w.close({"count": 2, "fps": 24, "start": 0, "nodes": {"0": {}}})
    assert timed_file.opened(str(file)).data is not None
    cap(tmp_path, 1)
    modelcache.trim(media)
    assert names(media) == []


def test_a_model_another_process_uses_stays_and_one_left_by_a_dead_process_goes(media, tmp_path):
    folder = media
    for name in ("theirs", "left"):
        add(folder, name, 2000)
    (folder / f"theirs.{os.getppid()}-1f.hold").touch()
    (folder / "left.99999999-1f.hold").touch()
    cap(tmp_path, 1)
    modelcache.trim(folder)
    assert names(folder) == ["theirs"] and [f.name for f in folder.glob("left*")] == []


def test_a_model_that_went_is_made_again_when_it_is_shown(media, blender, tmp_path):
    cap(tmp_path, 1)
    shown("a.blend", tmp_path)
    shown("b.blend", tmp_path)
    assert [n[0] for n in names(media)] == ["b"] and len(blender) == 2
    again = shown("a.blend", tmp_path)
    assert len(blender) == 3 and all(f.is_file() for f in again.files.values())
    shown("a.blend", tmp_path)
    assert len(blender) == 3


def test_a_model_is_not_converted_again_after_comfyui_emptied_its_temp_folder(media, blender, tmp_path):
    shown("a.blend", tmp_path)
    shutil.rmtree(tmp_path / "temp")
    modelcache.tidy(MediaResolver().models)
    assert all(f.is_file() for f in shown("a.blend", tmp_path).files.values()) and len(blender) == 1


def test_a_finished_render_is_found_after_the_model_it_was_drawn_from_went(media, blender, tmp_path):
    video = tmp_path / "output/a.mp4"
    video.write_bytes(b"film")
    reuse.keep("k", video, shown("a.blend", tmp_path).resolver)
    shutil.rmtree(media)
    assert reuse.find("k") == video


def test_what_a_killed_comfyui_left_goes_at_the_next_start(media, tmp_path):
    add(media, "kept-0-1-5.3.1", 2000)
    add(media, "left-0-1-5.3.1", 1000)
    for name in ("kept-0", "left-0"):
        (media / f"{name}.json").write_text("[]")
    mark, half = media / f"left-0-1-5.3.1.{os.getpid()}-1f.hold", media / f"made.{os.getpid()}-1f.hold"
    mark.touch()
    half.mkdir()
    (half / "made.glb").write_bytes(bytes(MB))
    for f in (mark, half):
        os.utime(f, (1000, 1000))
    cap(tmp_path, 3)
    modelcache.tidy(media)
    assert sorted(f.name for f in media.iterdir()) == ["kept-0-1-5.3.1.blend", "kept-0-1-5.3.1.glb", "kept-0-1-5.3.1.time", "kept-0.json"]


def test_the_setting_is_the_size_in_gb_and_ten_without_it(media, tmp_path, monkeypatch):
    folder = media
    add(folder, "a", 2000)
    modelcache.trim(folder)
    assert names(folder) == ["a"] and modelcache.GB == 10
    monkeypatch.setattr(modelcache, "GB", 1 / 1024)
    modelcache.trim(folder)
    assert names(folder) == []
    add(folder, "a", 2000)
    cap(tmp_path, 3)
    modelcache.trim(folder)
    assert names(folder) == ["a"]


def test_films_that_need_a_new_model_at_once_wait_for_one_conversion(media, blender, tmp_path, monkeypatch):
    call = convert.watched
    monkeypatch.setattr(convert, "watched", lambda *a: time.sleep(0.5) or call(*a))
    (tmp_path / "input/a.blend").write_bytes(b"a")
    with ThreadPoolExecutor(4) as pool:
        got = list(pool.map(lambda _: convert.converted(tmp_path / "input/a.blend", media), range(4)))
    assert len(blender) == 1 and len(set(got)) == 1 and all(f.is_file() for f in got[0])


def test_films_that_give_a_new_glb_a_surface_at_once_wait_for_one_copy(media, tmp_path, monkeypatch):
    from code2video import surface3d
    from tests.fixtures_3d import product_glb
    made, api, src = [], surface3d.api, tmp_path / "input/m.glb"
    product_glb(src)
    monkeypatch.setattr(surface3d, "api", lambda: made.append(src) or time.sleep(0.5) or api())
    with ThreadPoolExecutor(4) as pool:
        got = list(pool.map(lambda _: surface3d.model(src, "marble", 1.0, media), range(4)))
    assert len(made) == 1 and len(set(got)) == 1 and got[0].is_file()


def test_glbs_given_a_surface_count_too(media, tmp_path):
    from code2video import surface3d
    from tests.fixtures_3d import product_glb
    src = tmp_path / "input/m.glb"
    product_glb(src)
    folder, media_of = media, MediaResolver()
    add(folder, "old", 2000)
    cap(tmp_path, 1)
    out = surface3d.model(src, "marble", 1.0, folder, media_of)
    assert names(folder) == [out.stem] and np.frombuffer(out.read_bytes()[:4], "S4")[0] == b"glTF"

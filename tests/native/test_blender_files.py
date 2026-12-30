import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np
import psutil
import pytest
from PIL import Image

from code2video.catalogue import _comfy_on_path
from code2video.media import MediaResolver
from code2video.render import prepare, render_frames, reuse, shaders, workers
from code2video.render.blender.convert import converted
from code2video.render.blender.find import find_blender
from code2video.render.blender.pool import BLENDER
from code2video.render.native.three_d.client import Scene3DLayer
from tests.native.scenes import comp
from tests.native.scenes_3d import o, s3d
from tests.native.test_blender_models import blender
from tests.native.test_blender_scene import DAY, close_workers, layer, needs_blender  # noqa: F401

_comfy_on_path()

pytestmark = [pytest.mark.native_only, needs_blender]
VIEW = o("camera", position=[0, 0, 6], target=[0, 0, 0], fov=35)


def paint(folder, **pictures):
    for name, color in pictures.items():
        Image.new("RGB", (16, 16), color).save(folder / f"{name}.png")


@pytest.fixture
def room(tmp_path):
    folder = tmp_path / "input"
    folder.mkdir()
    paint(folder, near="#ff0000", far="#0000ff")
    blender("blender_linked.py", folder, 1.6)
    return folder


def film(engine):
    return comp([s3d([o("model", src="input:room.blend"), VIEW, DAY], engine=engine, samples=8, tone_mapping="none")], w=240, h=136, duration=0.1)


@pytest.fixture
def looks(room, tmp_path):
    def seen(engine):
        r = MediaResolver(roots={"input": room}, store=tmp_path / "media")
        img = np.asarray(render_frames(film(engine), [0], backend="native", resolver=r, store=tmp_path / "layers").images[0], int)
        return ["rgb"[int(np.argmax(img[68, x, :3]))] if img[68, x, :3].max() > 60 else " " for x in (84, 156, 178)]
    return seen


@pytest.mark.parametrize("engine", ["pygfx", "raycast", "blender"])
def test_a_changed_picture_or_library_of_a_blend_file_is_drawn(room, looks, engine):
    assert looks(engine) == ["r", "b", "b"]
    paint(room, near="#00ff00")
    assert looks(engine) == ["g", "b", "b"]
    paint(room, far="#ff0000")
    assert looks(engine) == ["g", "r", "r"]
    blender("blender_linked.py", room, 0.8, "shelf")
    assert looks(engine) == ["g", "r", " "]


def test_a_blend_file_is_converted_again_only_when_a_file_it_uses_changed(room, tmp_path, monkeypatch):
    asked, call = [], BLENDER.call
    monkeypatch.setattr(BLENDER, "call", lambda op, *rest: asked.append(op) or call(op, *rest))
    src, made = room / "room.blend", tmp_path / "made"
    first = converted(src, made)
    assert converted(src, made) == first and asked == ["convert"]
    (room / "far.png").unlink()
    gone = converted(src, made)
    assert converted(src, made) == gone and asked == ["convert"] * 2 and not {*first} & {*gone}


def test_the_kept_render_the_node_and_the_preview_follow_the_files_of_a_blend_file(room, tmp_path, monkeypatch):
    import folder_paths
    from code2video.nodes.three_d_objects import Model3D
    from code2video.preview.ident import fingerprints
    monkeypatch.setattr(folder_paths, "input_directory", str(room))
    monkeypatch.setattr(folder_paths, "temp_directory", str(tmp_path / "temp"))
    monkeypatch.setattr(folder_paths, "get_system_user_directory", lambda name: str(tmp_path / name))
    r, video = MediaResolver(), tmp_path / "a.mp4"
    prepare(film("pygfx"), resolver=r)
    video.write_bytes(b"film")
    reuse.keep("k", video, r)

    def known():
        return Model3D.fingerprint_inputs("room.blend"), fingerprints(film("pygfx"), MediaResolver())
    before = known()
    assert reuse.find("k") == video and known() == before
    paint(room, far="#00ff00")
    assert reuse.find("k") is None and [a == b for a, b in zip(before, known())] == [False, False]


def test_blender_draws_on_after_it_converted_a_file(room, tmp_path):
    glb = converted(room / "room.blend", tmp_path / "made")[0]
    lay = layer("blender", [o("model", src=str(glb)), VIEW, DAY])
    before = lay.frame(0, 240, 136).astype(int)
    (room / "near.png").unlink()
    converted(room / "room.blend", tmp_path / "made")
    lay.last = (None, None)
    assert before.any() and np.abs(lay.frame(0, 240, 136) - before).max() <= 3


def test_a_conversion_between_the_load_and_the_frame_of_a_scene_costs_no_look(room, tmp_path, monkeypatch):
    glb = converted(room / "room.blend", tmp_path / "made")[0]
    lay, load = layer("blender", [o("model", src=str(glb)), VIEW, DAY]), Scene3DLayer.ensure
    before = lay.frame(0, 240, 136).astype(int)

    def convert():
        with BLENDER.lock:
            BLENDER.start()
            made = {k: str(tmp_path / f"other.{k}") for k in ("glb", "blend", "time")}
            BLENDER.call("convert", {"src": str(room / "room.blend"), **made}, 60)

    def loaded(self):
        load(self)
        other = threading.Thread(target=convert)
        other.start()
        other.join(5)
        others.append(other)
    others = []
    monkeypatch.setattr(Scene3DLayer, "ensure", loaded)
    lay.last = (None, None)
    after = lay.frame(0, 240, 136)
    for other in others:
        other.join(60)
    assert len(others) == 2 and np.abs(after - before).max() <= 3


def test_a_cancelled_conversion_ends_blender(room, tmp_path, monkeypatch):
    from comfy.model_management import InterruptProcessingException
    pids = []

    def cancel(text):
        pids.append(BLENDER.worker.pid)
        raise InterruptProcessingException()
    monkeypatch.setattr(shaders, "asked", cancel)
    monkeypatch.setattr(workers, "SLOW", 0.0, raising=False)
    with pytest.raises(InterruptProcessingException):
        converted(room / "room.blend", tmp_path / "made")
    assert not psutil.pid_exists(pids[0]) and list((tmp_path / "made").iterdir()) == []


def working(parent):
    exe = Path(find_blender().path).resolve()
    try:
        return [c for c in psutil.Process(parent).children() if Path(c.exe()) == exe and "--version" not in c.cmdline() and c.cpu_times().user > 0.1]
    except psutil.NoSuchProcess:
        return []


def test_a_conversion_ends_with_the_process_that_asked_for_it(room, tmp_path):
    script = tmp_path / "ask.py"
    script.write_text(f"import sys\nfrom pathlib import Path\nsys.path.insert(0, {str(Path(__file__).resolve().parents[2])!r})\n"
                      "from code2video.render.blender.convert import converted\nconverted(Path(sys.argv[1]), Path(sys.argv[2]))\n", encoding="utf-8")
    p = subprocess.Popen([sys._base_executable, str(script), str(room / "room.blend"), str(tmp_path / "made")],
                         env={**os.environ, "__PYVENV_LAUNCHER__": sys.executable})
    until, found = time.monotonic() + 60, []
    while not found and time.monotonic() < until:
        time.sleep(0.01)
        found = working(p.pid)
    found[0].suspend()
    p.kill()
    gone, alive = psutil.wait_procs(found, timeout=5)
    for c in alive:
        c.kill()
    assert len(gone) == 1 and alive == []

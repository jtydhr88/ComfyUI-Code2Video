import json
from pathlib import Path

import pytest

from code2video.render.blender import pool
from code2video.render.blender.pool import BLENDER
from tests.native.test_blender_models import blender
from tests.native.test_blender_scene import DAY, FRONT, close_workers, layer, needs_blender  # noqa: F401
from tests.native.scenes_3d import o

pytestmark = [pytest.mark.native_only, needs_blender]


@pytest.fixture
def loads(monkeypatch):
    BLENDER.stop()
    asked, call = [], BLENDER.call

    def noted(op, *rest):
        if op == "load":
            asked.append(BLENDER.worker.pid)
        return call(op, *rest)
    monkeypatch.setattr(BLENDER, "call", noted)
    return asked


def scene(shape):
    return layer("blender", [o("primitive", shape=shape), FRONT, DAY], samples=1)


def draw(*layers):
    for lay in layers:
        lay.drawn("frame", 1, 0, 32, 32, None)


def test_light_scenes_drawn_in_turn_stay_loaded(loads):
    for _ in range(3):
        draw(scene("box"), scene("sphere"))
    assert len(loads) == 2 and len(set(loads)) == 1


def test_a_new_scene_does_not_add_to_a_blender_that_holds_too_much(loads, monkeypatch):
    monkeypatch.setattr(pool, "LEAST", 0, raising=False)
    monkeypatch.setattr(pool, "SHARE", 1 << 60, raising=False)
    a = scene("box")
    draw(a, a, scene("box"))
    assert len(loads) == 1
    b = scene("sphere")
    draw(b)
    assert len(set(loads)) == 2
    draw(a, b, a, b)
    assert len(loads) == 3 and len(set(loads)) == 2


def test_blender_keeps_little_of_the_volume_files_it_has_read(tmp_path):
    blender("blender_cache.py", Path(pool.__file__).with_name("worker.py"), tmp_path / "seen")
    assert json.loads((tmp_path / "seen").read_text(encoding="utf-8")) == [1024, 1024]

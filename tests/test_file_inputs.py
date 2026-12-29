from __future__ import annotations

import os

import pytest

from code2video import input_files, media
from code2video.catalogue import _comfy_on_path
from code2video.schema.build import layer

_comfy_on_path()

from code2video.nodes import all_nodes  # noqa: E402

pytestmark = pytest.mark.neutral

NODES = {n.define_schema().node_id: n for n in all_nodes()}


@pytest.fixture
def folder(tmp_path, monkeypatch):
    roots = {k: tmp_path / k for k in ("input", "output", "temp")}
    for p in roots.values():
        p.mkdir()
    for m in (media, input_files):
        monkeypatch.setattr(m, "_comfy_roots", lambda: roots)
    monkeypatch.setattr("code2video.fonts._comfy_roots", lambda: roots)
    return roots["input"]


def put(folder, *names):
    for i, n in enumerate(names):
        p = folder / n
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"x")
        os.utime(p, (1000 + i, 1000 + i))


def test_every_input_that_names_a_file_has_the_picker():
    kinds = {}
    for name, node in NODES.items():
        for i in node.define_schema().inputs:
            if i.id in ("src", "files") or i.id.endswith("_src") or i.id == "font" and "input:" in (i.tooltip or ""):
                spec = i.as_dict()
                assert spec.get("widgetType") == "C2V_FILE", f"{name}.{i.id}"
                kinds[f"{name[4:]}.{i.id}"] = spec["files"]
    fonts = ("CalloutLayer", "CaptionsLayer", "ChartLayer", "CounterLayer", "RouteLayer", "SourceCode", "TextLayer")
    assert kinds == {"ImageLayer.src": "image", "VideoLayer.src": "video", "AudioTrack.src": "audio", "LottieLayer.src": "lottie",
                     "CodeLayer.files": "any", "RouteLayer.map_src": "image", "RegionsLayer.src": "regions", "3DLights.environment_src": "surroundings",
                     "3DModel.src": "model", "3DPrimitive.texture_src": "image", "Effect.image_src": "lut", **{f"{n}.font": "font" for n in fonts}}


def test_the_list_has_the_matching_files_newest_first(folder):
    put(folder, "a.PNG", "sub/b.jpg", "song.wav", "clip.mp4", "3d/robot.glb", "fonts/Brand.ttf", ".hidden/c.png", ".d.png")
    assert input_files.input_files("image") == ["sub/b.jpg", "a.PNG"]
    assert input_files.input_files("audio") == ["clip.mp4", "song.wav"]
    assert input_files.input_files("model") == ["3d/robot.glb"]
    assert input_files.input_files("font") == ["input:fonts/Brand.ttf"]
    assert len(input_files.input_files("any")) == 6


def test_a_font_file_outside_the_list_passes_validation(folder):
    put(folder, "fonts/Listed.ttf", "brand/Own.ttf")
    check = NODES["C2V_TextLayer"].validate_inputs
    assert "input:brand/Own.ttf" not in input_files.input_files("font")
    assert [check(font=f) for f in ("Inter", "input:fonts/Listed.ttf", "input:brand/Own.ttf", None)] == [True] * 4
    assert "Intre" in check(font="Intre") and "missing.ttf" in check(font="input:missing.ttf")


def test_the_effect_takes_a_lut_file(folder):
    put(folder, "look.cube")
    run = NODES["C2V_Effect"].execute
    chain = run(layer=layer("background", {"fill": "#000000"}), effect="lut", image_src="look.cube").args[0]["chain"]
    assert chain[-1]["params"]["image"] == "input:look.cube"
    with pytest.raises(media.MediaError):
        run(layer=layer("background", {"fill": "#000000"}), effect="lut", image_src="none.cube")

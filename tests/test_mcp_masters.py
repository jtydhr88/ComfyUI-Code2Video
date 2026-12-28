from __future__ import annotations

from pathlib import Path

import av
import pytest

from code2video.render.backend import blender_available
from tests.test_mcp import boxes, errors, mcp, piece  # noqa: F401

pytestmark = [pytest.mark.native_only, pytest.mark.api]


def captioned() -> dict:
    wf = piece()
    wf["words"] = {"class_type": "C2V_CaptionsLayer", "inputs": {
        "captions": "1\n00:00:00,200 --> 00:00:01,200\nHello there\n", "size": 0.1, "color": "#ffffff", "highlight": "none",
        "highlight_color": "#ffd60a", "position": "bottom"}}
    wf["comp"]["inputs"]["layers.layer2"] = ["words", 0]
    return wf


def test_a_master_is_rendered_reused_and_delivered(mcp):  # noqa: F811
    r = mcp("film", op="write", film="mastered", title="Mastered", workflow=captioned())
    assert errors(r) == []
    made = mcp("render", film="mastered", quality="draft", master="prores")
    mov, cues = map(Path, made["master_files"])
    assert made["master"] == "prores" and mov.stem == cues.stem == Path(made["video"]["filename"]).stem
    assert (made["checks"]["flicker_s"], made["checks"]["jumps_s"]) == ([], [])
    with av.open(str(mov)) as c:
        assert (c.streams.video[0].pix_fmt, c.streams.video[0].frames) == ("yuv422p10le", 20)
    assert "Hello there" in cues.read_text(encoding="utf-8")
    again = mcp("render", film="mastered", quality="draft", master="prores")
    assert again["sections"][0]["rendered"] is False and again["master_files"] == made["master_files"]
    done = mcp("deliver", film="mastered")
    assert [Path(p).name for p in done["master_files"]] == ["Mastered_v1.mov", "Mastered_v1.vtt"]
    assert Path(done["master_files"][0]).read_bytes() == mov.read_bytes() and "master none -> prores" in done["changed_in_the_workflow"]
    pictures = mcp("render", film="mastered", quality="draft", master="png")["master_files"]
    assert len(list(Path(pictures[0]).iterdir())) == 20 and Path(pictures[1]).suffix == ".vtt"


def test_a_flash_the_film_has_as_a_layer_is_no_jump(mcp):  # noqa: F811
    wf = piece()
    wf["flash"] = {"class_type": "C2V_ShapeLayer", "inputs": {"shape": "rect", "width": 1.0, "height": 1.0, "fill": "#ffffff", "start": 0.9, "duration": 0.1}}
    wf["comp"]["inputs"]["layers.layer2"] = ["flash", 0]
    mcp("film", op="write", film="flash", workflow=wf)
    assert mcp("render", film="flash", quality="draft")["checks"]["jumps_s"] == []


@pytest.mark.parametrize("engine", ["pygfx", pytest.param("blender", marks=pytest.mark.skipif(not blender_available(), reason="no Blender"))])
def test_noise_is_measured_on_a_scene_drawn_by_blender_and_the_film_is_delivered(mcp, engine):  # noqa: F811
    name, wf = f"grainy-{engine}", boxes()
    wf["comp"]["inputs"] |= {"duration": 2.0, "layers.layer4": ["grain", 0]}
    wf["over"] = {"class_type": "C2V_AdjustmentLayer", "inputs": {}}
    wf["grain"] = {"class_type": "C2V_Effect", "inputs": {"layer": ["over", 0], "effect": "filmGrain", "params": "{\"amount\": 0.3, \"luminance_response\": 0}"}}
    assert errors(mcp("film", op="write", film=name, workflow=wf)) == []
    checks = mcp("render", film=name, quality="draft", engine_3d=engine)["checks"]
    assert bool(checks["flicker_s"]) is (engine == "blender") and checks["problems"] == [], checks
    assert mcp("deliver", film=name)["delivered"]["filename"] == f"{name}_v1.mp4"

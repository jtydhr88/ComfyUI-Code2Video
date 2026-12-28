import json
import subprocess
import sys

import pytest

from tests.comfy_server import COMFY

if str(COMFY) not in sys.path:
    sys.path.insert(0, str(COMFY))
import folder_paths  # noqa: E402

from code2video import catalogue, speech  # noqa: E402
from code2video.agent.build import Workflow  # noqa: E402
from code2video.mcp import nodes  # noqa: E402


def test_catalogue_files_are_fresh():
    r = subprocess.run([sys.executable, "-m", "code2video.catalogue", "--check"], cwd=catalogue.ROOT,
                       capture_output=True, text=True, timeout=600)
    assert r.returncode == 0, r.stdout + r.stderr[-2000:]


def test_catalogue_files_do_not_list_this_machines_checkpoints_and_fonts(monkeypatch, tmp_path):
    files = []
    monkeypatch.setattr(folder_paths, "input_directory", str(tmp_path))
    for names in ((), ("medium",), ("base", "large-v3", "small")):
        monkeypatch.setattr(speech, "whisper_models", lambda names=names: dict.fromkeys(names))
        files.append(catalogue.render_files())
        (tmp_path / "own.ttf").touch()
    assert files[0] == files[1] == files[2]


def test_the_builder_and_c2v_nodes_offer_what_this_comfyui_has(monkeypatch, tmp_path):
    monkeypatch.setattr(folder_paths, "input_directory", str(tmp_path))
    monkeypatch.setattr(speech, "whisper_models", lambda: {"medium": None})
    (tmp_path / "fonts").mkdir()
    (tmp_path / "fonts" / "own.ttf").touch()
    wf = Workflow()
    assert wf.nodes[wf.Transcribe(audio=wf.node("LoadAudio", audio="a.wav"), model="medium").id]["inputs"]["model"] == "medium"
    assert wf.TextLayer(text="x", font="input:fonts/own.ttf")
    with pytest.raises(ValueError, match="'base' is not an option"):
        wf.Transcribe(audio=wf.node("LoadAudio", audio="a.wav"), model="base")
    told = nodes.nodes(["TextLayer", "font_options"])["nodes"]
    font = next(i for i in told["C2V_TextLayer"]["inputs"] if i["name"] == "font")
    assert "input:fonts/own.ttf" in font["options"] and "input:fonts/own.ttf" in told["font_options"]


def test_catalogue_covers_every_node_and_preset():
    cat = json.loads(catalogue.JSON_PATH.read_text(encoding="utf-8"))
    ids = {n["id"] for n in cat["nodes"]}
    assert {"C2V_Composition", "C2V_CodeLayer", "C2V_TextLayer", "C2V_Sequence", "C2V_RenderComposition"} <= ids
    assert all(n["purpose"] and n["snippet"]["class_type"] == n["id"] for n in cat["nodes"])
    p = cat["presets"]
    assert "fade" in p["enter_exit"] and "crossfade" in p["transitions"] and "easeOutCubic" in p["easings"]
    assert p["effects"] and p["particles"] and p["effect_stacks"] and p["fonts"]

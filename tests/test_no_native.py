import json
import os
import subprocess
import sys
from pathlib import Path

from tests.comfy_server import COMFY

ROOT = Path(__file__).resolve().parents[1]

SCRIPT = r"""
import importlib.abc, json, sys
class Block(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path, target=None):
        if name.split(".")[0] in ("skia", "uharfbuzz", "moderngl", "pygfx", "wgpu", "thorvg_python"):
            raise ModuleNotFoundError(f"blocked {name}")
sys.meta_path.insert(0, Block())
sys.path.insert(0, ROOT)
import code2video, code2video.nodes, code2video.render.native
from code2video.render import render_frames
from code2video.render.native import missing
comp = {"v": 1, "kind": "composition", "canvas": {"width": 64, "height": 64, "fps": 30, "duration": 0.5},
        "layers": [{"v": 1, "kind": "background", "params": {"fill": "#ff0000"}}]}
out = {"missing": missing()}
from code2video.nodes.render import native_notes
out["notes"] = native_notes(comp)
from code2video.nodes.three_d_passes import Passes3D
try:
    Passes3D.execute(comp)
except Exception as e:
    out["passes_error"] = str(e)
from code2video import speech
from code2video.nodes import all_nodes
speech.whisper_installed = lambda: False
out["transcribe"] = [n.validate_inputs(model="small") for n in all_nodes() if n.__name__ == "Transcribe"]
r = render_frames(comp, [0.1], backend="chrome")
out["chrome_px"] = r.images[0][32, 32].tolist()
r = render_frames(comp, [0.1])
out["auto_px"] = r.images[0][32, 32].tolist()
out["auto_warn"] = r.warnings
try:
    render_frames(comp, [0.1], backend="native")
except Exception as e:
    out["native_error"] = str(e)
sys.version_info = (3, 10, 12)
out["old_python"] = native_notes(comp)
print(json.dumps(out))
"""


def test_pack_works_without_native_dependencies():
    code = SCRIPT.replace("sys.path.insert(0, ROOT)", f"sys.path.insert(0, {str(ROOT)!r})")
    p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=300, cwd=ROOT,
                       env={**os.environ, "PYTHONPATH": str(COMFY)})
    assert p.returncode == 0, p.stderr[-3000:]
    out = json.loads(p.stdout.strip().splitlines()[-1])
    assert "skia-python" in out["missing"] and "uharfbuzz" in out["missing"]
    assert len(out["notes"]) == 1 and "requirements.txt" in out["notes"][0] and "Chrome" in out["notes"][0]
    assert "Python 3.11" in out["old_python"][0] and "in Chrome" in out["old_python"][0]
    assert "requirements.txt" in out["passes_error"]
    assert len(out["transcribe"]) == 1 and "openai-whisper" in out["transcribe"][0]
    assert out["chrome_px"] == [255, 0, 0] and out["auto_px"] == [255, 0, 0]
    assert any("rendered with Chrome" in w for w in out["auto_warn"])
    assert "skia-python" in out["native_error"] and "requirements.txt" in out["native_error"]

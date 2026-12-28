import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.native_only

SCRIPT = r"""
import json, os, sys
for k in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA") if sys.platform == "win32" else ("PATH",):
    os.environ[k] = EMPTY
sys.path.insert(0, ROOT)
import code2video, code2video.nodes
from code2video.render import render_frames, render_video
from code2video.render.backend import chrome_available
out = {"available": chrome_available()}
shape = {"v": 1, "kind": "shape", "params": {"shape": "rect", "width": 0.5, "height": 0.5, "fill": "#ff0000"}}
comp = {"v": 1, "kind": "composition", "canvas": {"width": 64, "height": 64, "fps": 30, "duration": 0.5,
        "background": "#000000"}, "layers": [shape]}
r = render_frames(comp, [0.1])
out["px"] = r.images[0][32, 32].tolist()
out["warnings"] = r.warnings
v = render_video(comp, OUT)
out["video"] = [v.chrome, v.frames]
code = dict(comp, layers=[{"v": 1, "kind": "code", "params": {"code": "new THREE.Scene()"}}])
for name, kw in (("code_auto", {}), ("chrome", {"backend": "chrome"})):
    try:
        render_frames(code if name == "code_auto" else comp, [0.1], **kw)
    except Exception as e:
        out[name] = str(e)
print(json.dumps(out))
"""


def test_pack_works_without_chrome(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    code = SCRIPT.replace("sys.path.insert(0, ROOT)", f"sys.path.insert(0, {str(ROOT)!r})") \
        .replace("= EMPTY", f"= {str(empty)!r}") \
        .replace("render_video(comp, OUT)", f"render_video(comp, {str(tmp_path / 'out.mp4')!r})")
    p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=600, cwd=ROOT)
    assert p.returncode == 0, p.stderr[-3000:]
    out = json.loads(p.stdout.strip().splitlines()[-1])
    assert out["available"] is False
    assert out["px"] == [255, 0, 0] and not any("Chrome" in w for w in out["warnings"]), out
    assert out["video"][0] == "native" and out["video"][1] == 15, out
    assert "Chrome, which draws them, is not installed" in out["code_auto"] and "code" in out["code_auto"], out
    assert "Chrome not found" in out["chrome"], out

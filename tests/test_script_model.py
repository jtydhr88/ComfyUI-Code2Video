from __future__ import annotations

import hashlib
import json
import os
import struct
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.neutral

SCRIPT = """units("mm")
barrel = revolve([(16,-10),(18,-10),(18,10),(16,10),(16,-10)], segs=64)
lens = revolve([(10*i/8, 3 - (30 - sqrt(900 - (10*i/8)*(10*i/8)))) for i in range(9)] + [(10*(8-i)/8, -3 + (30 - sqrt(900 - (10*(8-i)/8)*(10*(8-i)/8)))) for i in range(9)], segs=64)
  | mat("glass", color=(0.6,0.8,1.0), transmission=0.8)
ring = revolve([(10,0),(16,0),(16,2),(10,2),(10,0)], segs=64) | cut(box(2, 1, 1, at=(13,0,2)) | radial(2)) | move(0,0,10)
pivot("center")
group("lens/optics", ["lens"])
"""


@pytest.fixture
def node(tmp_path, monkeypatch):
    from tests.comfy_server import COMFY
    if str(COMFY) not in sys.path:
        sys.path.insert(0, str(COMFY))
    monkeypatch.setattr("code2video.media._comfy_roots", lambda: {"temp": tmp_path})
    from code2video.nodes import script_model
    return script_model


def gltf(path):
    b = path.read_bytes()
    return json.loads(b[20:20 + struct.unpack_from("<I", b, 12)[0]])


def test_script_builds_a_model_with_named_parts(node, tmp_path):
    o = node.ScriptModel3D.execute(script=SCRIPT, fit=2.0, name="lens",
                                   parts_json='[{"name": "ring", "position": [0, 0.3, 0]}]').result[0]
    p = o["params"]
    assert o["kind"] == "model" and p["src"].startswith("sha256:") and p["fit"] == 2.0 and p["name"] == "lens"
    g = gltf(tmp_path / "code2video" / "media" / p["src"].split(":", 1)[1])
    names = {n.get("name") for n in g["nodes"]}
    assert {"barrel", "lens", "ring", "optics"} <= names
    assert any(m.get("name") == "glass" for m in g["materials"])
    again = node.ScriptModel3D.execute(script=SCRIPT, fit=2.0, name="lens").result[0]["params"]["src"]
    assert again == p["src"], "the same script gives the same GLB"


def test_script_models_have_no_clip_inputs(node):
    ids = [i.id for i in node.ScriptModel3D.define_schema().inputs]
    assert "parts_json" in ids and not [i for i in ids if i.startswith("animation")], ids


def test_script_errors_name_the_line(node):
    with pytest.raises(ValueError, match="line 2"):
        node.ScriptModel3D.execute(script="a = box(1, 1, 1)\nb = cyl(1, 2) | nope(3)")


def test_scripts_cannot_read_files(node):
    with pytest.raises(ValueError, match="3D Script Model"):
        node.build_glb(f'm = load("{node.WASM.as_posix()}")')


def test_engine_has_no_host_access(node):
    assert list(node.sculta_module().imports) == []


def test_exit_after_a_build_prints_nothing(node):
    from tests.comfy_server import COMFY
    code = ("import codecs, sys\n"
            "from code2video.nodes import script_model as m\n"
            "m.build_glb('a = box(1, 1, 1)')\n"
            "codecs.register(lambda name, m=m: None)\n")
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(COMFY), str(Path(__file__).resolve().parents[1])])}
    r = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0 and r.stderr == "", r.stderr


def test_bundled_files_match_the_manifest(node):
    d = node.WASM.parent
    m = json.loads((d / "manifest.json").read_text())
    assert (d / f"sculta-{m['version']}-src.tar.gz").name in m["files"]
    for name, f in m["files"].items():
        assert hashlib.sha256((d / name).read_bytes()).hexdigest() == f["sha256"], name

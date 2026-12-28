from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from code2video.schema.values import param_names_used

API = Path(__file__).resolve().parents[1] / "examples" / "api"
EXAMPLES = sorted(API.rglob("*.json"))
MEDIA = {("C2V_ImageLayer", "src"), ("C2V_VideoLayer", "src"), ("C2V_AudioTrack", "src"), ("C2V_3DPrimitive", "texture_src"), ("C2V_RouteLayer", "map_src")}
NAMED = {"C2V_Group", "C2V_3DPrimitive", "C2V_3DModel", "C2V_3DGroup", "C2V_3DInstances", "C2V_3DEmitter", "C2V_DeviceMockup", "C2V_AudioTrack",
         "C2V_Precomp", "C2V_FormValue", "LoadImage", "LoadVideo", "LoadAudio"}

pytestmark = pytest.mark.neutral


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.relative_to(API).as_posix())
def test_a_template_can_be_changed_from_its_form_and_its_load_nodes(path):
    nodes = json.loads(path.read_text(encoding="utf-8"))
    forms = [n for n in nodes.values() if n["class_type"] == "C2V_CompositionParams"]
    fields = {k: d for n in forms for k, d in json.loads(n["inputs"]["params"]).items()}
    assert fields and all(d.get("label") and d.get("labels", {}).get("zh") for d in fields.values())
    assert all(re.search(r"[\u4e00-\u9fff]", d.get("docs", {}).get("zh", "")) for d in fields.values() if d.get("doc"))
    for of in ([d["label"] for d in fields.values()], [d["labels"]["zh"] for d in fields.values()]):
        assert sorted(of) == sorted(set(of))
    used = {n["inputs"]["name"] for n in nodes.values() if n["class_type"] == "C2V_FormValue"}
    for n in nodes.values():
        if n["class_type"] != "C2V_CompositionParams":
            used |= param_names_used({k: v for k, v in n["inputs"].items() if not isinstance(v, str)})
            for v in n["inputs"].values():
                used |= {k for k in fields if isinstance(v, str) and ("{{%s}}" % k in v or json.dumps({"$param": k}) in v)}
    assert not set(fields) - used
    assert not [(k, i) for k, n in nodes.items() for i, v in n["inputs"].items() if (n["class_type"], i) in MEDIA and isinstance(v, str) and v]
    assert not [k for k, n in nodes.items() if (n["class_type"] in NAMED or n["class_type"].endswith("Layer") and n["class_type"] not in (
        "C2V_AdjustmentLayer", "C2V_RenderLayer")) and not n.get("_meta", {}).get("title")]

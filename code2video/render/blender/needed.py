from __future__ import annotations

from ...findings import Finding
from ...kinds.core_3d_checks import walk_objects
from ...media import plain_ref
from ...schema.timing import spans
from ..native.three_d.passes import mirrored
from .find import find_blender

INSTEAD = "install Blender, or draw it with pygfx or raycast: engine of the 3D Scene, engine_3d of Render Composition"


def blender_findings(comp: dict) -> list[Finding]:
    wanted = []
    for s in spans(comp, on_screen=False, mattes=True):
        if s.layer.get("kind") != "scene3d" or mirrored(s.layer):
            continue
        p, at = s.layer.get("params") or {}, f"layers[{s.path}].params"
        if p.get("engine") == "blender":
            wanted.append((s.start, f"{at}.engine", "engine blender cannot draw this 3D scene", INSTEAD))
        for o, where in walk_objects(p.get("objects")):
            src = str((o.get("params") or {}).get("src") or "")
            if o.get("kind") == "model" and plain_ref(src).lower().endswith(".blend"):
                wanted.append((s.start, f"{at}.{where}.params.src", f"{src!r} cannot be opened", "install Blender, or use the model exported as GLB"))
    if not wanted:
        return []
    try:
        find_blender()
    except FileNotFoundError as e:
        return [Finding("error", t, at, f"{what}: {e}", fix) for t, at, what, fix in wanted]
    return []

from __future__ import annotations

from ...findings import Finding
from ...kinds.core_3d import BLENDER_EXT
from ...kinds.core_3d_checks import walk_objects
from ...media import plain_ref
from ...schema.timing import spans
from ..native.three_d.passes import mirrored
from .find import find_blender

CHANGE = "bake it in Blender and save the file, set engine to blender where only that engine draws it, or leave it as it is"
INSTEAD = "install Blender, or draw it with pygfx or raycast: engine of the 3D Scene, engine_3d of Render Composition"


def standing(src, resolver, engine: str) -> list[str]:
    from .convert import converted
    from .timed_file import opened
    try:
        return opened(str(converted(src, resolver.cache / "blend", resolver)[2])).notes(engine)
    except ValueError as e:
        return [str(e)]


def blender_findings(comp: dict, resolver=None) -> list[Finding]:
    wanted, models = [], []
    for s in spans(comp, on_screen=False, mattes=True):
        if s.layer.get("kind") != "scene3d" or mirrored(s.layer):
            continue
        p, at = s.layer.get("params") or {}, f"layers[{s.path}].params"
        if p.get("engine") == "blender":
            wanted.append((s.start, f"{at}.engine", "engine blender cannot draw this 3D scene", INSTEAD))
        for o, where in walk_objects(p.get("objects")):
            src = str((o.get("params") or {}).get("src") or "")
            if o.get("kind") == "model" and plain_ref(src).lower().endswith(BLENDER_EXT):
                wanted.append((s.start, f"{at}.{where}.params.src", f"{src!r} cannot be opened", "install Blender, or use the model exported as GLB"))
                models.append((s.start, f"{at}.{where}.params.src", src, p.get("engine", "pygfx")))
    if not wanted:
        return []
    try:
        find_blender()
    except FileNotFoundError as e:
        return [Finding("error", t, at, f"{what}: {e}", fix) for t, at, what, fix in wanted]
    if resolver is None:
        return []
    return [Finding("warning", t, at, f"{plain_ref(src)}: {note}", CHANGE) for t, at, src, engine in models if resolver.exists(src)
            for note in standing(resolver.resolve(src), resolver, engine)]

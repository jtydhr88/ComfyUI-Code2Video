from __future__ import annotations

from .schema import registry
from .schema.registry import Param

LAYER_OF = {"C2V_3DScene": "scene3d", "C2V_DeviceMockup": "device", "C2V_MathLayer": "shape", "C2V_SourceCode": "text",
            "C2V_Group": "group", "C2V_Sequence": "sequence", "C2V_Precomp": "precomp",
            **{f"C2V_{k.capitalize()}Layer": k for k in (
                "adjustment", "background", "callout", "captions", "chart", "code", "counter", "cursor", "image", "lottie",
                "particles", "regions", "route", "shader", "shape", "spectrum", "text", "video")}}
OBJECT_OF = {"C2V_3DScriptModel": "model", **{f"C2V_3D{k.capitalize()}": k for k in (
    "camera", "emitter", "group", "instances", "lights", "model", "primitive")}}
EXTRUDED = ("text", "svg")


def _axes(*names: str) -> dict[str, str]:
    return {f"{n}_{a}": f"{n}.{i}" for n in names for i, a in enumerate("xyz")}


PLACED = _axes("position", "rotation", "pivot")
PATHS = {
    "camera": _axes("position", "target"),
    "lights": {
        **{f"{n}_{a}": f"lights.0.{n}.{a}" for n in ("position", "target") for a in "xyz"},
        **{n: f"lights.0.{n}" for n in ("color", "intensity", "range", "outer_cone_angle", "inner_cone_angle", "volume", "ground_color",
                                        "radius")},
        "rect_width": "lights.0.width", "rect_height": "lights.0.height", "fill": "environment.intensity",
        "sky_color": "environment.color", "fill_ground_color": "environment.ground_color"},
    "primitive": {**PLACED, "width": "size.0", "height": "size.1", "depth": "size.2", "extrude_depth": "depth"},
    "instances": {**PLACED, "scale_min": "scale_range.0", "scale_max": "scale_range.1"},
    **{k: PLACED for k in ("emitter", "group", "model")},
}
FONT = {"font_css": "font"}


def paths_of(family: str, kind: str) -> dict[str, str]:
    return FONT if family == "layer" else PATHS.get(kind, {})


def input_path(entry: dict, prop: str) -> str:
    head, dot, rest = prop.partition(".")
    if head != "params" or not dot or rest == "depth" and (entry.get("params") or {}).get("shape") in EXTRUDED:
        return prop
    return f"params.{paths_of('layer' if 'start' in entry else 'object3d', entry['kind']).get(rest, rest)}"


def _drivable(p: Param | None) -> bool:
    return p is not None and p.animatable and p.type not in ("media", "media_list")


def animatable_inputs(node: str, names: list[str]) -> list[str]:
    family, kind = ("layer", LAYER_OF[node]) if node in LAYER_OF else ("object3d", OBJECT_OF.get(node))
    k = kind and registry().get(family, kind)
    if not k:
        return []
    paths = paths_of(family, kind)
    return [n for n in names if _drivable(k.param(paths.get(n, n).split(".")[0]))]

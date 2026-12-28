from __future__ import annotations

import json
import re
from pathlib import Path

from . import blender

READERS = {".blend": blender.read}
PUBLISHERS = {".blend": blender.publish}
ALIKE = 6
NAMES = 40
FENCED = re.compile(r"```(?:json)?\s*\n(.*?)```", re.S)
NUMBER = re.compile(r"\d+")


def read(file: Path, job) -> dict:
    return READERS[file.suffix](file, job)


def publish(file: Path, to: Path, files_before: Path, files: Path, job) -> list[str]:
    return PUBLISHERS[file.suffix](file, to, files_before, files, job)


def _spaces(text: str):
    for block in FENCED.findall(text):
        try:
            found = json.loads(block)
        except ValueError:
            continue
        if isinstance(found, dict):
            yield found.get("regions") if isinstance(found.get("regions"), dict) else found


def space(film, part: str) -> dict:
    for name, paper in sorted((film.read("papers.json") or {}).items()):
        if name.split("/")[0] == "contract" or name.endswith("/contract") and part.startswith(name.removesuffix("contract")):
            for spaces in _spaces((film.folder / "papers" / paper["file"]).read_text(encoding="utf-8")):
                if isinstance(spaces.get(part), dict):
                    return {k: v for k, v in spaces[part].items() if k in ("box", "prefix")} | {"paper": name}
    return {}


def _union(boxes: list) -> list | None:
    boxes = [b for b in boxes if b]
    return [[f(b[k][i] for b in boxes) for i in range(3)] for k, f in ((0, min), (1, max))] if boxes else None


def _short(box: list | None) -> list | None:
    return box and [[round(x, 3) + 0.0 for x in p] for p in box]


def in_scene(box: list | None) -> list | None:
    if not box:
        return None
    (x0, y0, z0), (x1, y1, z1) = box
    return [[x0, z0, -y1], [x1, z1, -y0]]


def _few(names: list[str]) -> list[str]:
    return names if len(names) <= NAMES else [*names[:NAMES], f"and {len(names) - NAMES} more"]


def _rows(objects: list[dict]) -> list[dict]:
    alike: dict[tuple, list[dict]] = {}
    for o in objects:
        alike.setdefault((NUMBER.sub("#", o["name"]), o["type"]), []).append(o)
    out = []
    for (name, _), same in alike.items():
        for group in [same] if len(same) >= ALIKE else [[o] for o in same]:
            many = {"name": name, "count": len(group), "first": group[0]["name"], "last": group[-1]["name"]} if len(group) > 1 else {"name": group[0]["name"]}
            instances = sum(o["instances"] for o in group)
            out.append({**many, "type": group[0]["type"], "box": _short(_union([o["box"] for o in group])), "triangles": sum(o["triangles"] for o in group),
                        **({"instances": instances, "instance_triangles": sum(o["instance_triangles"] for o in group)} if instances else {})})
    return out


def _outside(box: list, room: list) -> bool:
    slack = 1e-3 * max(b - a for a, b in zip(*room))
    return any(box[0][i] < room[0][i] - slack or box[1][i] > room[1][i] + slack for i in range(3))


def _held(objects: list[dict], agreed: dict) -> dict:
    out = {}
    if room := agreed.get("box"):
        if names := [o["name"] for o in objects if o["box"] and _outside(in_scene(o["box"]), room)]:
            out["outside_the_box"] = _few(names)
    if prefix := agreed.get("prefix"):
        if names := [o["name"] for o in objects if not o["name"].startswith(prefix)]:
            out["without_the_prefix"] = _few(names)
    return {"contract": {**agreed, **(out or {"kept": True})}} if room or prefix else {}


def told(found: dict, agreed: dict, fps: float) -> dict:
    drawn = [o for o in found["objects"] if not o["hidden"]]
    whole, instances = _union([o["box"] for o in drawn]), sum(o["instances"] for o in drawn)
    notes = []
    if instances:
        notes.append(f"{instances} instances are drawn by engine blender alone (engine_3d blender of c2v_frames and c2v_render); the other engines and "
                     "c2v_check see the model without them")
    if found["cameras"] or found["lamps"]:
        notes.append("the film uses the cameras and lamps of its 3D Scene, not those of the file")
    if found["needs_python"]:
        notes.append("what is under needs_python does not run when the film is drawn: bake it to keyframes in the script")
    if open_ := [c for c in found["caches"] if not c["baked"]]:
        notes.append("not known as baked: " + ", ".join(sorted({f"{c['kind']} of {c['object']}" for c in open_})) + ". A simulation is drawn as it was baked by the script")
    if found["animation"] and found["animation"]["clips"]:
        notes.append("a C2V_3DModel node plays the clip that its input animation names")
    if found["animation"] and abs(found["fps"] - fps) > 0.01:
        notes.append(f"the file runs at {found['fps']:g} frames a second and the film at {fps:g}")
    if found["missing_files"]:
        notes.append("the file names files that are not there: " + ", ".join(_few(found["missing_files"])))
    return {"box": _short(whole), "box_in_the_film": _short(in_scene(whole)), "axes": "box: z up, as in the script. box_in_the_film: y up, as nodes place things",
            "triangles": sum(o["triangles"] for o in drawn), "instances": instances, "objects": _rows(drawn),
            **({"not_drawn": _few(hidden)} if (hidden := [o["name"] for o in found["objects"] if o["hidden"]]) else {}),
            **_held(drawn, agreed), **{k: _few(found[k]) for k in ("cameras", "lamps", "needs_python") if found[k]},
            **({"animation": {**found["animation"], "clips": _few(found["animation"]["clips"])}} if found["animation"] else {}), **({"caches": found["caches"]} if found["caches"] else {}),
            **({"notes": notes} if notes else {})}

from __future__ import annotations

from fnmatch import fnmatchcase
from pathlib import Path

from ..fonts import known_font
from ..input_paths import paths_of
from ..media import plain_ref
from ..schema.registry import REGISTRY, Param
from ..schema.report import _suggest
from ..schema.validate import fields_of, register_check
from ..schema.values import is_param_ref, looks_like_anim
from .core_3d import GROUPED, LIGHT_TYPES, MODEL_EXT, SURFACES, names

TRANSFORM_3D = ("x", "y", "z", "rotation", "rotation_x", "rotation_y", "scale", "opacity")
IGNORED_ON_3D = ("anchor", "perspective", "depth", "blend", "motion_blur")
STRUCTURED = {"lights": ("lights", "environment", "env_maps"), "camera": ("keys",), "model": ("parts", "markers"), "instances": ("list",)}


def scene_object_kinds() -> list[str]:
    return REGISTRY.names("object3d")


def _check_chain(v, obj, path, _layer):
    kind = REGISTRY.get("object3d", obj.get("kind"))
    chain = obj.get("chain", [])
    if not isinstance(chain, list):
        return v.err(f"{path}.chain", "chain must be a list")
    tr = REGISTRY.get("chain", "transform")
    for i, e in enumerate(chain):
        ep = f"{path}.chain[{i}]"
        if not isinstance(e, dict) or e.get("kind") != "animate":
            v.entry(e, "chain", ep, "object3d", obj)
            if isinstance(e, dict) and e.get("kind") == "transform":
                for k in IGNORED_ON_3D:
                    if k in (e.get("params") or {}):
                        v.warn(f"{ep}.params.{k}", f"{k!r} has no effect on a 3D object.")
            continue
        p = e.get("params") or {}
        prop = p.get("property")
        v._version(e, ep)
        for k in e:
            if k not in ("v", "kind", "id", "params"):
                v.err(f"{ep}.{k}", f"unknown field {k!r} on a chain entry.")
        for k in p:
            if k not in ("property", "value"):
                v.err(f"{ep}.params.{k}", f"unknown param {k!r} for chain kind 'animate'.")
        if "value" not in p:
            v.err(f"{ep}.params.value", "required param 'value' is missing.")
        if not isinstance(prop, str) or not prop:
            v.err(f"{ep}.params.property", "required param 'property' is missing.")
            continue
        if prop.startswith("@"):
            v.err(f"{ep}.params.property", "@<id> paths are not supported on 3D objects.")
            continue
        name = prop[7:] if prop.startswith("params.") else prop[10:] if prop.startswith("transform.") else prop
        head = name.split(".")[0]
        target = None
        if prop.startswith("transform.") or (not prop.startswith("params.") and head in TRANSFORM_3D):
            if head not in TRANSFORM_3D or "." in name:
                v.err(f"{ep}.params.property", f"{prop!r}: 3D transform fields are {', '.join(TRANSFORM_3D)}.")
                continue
            target = tr.param(head)
        elif kind and kind.param(head):
            target = kind.param(head) if "." not in name else None
        else:
            known = [*TRANSFORM_3D, *paths_of("object3d", obj.get("kind")), *(q.name for q in (kind.params if kind else ()))]
            inner = next((s for s in STRUCTURED.get(obj.get("kind"), ()) if head in fields_of(obj["kind"], s)), None)
            if inner:
                at = f"params.{inner}." + ("" if inner == "environment" else "0.") + head
                v.err(f"{ep}.params.property", f"{prop!r} is no property of 3D {obj['kind']}: {head} belongs to an item of its {inner}.",
                      f"write the property as {at}" + ("" if inner == "environment" else f" (0 is the first of the {inner})"))
                continue
            v.err(f"{ep}.params.property", f"unknown property {prop!r} for a 3D {obj.get('kind')}.",
                  _suggest(head, known) + " use a transform field (" + ", ".join(TRANSFORM_3D) + ") or a param of the object: "
                  + ", ".join(q.name for q in (kind.params if kind else ())))
            continue
        v.field_path(str(obj.get("kind")), name, f"{ep}.params.property")
        if target is not None and "value" in p:
            if not target.animatable:
                v.err(f"{ep}.params.property", f"{target.name!r} cannot be animated.")
            else:
                v.value(p["value"], target, f"{ep}.params.value")


def walk_objects(objs, path="objects"):
    for i, o in enumerate(objs if isinstance(objs, list) else []):
        if not isinstance(o, dict):
            continue
        here = f"{path}[{i}]"
        yield o, here
        p = o.get("params") or {}
        if o.get("kind") == "group":
            yield from walk_objects(p.get("objects"), f"{here}.params.objects")
        elif o.get("kind") == "instances":
            yield from walk_objects(p.get("template"), f"{here}.params.template")


def _check_group(v, obj, path, _layer):
    for i, o in enumerate((obj.get("params") or {}).get("objects") or []):
        if isinstance(o, dict) and o.get("kind") not in GROUPED:
            v.err(f"{path}.params.objects[{i}]", f"a 3D group holds {', '.join(GROUPED)}, not {o.get('kind')!r}; put "
                  "cameras and lights in the scene.")


def _check_instances(v, obj, path, _layer):
    t = (obj.get("params") or {}).get("template")
    tp = f"{path}.params.template"
    if not (isinstance(t, list) and len(t) == 1 and isinstance(t[0], dict) and t[0].get("kind") == "primitive"):
        return v.err(tp, "the template of instances is a list of one 3D primitive (OBJECT3D of kind primitive).")
    if t[0].get("chain"):
        v.warn(f"{tp}[0].chain", "the template's chain is ignored; animate the instances object.")


def _items(value, path):
    if looks_like_anim(value):
        for i, k in enumerate((value.get("params") or {}).get("keys") or []):
            if isinstance(k, dict):
                yield from _items(k.get("value"), f"{path}.params.keys[{i}].value")
    elif isinstance(value, dict) and not is_param_ref(value):
        yield value, path
    elif isinstance(value, list):
        for i, x in enumerate(value):
            yield from _items(x, f"{path}[{i}]")


def _check_lamps(v, objs: list, path: str) -> None:
    made = [(o, where, o.get("params") or {}) for o, where in walk_objects(objs)]
    have = [p["name"] for _, _, p in made if isinstance(p.get("name"), str) and p["name"]]
    own = any(o.get("kind") == "model" and plain_ref(str(p.get("src") or "")).lower().endswith(".blend") for o, _, p in made)
    for o, where, p in made:
        for lamp, at in _items(p.get("lights"), f"{path}.{where}.params.lights") if o.get("kind") == "lights" else ():
            far = [k for k in ("caustics", "only") if lamp.get(k)] if lamp.get("type") in ("ambient", "hemisphere") else []
            for k in far:
                v.warn(f"{at}.{k}", f"{k} has no effect on {lamp['type']} light: it comes from everywhere.", "use a lamp with a place or a direction")
            for n in names(lamp.get("only")):
                if not any(fnmatchcase(x, n) for x in have):
                    v.warn(f"{at}.only", f"no 3D object is named {n!r}; the scene has {', '.join(have) or 'no named objects'}.",
                           "give the object a name, or correct it in only")
            missing = [k for k in ("cast_caustics", "receive_caustics") if not any(x.get(k) for _, _, x in made)]
            if lamp.get("caustics") and not far and missing and not own:
                v.warn(f"{at}.caustics", f"the lamp has caustics on and no object has {' or '.join(missing)}: no patch of light is gathered.",
                       "cast_caustics on the glass and receive_caustics on what the light falls on")


def _bodies(o: dict, path: str):
    p = o.get("params") or {}
    if o.get("kind") == "primitive":
        yield p, path
    elif o.get("kind") == "model":
        yield from _items(p.get("parts"), f"{path}.parts")


def _check_times(v, keys: list, path: str, what: str) -> None:
    last = None
    for j, k in enumerate(keys):
        if not isinstance(k, dict) or not isinstance(k.get("t"), (int, float)):
            v.err(f"{path}[{j}]", f"{what} is an object with t (seconds).")
            continue
        if last is not None and k["t"] < last:
            v.err(f"{path}[{j}].t", f"key times must not decrease ({last} then {k['t']}).")
        last = k["t"]
        if "easing" in k:
            v.easing(k["easing"], f"{path}[{j}].easing")


def _check_scene(v, obj, path, _layer):
    params = obj.get("params") or {}
    path = f"{path}.params"
    objs = params.get("objects") or []
    if not isinstance(objs, list):
        return
    cams = [o for o in objs if isinstance(o, dict) and o.get("kind") == "camera"]
    cam = params.get("camera", 0)
    if isinstance(cam, int) and cams and cam >= len(cams):
        v.warn(f"{path}.camera", f"camera {cam} but the scene has {len(cams)} camera(s); the last one is used.")
    _check_lamps(v, objs, path)
    for o, where in walk_objects(objs):
        p = o.get("params") or {}
        op = f"{path}.{where}.params"
        for name in STRUCTURED.get(o.get("kind"), ()):
            for item, at in _items(p.get(name), f"{op}.{name}"):
                for x, xp in [(m, f"{at}.{n}") for n, m in item.items() if isinstance(m, dict)] if name == "markers" else [(item, at)]:
                    v.fields(x, o["kind"], name, xp)
        for x, xp in _bodies(o, op):
            if x.get("surface") not in (None, *SURFACES):
                v.err(f"{xp}.surface", f"surface must be one of {', '.join(SURFACES)}, got {x['surface']!r}.")
            if x.get("displacement") and x.get("surface", "none") == "none":
                v.warn(f"{xp}.displacement", "displacement raises the relief of a surface, and surface is none.", f"set surface to one of {', '.join(SURFACES[1:])}")
        if o.get("kind") == "primitive":
            if p.get("shape") == "text" and not known_font(p.get("font", "Inter"), v.media_exists):
                v.err(f"{op}.font", f"{p['font']!r} is not a bundled font, a font installed on this machine or a font file in the input folder.")
            if p.get("shape") == "text" and not str(p.get("text", "")).strip():
                v.err(f"{op}.text", "shape text needs text.")
            if p.get("shape") == "svg" and not str(p.get("path", "")).strip():
                v.err(f"{op}.path", "shape svg needs an SVG path.")
        if o.get("kind") == "model" and isinstance(p.get("src"), str):
            ext = Path(plain_ref(p["src"]).split(":", 1)[-1]).suffix.lower()
            if ext and ext not in MODEL_EXT:
                v.err(f"{op}.src", f"model files must be {', '.join(MODEL_EXT)}, got {ext!r}.")
        if o.get("kind") == "lights":
            for j, lt in enumerate(p.get("lights") or []):
                if isinstance(lt, dict) and lt.get("type", "directional") not in LIGHT_TYPES:
                    v.err(f"{op}.lights[{j}].type", f"light type must be one of {', '.join(LIGHT_TYPES)}, got "
                          f"{lt.get('type')!r}.")
        if o.get("kind") == "camera" and p.get("projection") != "fisheye":
            fovs = [(p.get("fov"), f"{op}.fov"), *((k.get("fov"), f"{op}.keys[{j}].fov") for j, k in enumerate(p.get("keys") or [])
                                                   if isinstance(k, dict))]
            for f, at in fovs:
                if isinstance(f, (int, float)) and f > 179:
                    v.err(at, f"fov {f:g} is wider than a flat picture can show (179 at most); set projection to fisheye.")
        if o.get("kind") == "camera" and isinstance(p.get("keys"), list):
            _check_times(v, p["keys"], f"{op}.keys", "a camera key")
        if o.get("kind") == "lights" and isinstance(p.get("env_maps"), list):
            _check_times(v, p["env_maps"], f"{op}.env_maps", "a map of env_maps")
            for j, k in enumerate(p["env_maps"]):
                if isinstance(k, dict):
                    v.value(k.get("src"), Param("src", "media", animatable=False), f"{op}.env_maps[{j}].src")


for _k in ("model", "primitive", "camera", "lights", "group", "instances", "emitter"):
    register_check("object3d", _k, _check_chain)

register_check("object3d", "group", _check_group)
register_check("object3d", "instances", _check_instances)
register_check("layer", "scene3d", _check_scene)

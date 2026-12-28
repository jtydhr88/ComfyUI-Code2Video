from __future__ import annotations

import re
from typing import Any, Callable

from .constants import NEVER, PARAM_VALUE_TYPES, SUPPORTED_VERSIONS
from .effects import effect
from .presets import preset_layers, presets
from .registry import REGISTRY, Kind, Param
from .report import Issue, Report, ValidationError, _suggest
from .timing import intrinsic, spans
from .value_checks import _Values, _is_num
from .values import is_param_ref, looks_like_anim, param_names_used

AXES = ("scale_x", "scale_y", "anchor_x", "anchor_y")

ENTRY_KEYS = {
    "layer": {"v", "kind", "id", "name", "params", "start", "duration", "chain", "children"},
    "chain": {"v", "kind", "id", "params"},
    "anim": {"v", "kind", "params"},
    "object3d": {"v", "kind", "id", "name", "params", "chain"},
    "audio": {"v", "kind", "id", "params"},
}
COMP_KEYS = {"v", "kind", "name", "canvas", "params", "layers", "audio", "meta"}
CANVAS_KEYS = {"width", "height", "fps", "duration", "background", "motion_blur"}
MOTION_BLUR_KEYS = {"samples": (1, 64), "shutter": (0, None), "phase": (None, None)}
PARAM_DECL_KEYS = {"type", "default", "label", "labels", "doc", "docs", "min", "max", "step", "options"}
TRANSITION_KEYS = {"preset", "duration", "easing", "params"}
NAME_RE = re.compile(r"^[A-Za-z_][\w.-]*$")
_CHECKS: dict[tuple[str, str], list[Callable]] = {}
_FIELDS: dict[tuple[str, str], tuple] = {}


def register_check(family: str, kind: str, fn: Callable) -> None:
    _CHECKS.setdefault((family, kind), []).append(fn)


def register_fields(kind: str, param: str, names) -> None:
    _FIELDS[(kind, param)] = tuple(names)


def fields_of(kind: str, param: str) -> tuple:
    return _FIELDS.get((kind, param), ())


class _V(_Values):
    def __init__(self, media_exists: Callable[[str], bool] | None):
        self.r = Report()
        self.media_exists = media_exists

    def err(self, path, msg, fix=""):
        self.r.issues.append(Issue("error", path, msg, fix))

    def warn(self, path, msg, fix=""):
        self.r.issues.append(Issue("warning", path, msg, fix))

    def fields(self, obj: dict, kind: str, param: str, path: str) -> None:
        known = _FIELDS[(kind, param)]
        for k in obj:
            if k not in known:
                self.err(f"{path}.{k}", f"unknown field {k!r} in {param}.", _suggest(k, known))

    def field_path(self, kind: str, name: str, path: str) -> None:
        head, *rest = name.split(".")
        k = next((x for x in rest if not x.isdigit()), None)
        known = _FIELDS.get((kind, head))
        if known and k and k not in known:
            self.err(path, f"{head} has no field {k!r}.", _suggest(k, known))

    def composition(self, comp: Any, path: str = "", values: dict | None = None) -> None:
        if not isinstance(comp, dict):
            return self.err(path, "a composition must be an object")
        self._version(comp, path)
        if comp.get("kind") != "composition":
            self.err(path, f"kind must be 'composition', got {comp.get('kind')!r}")
        for k in comp:
            if k not in COMP_KEYS:
                self.err(f"{path}.{k}".lstrip("."), f"unknown field {k!r}.", _suggest(k, COMP_KEYS))
        canvas = comp.get("canvas")
        cp = f"{path}.canvas".lstrip(".")
        if not isinstance(canvas, dict):
            self.err(cp, "canvas is required: {width, height, fps, duration, background}")
            canvas = {}
        for k in canvas:
            if k not in CANVAS_KEYS:
                self.err(f"{cp}.{k}", f"unknown canvas field {k!r}.", _suggest(k, CANVAS_KEYS))
        for k, lo in (("width", 1), ("height", 1)):
            v = canvas.get(k)
            if not (isinstance(v, int) and not isinstance(v, bool) and v >= lo):
                self.err(f"{cp}.{k}", f"{k} must be a positive integer (pixels), got {v!r}")
            elif v % 2 and not path:
                self.warn(f"{cp}.{k}", f"{k} {v} is odd; H.264 needs even sizes, Render Composition will fail.",
                          f"use {v + 1}")
        fps = canvas.get("fps")
        if not (_is_num(fps) and fps > 0):
            self.err(f"{cp}.fps", f"fps must be a number > 0, got {fps!r}")
        dur = canvas.get("duration")
        if not (_is_num(dur) and dur > 0):
            self.err(f"{cp}.duration", f"duration must be seconds > 0, got {dur!r}")
        if "background" in canvas:
            self.value(canvas["background"], Param("background", "color"), f"{cp}.background")
        if "motion_blur" in canvas:
            self.motion_blur(canvas["motion_blur"], f"{cp}.motion_blur")
        decl = comp.get("params") or {}
        if not isinstance(decl, dict):
            self.err(f"{path}.params".lstrip("."), "params must be an object {name: {type, default}}")
            decl = {}
        for name, d in decl.items():
            pp = f"{path}.params.{name}".lstrip(".")
            if not NAME_RE.match(name):
                self.err(pp, f"param name {name!r} must start with a letter or _ and hold only letters, digits, _ . -")
            if not isinstance(d, dict):
                self.err(pp, "a param declaration is {type, default, label?, labels?, doc?, docs?}")
                continue
            for k in d:
                if k not in PARAM_DECL_KEYS:
                    self.err(f"{pp}.{k}", f"unknown field {k!r}.", _suggest(k, PARAM_DECL_KEYS))
            if not isinstance(d.get("label", ""), str):
                self.err(f"{pp}.label", f"label must be text, got {d['label']!r}")
            for key in ("labels", "docs"):
                names = d.get(key, {})
                if not isinstance(names, dict) or not all(isinstance(x, str) for x in names.values()):
                    self.err(f"{pp}.{key}", f"{key} must be {{language: text}}, as {{\"zh\": \"标题\"}}, got {names!r}")
            if d.get("type") not in PARAM_VALUE_TYPES:
                self.err(f"{pp}.type", f"type must be one of {', '.join(PARAM_VALUE_TYPES)}, got {d.get('type')!r}")
            elif "default" in d and d["type"] != "json":
                self.given(d["default"], name, d, f"{pp}.default")
        known = set(decl) | set(values or {})
        layers = comp.get("layers")
        lp = f"{path}.layers".lstrip(".")
        if not isinstance(layers, list):
            self.err(lp, "layers must be a list (first = bottom)")
            layers = []
        for i, lyr in enumerate(layers):
            self.entry(lyr, "layer", f"{lp}[{i}]")
        audio = comp.get("audio", [])
        if not isinstance(audio, list):
            self.err(f"{path}.audio".lstrip("."), "audio must be a list of audio tracks")
            audio = []
        for i, t in enumerate(audio):
            self.entry(t, "audio", f"{path}.audio[{i}]".lstrip("."))
        used = names_used(canvas, layers, audio)
        for name in sorted(used - known):
            self.err(path, f"param {name!r} is used but not declared.",
                     f"declare it in params (Composition Params node) or remove the reference")
        for name, x in values.items() if isinstance(values, dict) else ():
            vp = f"{path.removesuffix('composition')}values.{name}" if path else f"param_values.{name}"
            d = decl.get(name)
            if isinstance(d, dict) and d.get("type") in PARAM_VALUE_TYPES:
                self.given(x, name, d, vp)
            elif not path and name not in decl and name not in used:
                self.err(vp, f"the composition declares no param {name!r}.", _suggest(name, decl) if decl else "")
        for fn in _CHECKS.get(("composition", "composition"), ()):
            fn(self, comp, path, None)
        if not self.r.errors and _is_num(dur):
            self._timing(comp, path, dur)

    def given(self, x, name: str, d: dict, path: str) -> None:
        options = d["options"] if isinstance(d.get("options"), list) else ()
        kind = "enum" if options else {"string": "text"}.get(d["type"], d["type"])
        if kind != "json":
            self.value(x, Param(name, kind, min=d.get("min"), max=d.get("max"), options=options), path)

    def motion_blur(self, mb, path):
        if not isinstance(mb, dict):
            return self.err(path, "motion_blur is {samples, shutter, phase}")
        for k, v in mb.items():
            if k not in MOTION_BLUR_KEYS:
                self.err(f"{path}.{k}", f"unknown motion_blur field {k!r}.", _suggest(k, MOTION_BLUR_KEYS))
                continue
            lo, hi = MOTION_BLUR_KEYS[k]
            self.plain(v, Param(k, "int" if k == "samples" else "number", min=lo, max=hi), f"{path}.{k}")

    def _timing(self, comp, path, dur):
        by_path, out = {}, set()
        for s in spans(comp):
            by_path[s.path] = s
            if s.zero >= NEVER or s.path.rpartition("/")[0] in out:
                out.add(s.path)
                continue
            if s.depth:
                up = by_path[s.path.rpartition("/")[0]]
                if s.start >= up.end > up.start:
                    at = "".join(f".params.composition.layers[{i}]" if by_path["/".join(s.path.split("/")[:n + 1])]
                                 .layer.get("kind") == "precomp" else f".children[{i}]"
                                 for n, i in enumerate(s.path.split("/")[1:]))
                    self.warn(f"{path}.layers[{s.path.split('/')[0]}]{at}".lstrip("."),
                              f"starts at {round(s.zero, 3):g}s (its start counts from its parent's start), after its parent "
                              f"ends ({round(up.end, 3):g}s); it is never seen.")
                continue
            p = f"{path}.layers[{s.path}]".lstrip(".")
            if s.start >= dur:
                self.warn(p, f"starts at {s.start:g}s, after the composition ends ({dur:g}s); it is never seen.")
            elif s.end - s.start < 0.25:
                self.warn(p, f"is on screen for {s.end - s.start:.2f}s only.")

    def _version(self, obj, path):
        v = obj.get("v")
        if v is None:
            self.err(path, "missing version field 'v'.", "add \"v\": 1")
        elif v not in SUPPORTED_VERSIONS:
            self.err(path, f"version {v!r} is not supported (supported: {SUPPORTED_VERSIONS}).")

    def entry(self, obj: Any, family: str, path: str, target: str | None = None, layer: dict | None = None) -> None:
        if not isinstance(obj, dict):
            return self.err(path, f"a {family} entry must be an object {{v, kind, params}}")
        self._version(obj, path)
        name = obj.get("kind")
        kind = REGISTRY.get(family, name) if isinstance(name, str) else None
        if kind is None:
            return self.err(path, f"unknown {family} kind {name!r}.", _suggest(str(name), REGISTRY.names(family)))
        if target and target not in kind.targets:
            return self.err(path, f"{family} kind {name!r} cannot be used on a {target}.")
        for k in obj:
            if k not in ENTRY_KEYS[family]:
                self.err(f"{path}.{k}", f"unknown field {k!r} on a {family}.", _suggest(k, ENTRY_KEYS[family]))
        params = obj.get("params", {})
        if not isinstance(params, dict):
            self.err(f"{path}.params", "params must be an object")
            params = {}
        self.params(kind, params, f"{path}.params")
        for fn in _CHECKS.get((family, name), ()):
            fn(self, obj, path, layer)
        if family == "layer":
            self.layer(obj, kind, path)
        elif family == "chain":
            self.chain_entry(obj, kind, path, layer or {})

    def params(self, kind: Kind, params: dict, path: str) -> None:
        for k, v in params.items():
            p = kind.param(k)
            if p is None:
                if kind.extra.get("open_params"):
                    continue
                self.err(f"{path}.{k}", f"unknown param {k!r} for {kind.family} kind {kind.name!r}.",
                         _suggest(k, [q.name for q in kind.params]))
                continue
            self.value(v, p, f"{path}.{k}")
        for p in kind.params:
            if p.required and params.get(p.name) is None:
                self.err(f"{path}.{p.name}", f"required param {p.name!r} is missing.")

    def layer(self, obj: dict, kind: Kind, path: str) -> None:
        for k in ("start", "duration"):
            v = obj.get(k)
            if v is None:
                continue
            if is_param_ref(v) or looks_like_anim(v):
                self.err(f"{path}.{k}", f"{k} must be a plain number of seconds.")
            elif not _is_num(v) or v < 0 or (k == "duration" and v == 0):
                self.err(f"{path}.{k}", f"{k} must be seconds {'>= 0' if k == 'start' else '> 0'}, got {v!r}")
        chain = obj.get("chain", [])
        if not isinstance(chain, list):
            self.err(f"{path}.chain", "chain must be a list")
            chain = []
        for i, e in enumerate(chain):
            self.entry(e, "chain", f"{path}.chain[{i}]", "layer", obj)
            if isinstance(e, dict) and e.get("kind") == "transform" and "z" in (e.get("params") or {}):
                self.err(f"{path}.chain[{i}].params.z", "z moves 3D objects only.", "scale brings a layer closer")
        kids = obj.get("children")
        if kids is not None and not kind.children:
            self.err(f"{path}.children", f"a {kind.name} layer has no children; use a group.")
        if kind.children:
            if not isinstance(kids, list):
                self.err(f"{path}.children", "children must be a list")
                kids = []
            for i, c in enumerate(kids):
                self.entry(c, "layer", f"{path}.children[{i}]")
        if kind.name == "sequence":
            self.sequence(obj, kids or [], path)
        if kind.name == "precomp":
            inner = (obj.get("params") or {}).get("composition")
            if isinstance(inner, dict):
                vals = (obj.get("params") or {}).get("values") or {}
                self.composition(inner, f"{path}.params.composition", vals)
                decl = inner.get("params") or {}
                for k in vals if isinstance(vals, dict) else []:
                    if k not in decl:
                        self.err(f"{path}.params.values.{k}", f"the nested composition declares no param {k!r}.",
                                 _suggest(k, decl) if decl else "")

    def sequence(self, obj, kids, path):
        for i, c in enumerate(kids):
            if isinstance(c, dict) and intrinsic(c) is None:
                self.err(f"{path}.children[{i}]", "a sequence child needs a duration.")
            if isinstance(c, dict) and c.get("start"):
                self.warn(f"{path}.children[{i}].start", "start is ignored inside a sequence.")
        trs = (obj.get("params") or {}).get("transitions") or []
        if isinstance(trs, list) and len(trs) > max(len(kids) - 1, 0):
            self.warn(f"{path}.params.transitions", f"{len(trs)} transitions for {len(kids)} children; extra ones "
                      "are ignored.")

    def chain_entry(self, obj, kind, path, layer):
        params = obj.get("params") or {}
        lk = layer.get("kind")
        if kind.name in ("enter", "exit"):
            only = preset_layers(params.get("preset", "fade"))
            if only and lk not in only:
                self.warn(f"{path}.params.preset", f"preset {params.get('preset')!r} only acts on {', '.join(only)} "
                          f"layers, not on {lk!r}.")
        if kind.name == "animate":
            self.animate(params, path, layer)

    def animate(self, params, path, layer):
        prop = params.get("property")
        if not isinstance(prop, str) or not prop:
            return
        lkind = REGISTRY.get("layer", layer.get("kind", "")) if isinstance(layer.get("kind"), str) else None
        head, _, rest = prop.partition(".")
        target: Param | None = None
        tr = REGISTRY.get("chain", "transform")
        if head == "params":
            pname = rest.split(".")[0]
            if lkind and not lkind.param(pname):
                return self.err(f"{path}.params.property", f"layer kind {lkind.name!r} has no param {pname!r}.",
                                _suggest(pname, [q.name for q in lkind.params]))
            if lkind and "." not in rest:
                target = lkind.param(pname)
        elif head.startswith("@"):
            e = next((e for e in layer.get("chain") or [] if isinstance(e, dict) and e.get("id") == head[1:]), None)
            if e is None:
                return self.err(f"{path}.params.property", f"no chain entry with id {head[1:]!r} on this layer.")
            if not rest:
                return self.err(f"{path}.params.property", "name the param after the entry id: @id.param")
            ekind, ep, pname = REGISTRY.get("chain", str(e.get("kind"))), e.get("params") or {}, rest.split(".")[0]
            if ekind:
                known = [q.name for q in ekind.params]
                if ekind.name == "effect":
                    known += (effect(ep.get("name")) or ep.get("shader") or {}).get("params") or {}
                if pname not in known:
                    return self.err(f"{path}.params.property", f"chain entry {head!r} ({ekind.name}) has no param "
                                    f"{pname!r}.", _suggest(pname, known))
                self.field_path(ekind.name, rest, f"{path}.params.property")
        else:
            field_name = rest if head == "transform" else prop
            target = Param(field_name, "number") if field_name in AXES else \
                tr.param(field_name) if field_name != "z" else None
            if target is None:
                names = [*(p.name for p in tr.params if p.animatable and p.name != "z"), *AXES]
                return self.err(f"{path}.params.property", f"unknown property {prop!r}.",
                                _suggest(field_name, names) + " A property is one of "
                                + ", ".join(names) + ", or params. and an input of the layer's node: params.size (@<entry id>.<param> for an entry with an id).")
        if target is not None and target.type in ("media", "media_list"):
            return self.err(f"{path}.params.property", f"{prop} is a media file, it cannot be animated or take a form value.",
                            "Give the layer the file itself, or connect a core Load Image, Load Video or Load Audio node, whose own file "
                            "picker the user changes.")
        if target is not None and "value" in params:
            if not target.animatable and looks_like_anim(params["value"]):
                self.err(f"{path}.params.value", f"{target.name!r} cannot be animated.")
            else:
                self.value(params["value"], target, f"{path}.params.value")

    def transitions(self, v, path):
        if not isinstance(v, list):
            return self.err(path, "transitions must be a list of {preset, duration, easing?}")
        names = presets()["transitions"]
        for i, t in enumerate(v):
            ip = f"{path}[{i}]"
            if not isinstance(t, dict):
                self.err(ip, "a transition is {preset, duration, easing?}")
                continue
            for k in t:
                if k not in TRANSITION_KEYS:
                    self.err(f"{ip}.{k}", f"unknown transition field {k!r}.", _suggest(k, TRANSITION_KEYS))
            if t.get("preset") not in names:
                self.err(f"{ip}.preset", f"unknown transition {t.get('preset')!r}.", _suggest(str(t.get("preset")), names))
            d = t.get("duration", 0)
            if not (_is_num(d) and d >= 0):
                self.err(f"{ip}.duration", f"duration must be seconds >= 0, got {d!r}")
            if "easing" in t:
                self.easing(t["easing"], f"{ip}.easing", allow_auto=True)
            if "params" in t:
                if fns := _CHECKS.get(("transition", "params")):
                    for fn in fns:
                        fn(self, t, ip, None)
                elif t["params"]:
                    self.err(f"{ip}.params", "this transition takes no params.")


def _without_precomp_comps(layer: Any) -> Any:
    if not isinstance(layer, dict):
        return layer
    out = dict(layer)
    if layer.get("kind") == "precomp" and isinstance(layer.get("params"), dict):
        out["params"] = {k: v for k, v in layer["params"].items() if k != "composition"}
    if isinstance(layer.get("children"), list):
        out["children"] = [_without_precomp_comps(c) for c in layer["children"]]
    return out


def names_used(canvas: dict, layers: list, audio: list) -> set:
    return param_names_used({"canvas": canvas, "layers": [_without_precomp_comps(lyr) for lyr in layers], "audio": audio})


def value_problem(value: Any, name: str, decl: dict) -> str:
    v = _V(None)
    if decl.get("type") in PARAM_VALUE_TYPES:
        v.given(value, name, decl, name)
    return "; ".join(f"{i.message}. {i.fix}" if i.fix else i.message for i in v.r.errors)


def validate(comp: Any, *, values: dict | None = None,
             media_exists: Callable[[str], bool] | None = None) -> Report:
    from ..kinds import load_all
    load_all()
    v = _V(media_exists)
    v.composition(comp, "", values)
    return v.r


def validate_layer(layer: Any, *, media_exists: Callable[[str], bool] | None = None) -> Report:
    from ..kinds import load_all
    load_all()
    v = _V(media_exists)
    v.entry(layer, "layer", "layer")
    return v.r


def own_problems(obj: dict, family: str, holder: dict | None = None) -> list[Issue]:
    from ..kinds import load_all
    load_all()
    v, kind = _V(None), REGISTRY.get(family, obj["kind"])
    if holder is not None and not {"start", "children"} & {*holder} and REGISTRY.get("object3d", holder["kind"]):
        v.entry({**holder, "chain": [obj]}, "object3d", "")
        return [i for i in v.r.errors if ".chain[0]" in i.path]
    v.params(kind, obj.get("params") or {}, "params")
    for fn in _CHECKS.get((family, kind.name), ()):
        fn(v, obj, "", holder)
    if family == "chain":
        v.chain_entry(obj, kind, "", holder or {})
    return v.r.errors


def check(comp: Any, **kw) -> Report:
    r = validate(comp, **kw)
    if not r.ok:
        raise ValidationError(r)
    return r


__all__ = ["validate", "validate_layer", "own_problems", "check", "register_check", "register_fields"]

from __future__ import annotations

import difflib
import re
from typing import Any

from PIL import ImageColor

from .constants import EASINGS
from .easing import problem as easing_problem
from .registry import REGISTRY, Param
from .report import _suggest
from .values import is_param_ref, looks_like_anim

GRADIENT_KEYS = {"type", "angle", "cx", "cy", "size", "stops"}
KEY_KEYS = {"t", "value", "easing"}
MEDIA_RE = re.compile(r"^(sha256:[0-9a-f]{64}(\.[A-Za-z0-9]+)?|(input|output|temp):[^\x00]+|file:[^\x00]+|"
                      r"[^\x00]+ \[(input|output|temp)\])$")
COLOR_RE = re.compile(r"^(#([0-9a-fA-F]{3,4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})|(rgba?|hsla?)\([^)]*\)"
                      rf"|(?i:none|transparent|{'|'.join(ImageColor.colormap)}))$")
KEYS_FORM = 'Keyframes in value_json are the text "keys: 0: 0.2; 2: 0.8 easeOutCubic": time: value [easing], separated by ; or a new line'
STRUCTURAL = ("layer", "layers", "composition", "object3d_list", "keys", "transitions")


def _is_num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _named_colour(v) -> str:
    words = re.findall(r"[a-z]+", v.lower()) if isinstance(v, str) else []
    near = difflib.get_close_matches("".join(words), ImageColor.colormap, n=1, cutoff=0.8) or [w for w in words if w in ImageColor.colormap]
    return f"Did you mean {near[0]!r}?" if near else ""


class _Values:
    def value(self, v: Any, p: Param, path: str) -> None:
        if is_param_ref(v):
            return
        if looks_like_anim(v) and p.type not in STRUCTURAL:
            if not p.animatable and p.type != "json":
                return self.err(path, f"{p.name!r} cannot be animated.")
            self.anim(v, p, path)
            return
        if isinstance(v, str) and "{{" in v and p.type not in ("text", "string"):
            return
        self.plain(v, p, path)

    def anim(self, v: dict, p: Param, path: str) -> None:
        self.entry(v, "anim", path)
        kind = REGISTRY.get("anim", v.get("kind"))
        if not kind or kind.name != "keyframes":
            return
        keys = (v.get("params") or {}).get("keys")
        kp = f"{path}.params.keys"
        if not isinstance(keys, list) or not keys:
            return self.err(kp, "keys must be a non-empty list of {t, value, easing}")
        last = None
        for i, k in enumerate(keys):
            ip = f"{kp}[{i}]"
            if not isinstance(k, dict):
                self.err(ip, "a key is {t, value, easing?}")
                continue
            for f in k:
                if f not in KEY_KEYS:
                    self.err(f"{ip}.{f}", f"unknown key field {f!r}.", _suggest(f, KEY_KEYS))
            t = k.get("t")
            if not _is_num(t):
                self.err(f"{ip}.t", f"t must be seconds, got {t!r}")
            elif last is not None and t < last:
                self.err(f"{ip}.t", f"key times must not decrease ({last} then {t}).")
            else:
                last = t
            if "value" not in k:
                self.err(ip, "key has no value")
            elif p.type != "json":
                self.value(k["value"], Param(p.name, p.type, min=p.min, max=p.max, options=p.options,
                                             animatable=p.animatable), f"{ip}.value")
            if "easing" in k:
                self.easing(k["easing"], f"{ip}.easing")

    def easing(self, e, path, allow_auto=False):
        err = easing_problem(e, allow_auto)
        if err:
            self.err(path, err + ".", _suggest(e, EASINGS) if isinstance(e, str) else "")

    def plain(self, v: Any, p: Param, path: str) -> None:
        t = p.type
        bad = lambda what, fix="": self.err(path, f"{p.name!r} must be {what}, got {v!r}", fix or (  # noqa: E731
            KEYS_FORM if path.endswith("params.value") and isinstance(v, (list, dict)) else ""))
        if t in ("number", "int"):
            if not _is_num(v) or (t == "int" and float(v) != int(v)):
                return bad("an integer" if t == "int" else "a number")
            if p.min is not None and v < p.min:
                self.err(path, f"{p.name!r} is {v}, below the minimum {p.min}")
            if p.max is not None and v > p.max:
                self.err(path, f"{p.name!r} is {v}, above the maximum {p.max}")
        elif t == "bool":
            if not isinstance(v, bool):
                bad("true or false")
        elif t in ("string", "text", "path"):
            if not isinstance(v, str):
                bad("a string")
        elif t == "color":
            if not (isinstance(v, str) and (v == "" or COLOR_RE.match(v.strip()))):
                bad("a colour (#rrggbb, #rrggbbaa, rgb(), rgba(), hsl(), a CSS name or none)", _named_colour(v))
        elif t == "fill":
            if isinstance(v, dict):
                self.gradient(v, path)
            else:
                self.plain(v, Param(p.name, "color"), path)
        elif t == "enum":
            if v not in p.options:
                self.err(path, f"{p.name!r} must be one of {', '.join(map(str, p.options))}, got {v!r}",
                         _suggest(str(v), map(str, p.options)))
        elif t == "media":
            if not (isinstance(v, str) and MEDIA_RE.match(v)):
                self.err(path, f"{p.name!r} must be a media reference (input:<path>, output:<path>, temp:<path>, "
                         f"<path> [input], sha256:<hex>.<ext> or file:<absolute path>), got {v!r}",
                         f"for a file in the ComfyUI input folder write 'input:{v}'" if isinstance(v, str) else "")
            elif self.media_exists and not self.media_exists(v):
                self.err(path, f"media {v!r} not found.")
        elif t == "media_list":
            if not isinstance(v, list):
                return bad("a list of media references")
            for i, x in enumerate(v):
                self.value(x, Param(f"{p.name}[{i}]", "media", animatable=False), f"{path}[{i}]")
        elif t == "easing":
            self.easing(v, path, allow_auto=True)
        elif t in ("scale", "vec2", "vec3"):
            n = 2 if t == "scale" else int(t[-1])
            if t == "scale" and _is_num(v):
                return
            if not (isinstance(v, list) and len(v) == n):
                return bad("a number or [x, y]" if t == "scale" else f"a list of {n} numbers")
            for i, x in enumerate(v):
                self.value(x, Param(f"{p.name}[{i}]", "number", animatable=p.animatable), f"{path}[{i}]")
        elif t == "layer":
            self.entry(v, "layer", path)
        elif t == "layers":
            if not isinstance(v, list):
                return bad("a list of layers")
            for i, x in enumerate(v):
                self.entry(x, "layer", f"{path}[{i}]")
        elif t == "object3d_list":
            if not isinstance(v, list):
                return bad("a list of OBJECT3D")
            for i, x in enumerate(v):
                self.entry(x, "object3d", f"{path}[{i}]")
        elif t == "composition":
            if not isinstance(v, dict):
                bad("a composition object")
        elif t == "transitions":
            self.transitions(v, path)
        elif t == "keys":
            if not isinstance(v, list):
                bad("a list of keys")

    def gradient(self, g: dict, path: str) -> None:
        for k in g:
            if k not in GRADIENT_KEYS:
                self.err(f"{path}.{k}", f"unknown gradient field {k!r}.", _suggest(k, GRADIENT_KEYS))
        if g.get("type") not in ("linear", "radial", "conic"):
            self.err(f"{path}.type", f"gradient type must be linear, radial or conic, got {g.get('type')!r}")
        stops = g.get("stops")
        if not isinstance(stops, list) or len(stops) < 2:
            return self.err(f"{path}.stops", "a gradient needs at least 2 stops [[position 0-1, colour], ...]")
        for i, s in enumerate(stops):
            if not (isinstance(s, list) and len(s) == 2):
                self.err(f"{path}.stops[{i}]", "a stop is [position 0-1, colour]")
                continue
            self.value(s[0], Param("position", "number", min=0, max=1), f"{path}.stops[{i}][0]")
            self.value(s[1], Param("colour", "color"), f"{path}.stops[{i}][1]")
        if g.get("size", "farthest-corner") not in ("farthest-corner", "closest-side"):
            self.err(f"{path}.size", "radial size is farthest-corner or closest-side")
        for k in ("angle", "cx", "cy"):
            if k in g:
                self.value(g[k], Param(k, "number"), f"{path}.{k}")

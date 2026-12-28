from __future__ import annotations

from ...schema.presets import presets
from .evaluate import IDENTITY_MOD
from .registry import ChainKind, native_chain
from .values import easing_fn, set_path, set_tr


def clamp01(x: float) -> float:
    return min(1.0, max(0.0, x))


def combine(mod: dict, ch: str, v: float) -> None:
    if ch in ("opacity", "scale"):
        mod[ch] *= v
    elif ch == "reveal":
        mod[ch] = min(mod[ch], v)
    elif ch.startswith("clip"):
        mod[ch] = max(mod[ch], v)
    else:
        mod[ch] += v


def apply_preset(mod: dict, name: str, phase: str, p: float, easing) -> None:
    pr = presets()["enter_exit"].get(name)
    if pr is None:
        raise ValueError(f"unknown enter/exit preset: {name}")
    hidden = pr.get(phase) or pr.get("hidden") or {}
    own = pr.get("easing") if isinstance(pr.get("easing"), str) else (pr.get("easing") or {}).get(phase)
    ez = easing if easing and easing != "auto" else own or presets()["defaults"][phase + "_easing"]
    for ch, spec in hidden.items():
        spec = spec if isinstance(spec, dict) else {"value": spec}
        q = p
        if spec.get("span"):
            a, b = (1 - spec["span"][1], 1 - spec["span"][0]) if phase == "exit" else spec["span"]
            q = clamp01((p - a) / max(b - a, 1e-9))
        k = easing_fn(spec.get("easing") or ez)(q)
        v0 = spec["value"]
        v = v0 + (IDENTITY_MOD[ch] - v0) * k if phase == "enter" else IDENTITY_MOD[ch] + (v0 - IDENTITY_MOD[ch]) * k
        combine(mod, ch, v)


@native_chain("transform", sparse=True, ends=False)
class Transform(ChainKind):
    def apply(self, st, p, ctx, r):
        st.tr.update({a: b for a, b in p.items() if b is not None})


@native_chain("animate", sparse=True, ends=False)
class Animate(ChainKind):
    def pre(self, st, p, ctx, r):
        prop = p["property"]
        if not prop.startswith("@"):
            return False
        ident, _, rest = prop[1:].partition(".")
        target = st.by_id.get(ident)
        if target is None:
            raise ValueError(f"{ctx.node.label()}: animate targets @{ident}, no chain entry has that id")
        set_path(target["params"], rest, p["value"])
        return True

    def apply(self, st, p, ctx, r):
        prop = p["property"]
        if prop.startswith("params."):
            set_path(st.params, prop[7:], p["value"])
        else:
            set_tr(st.tr, prop, p["value"])


@native_chain("enter", ends=False)
class Enter(ChainKind):
    def apply(self, st, p, ctx, r):
        d, tt = p.get("duration") or 0, ctx.t - (p.get("delay") or 0)
        apply_preset(st.mod, p["preset"], "enter", clamp01(tt / d) if d > 0 else (1 if tt >= 0 else 0),
                     p.get("easing"))


@native_chain("exit")
class Exit(ChainKind):
    def apply(self, st, p, ctx, r):
        d = p.get("duration") or 0
        apply_preset(st.mod, p["preset"], "exit", clamp01((ctx.t - (ctx.duration - d)) / d) if d > 0 else 0,
                     p.get("easing"))

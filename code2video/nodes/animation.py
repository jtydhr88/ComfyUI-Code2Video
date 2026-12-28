from __future__ import annotations

import json
import re

from comfy_api.latest import io

from ..input_paths import input_path
from ..render.native.three_d.passes import mirrored
from ..schema import registry
from ..schema.build import append
from ..schema.constants import EASINGS
from ..schema.keyframes import KeyframeSyntaxError, anim, parse_text
from ..schema.value_checks import KEYS_FORM
from ..schema.values import is_anim, is_param_ref, looks_like_anim
from .audio import beat_at
from .common import CAT, AnimValue, Layer, NothingYet, Object3D, chain_in, chain_out, easing_widget, number, param_input, parse_json
from .kindparams import KEYS_PREFIX, NUM, with_keyframes

TARGET = io.MatchType.Template("target", [Layer, Object3D])


def _target(before: str, after: str, tooltip: str) -> tuple:
    return io.MatchType.Input("target", template=TARGET, display_name=before, tooltip=tooltip), io.MatchType.Output(
        TARGET, display_name=after)


class Transform(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        p = lambda n, **k: param_input("chain", "transform", n, optional=True, **k)  # noqa: E731
        target, moved = _target("layer to place", "placed layer", "The layer or 3D object to move, turn or size.")
        return io.Schema(
            node_id="C2V_Transform", display_name="Transform", category=f"{CAT}/Animation",
            description="Places a layer: where it is, how large, turned how far, how see-through. After another Transform, a field "
                        "left at its usual value keeps what the one before set, so one can place the layer and the next turn it.",
            inputs=[target, p("x"), p("y"),
                    number("scale_x", 1.0, "Width of the layer: 1 = as it is, 2 = twice as wide, below 0 = mirrored.", "times"),
                    number("scale_y", 1.0, "Height of the layer: 1 = as it is, 2 = twice as high, below 0 = upside down.", "times"),
                    p("rotation"), p("opacity"), p("blend"),
                    number("anchor_x", 0.5, "The point of the layer that x places and that it turns and grows about: 0 = its left edge, "
                                            "0.5 = its middle, 1 = its right edge.", "box", advanced=True),
                    number("anchor_y", 0.5, "The point of the layer that y places and that it turns and grows about: 0 = its top edge, "
                                            "0.5 = its middle, 1 = its bottom edge.", "box", advanced=True),
                    p("rotation_x", advanced=True), p("rotation_y", advanced=True),
                    p("perspective", advanced=True), p("depth", advanced=True),
                    p("motion_blur")],
            outputs=[moved])

    @classmethod
    def execute(cls, target, scale_x=1.0, scale_y=1.0, anchor_x=0.5, anchor_y=0.5, **kw) -> io.NodeOutput:
        tr = registry().get("chain", "transform")
        params = {k: v for k, v in kw.items() if v != tr.param(k).default}
        if (scale_x, scale_y) != (1.0, 1.0):
            params["scale"] = scale_x if scale_x == scale_y else [scale_x, scale_y]
        if (anchor_x, anchor_y) != (0.5, 0.5):
            params["anchor"] = [anchor_x, anchor_y]
        return io.NodeOutput(append(target, "transform", params))


def _written(text: str):
    text = (text or "").strip()
    try:
        value = with_keyframes(text if text.lower().startswith(KEYS_PREFIX) else parse_json(text, "value_json", None))
    except KeyframeSyntaxError as e:
        raise ValueError(f"value_json: {e}. {KEYS_FORM}") from None
    timed = value if isinstance(value, list) else [value]
    if timed and all(isinstance(k, dict) and not looks_like_anim(k) and (
            {"keys", "keyframes"} & {*k} or "t" in k and {"v", "value"} & {*k} or k and all(re.fullmatch(NUM, str(x)) for x in k)) for k in timed):
        raise ValueError(f"value_json: {json.dumps(value)[:200]} is no value. {KEYS_FORM}")
    return value


class Animate(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        target, moved = _target("layer to animate", "animated layer", "The layer or 3D object that changes over time.")
        return io.Schema(
            node_id="C2V_Animate", display_name="Animate", category=f"{CAT}/Animation",
            description="Changes one thing about a layer over time: its place, size, turn or opacity (x, y, scale, scale_x, scale_y, "
                        "rotation, opacity, anchor_x, anchor_y, ...; on a 3D object x, y, z, scale, rotation, rotation_x, rotation_y, "
                        "opacity), or an input of the node that makes the layer or 3D object, written params.<input>: "
                        "params.stroke_width, params.position_x.",
            inputs=[target,
                    io.String.Input("property", default="opacity", tooltip="What changes: x, y, scale, scale_x, scale_y, rotation, "
                                    "opacity, anchor_x, ... or params. and the name of an input of the layer's node, e.g. "
                                    "params.size for the letter size of a Text Layer."),
                    AnimValue.Input("value", optional=True, tooltip="The changing value, from Keyframes, Oscillator, Spring, Audio "
                                                                    "Feature and the like."),
                    io.String.Input("value_json", default="", optional=True, advanced=True,
                                    tooltip="Used when no value is connected: keyframes written as in Keyframes after the "
                                            "word keys:, e.g. keys: 0: 0.2; 2: 0.8 easeOutCubic (a key without an easing "
                                            "runs linear to the next); or JSON, e.g. 0.5, \"#ff0000\" or "
                                            "{\"$param\": \"size\"} for a value of the form.")],
            outputs=[moved])

    @classmethod
    def execute(cls, target, property, value=None, value_json="") -> io.NodeOutput:
        if value is None:
            value = _written(value_json)
            if value is None:
                raise NothingYet("Animate: connect a value, for example Keyframes")
        params = {"property": input_path(target, property.strip()), "value": value}
        kids = target.get("children") or [{}]
        if params["property"].startswith("params.") and mirrored(kids[0]):
            scene = chain_in(kids[1], "animate", params)
            return io.NodeOutput({**target, "children": [append(kids[0], "animate", params), scene]})
        return io.NodeOutput(chain_in(target, "animate", params))


EASE_OPTIONS = ["linear", *[e for e in EASINGS if e not in ("linear", "step")], "curve"]


def _curve_lut(curve, n: int = 64) -> list[float]:
    try:
        from comfy_api.latest._input.curve_types import CurveInput
        c = CurveInput.from_raw(curve)
        return [round(float(c.interp(i / (n - 1))), 5) for i in range(n)]
    except ImportError:
        pts = sorted((float(x), float(y)) for x, y in (curve.get("points") if isinstance(curve, dict) else curve))
        import numpy as np
        xs, ys = zip(*pts)
        return [round(float(v), 5) for v in np.interp(np.linspace(0, 1, n), xs, ys)]


class Keyframes(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_Keyframes", display_name="Keyframes", category=f"{CAT}/Animation",
            description="A value that changes over time. One key per line: `time: value [easing]`, time in seconds from the layer "
                        "start or in beats of a Beat Grid list, e.g. `0: 0 easeOutCubic` / `1.5: 1`. Values: numbers, "
                        "[x, y], #colours, JSON.",
            inputs=[io.String.Input("keys", default="0: 0\n1: 1", multiline=True, extra_dict={"widgetType": "C2V_KEYFRAMES"},
                                    tooltip="time: value [easing], one per line or separated by ';'. Easing is a "
                                            "preset name, bezier(x1, y1, x2, y2), steps(n) or "
                                            "spring(stiffness, damping, mass)."),
                    io.Combo.Input("easing", options=EASE_OPTIONS, default="easeInOutCubic", optional=True,
                                   extra_dict=easing_widget(),
                                   tooltip="Easing for keys that name none. 'curve' uses the curve below."),
                    io.Curve.Input("curve", optional=True, advanced=True,
                                   tooltip="Easing shape when easing is 'curve': x = time, y = progress, 0-1."),
                    io.String.Input("times", default="", optional=True, advanced=True,
                                    tooltip="A list of seconds, e.g. [0, 0.5, 1]. With time_unit seconds the keys are a pattern "
                                            "repeated at each time, counted from the layer start. With beats: Beat Grid "
                                            "beats, or another list of seconds in the film, and the key times are "
                                            "positions in it."),
                    io.Combo.Input("time_unit", options=["seconds", "beats"], default="seconds", optional=True,
                                   advanced=True,
                                   tooltip="What the key times count. beats: beats of the times list, 0 = its first "
                                           "beat, 4.5 = halfway from beat 4 to beat 5, so one track follows the "
                                           "music's own beats. The keys land on the beats of the film wherever the "
                                           "layer starts, in groups and sequences too.")],
            outputs=[AnimValue.Output("value")])

    @classmethod
    def execute(cls, keys, easing="easeInOutCubic", curve=None, times="", time_unit="seconds") -> io.NodeOutput:
        ease = {"lut": _curve_lut(curve)} if easing == "curve" and curve is not None else (
            "linear" if easing == "curve" else easing)
        try:
            parsed = parse_text(keys, ease)
        except KeyframeSyntaxError as e:
            raise ValueError(f"Keyframes: {e}") from None
        beats = parse_json(times, "times", None)
        if beats is not None:
            beats = sorted_times(beats)
        if time_unit == "beats":
            if not beats or len(beats) < 2:
                raise ValueError("Keyframes: time_unit beats needs a list of at least two times in times (Beat Grid "
                                 "beats)")
            return io.NodeOutput(anim([{**k, "t": round(beat_at(beats, k["t"]), 6)} for k in parsed], clock="film"))
        if beats:
            parsed = repeat_at(parsed, beats)
        return io.NodeOutput(anim(parsed))


def sorted_times(times) -> list[float]:
    if not isinstance(times, list) or not all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in times):
        raise ValueError("Keyframes times: expected a JSON list of seconds, e.g. [0, 0.5, 1.0]")
    return sorted(float(x) for x in times)


def repeat_at(pattern: list[dict], ts: list[float]) -> list[dict]:
    first = pattern[0]["t"]
    out = []
    for i, b in enumerate(ts):
        stop = ts[i + 1] + first if i + 1 < len(ts) else float("inf")
        out.extend({**k, "t": round(b + k["t"], 6)} for k in pattern if b + k["t"] < stop)
    return out


class _EnterExit(io.ComfyNode):
    PHASE = "enter"

    @classmethod
    def define_schema(cls):
        ph = cls.PHASE
        extra = [param_input("chain", ph, "delay", optional=True)] if ph == "enter" else []
        return io.Schema(
            node_id=f"C2V_{ph.capitalize()}", display_name=ph.capitalize(), category=f"{CAT}/Animation",
            description=("Entrance animation at the layer start." if ph == "enter" else
                         "Exit animation that ends when the layer ends.") + " A wipe on a Group sweeps over the box "
                        "of its children.",
            inputs=[Layer.Input("layer", tooltip="The layer it works on."), param_input("chain", ph, "preset"),
                    param_input("chain", ph, "duration", optional=True),
                    io.Combo.Input("easing", options=["auto", *[e for e in EASINGS if e != "step"]], default="auto",
                                   optional=True, tooltip="auto uses the preset's own easing.",
                                   extra_dict=easing_widget()), *extra],
            outputs=[Layer.Output("layer")])

    @classmethod
    def execute(cls, layer, preset, **kw) -> io.NodeOutput:
        return io.NodeOutput(chain_out(layer, cls.PHASE, {"preset": preset, **kw}))


class Enter(_EnterExit):
    PHASE = "enter"


class Exit(_EnterExit):
    PHASE = "exit"


NODES = [Transform, Animate, Keyframes, Enter, Exit]
__all__ = ["NODES", "is_anim", "is_param_ref"]

from __future__ import annotations

from typing import Any

from comfy_api.latest import io

from ..kinds.motion import ORDERS, ranks
from ..schema import easing as easing_mod
from ..schema.build import append
from ..schema.constants import EASINGS
from ..schema.keyframes import KeyframeSyntaxError, parse_text
from ..schema.presets import enter_exit_names
from ..schema.timing import intrinsic
from .common import (CAT, AnimValue, Layer, NothingYet, anim_out, chain_in, chain_out, easing_widget, layer_out, number, ordered, param_input,
                     parse_json, seed_input, timing_inputs)

ANIM = f"{CAT}/Animation"
TIMING = f"{CAT}/Timing"
EASE_NAMES = [e for e in EASINGS if e != "step"]


def _easing(name: str, custom: str = "") -> Any:
    if custom and custom.strip():
        try:
            return easing_mod.parse(custom)
        except ValueError as e:
            raise ValueError(f"easing_custom: {e}") from None
    return name


def _custom_in():
    return io.String.Input("easing_custom", default="", optional=True, advanced=True,
                           tooltip="An easing of your own in place of the one above: a name, bezier(x1, y1, x2, "
                                   "y2), steps(n) or spring(stiffness, damping, mass).")


def times_list(text: str, what: str) -> list[float] | None:
    v = parse_json(text, what, None)
    if v is None:
        return None
    if not isinstance(v, list) or not all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in v):
        raise ValueError(f"{what}: expected a JSON list of seconds, e.g. [0, 0.5, 1.0]")
    return [float(x) for x in v]


def _value(anim, const):
    return anim if anim is not None else const


def _kind_inputs(family, kind, names, optional=()):
    return [param_input(family, kind, n, optional=n in optional) for n in names]


class Oscillator(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_Oscillator", display_name="Oscillator", category=ANIM,
            description="A value that swings or wanders on its own: breathing, floating, wiggling, blinking. Connect it to "
                        "Animate.",
            inputs=_kind_inputs("anim", "oscillator", ["wave", "frequency", "amplitude", "offset", "phase", "seed",
                                                       "octaves"], optional=("phase", "seed", "octaves")),
            outputs=[AnimValue.Output("value")])

    @classmethod
    def execute(cls, **kw) -> io.NodeOutput:
        return io.NodeOutput(anim_out("oscillator", kw))


def _targets(text: str) -> list | None:
    t = (text or "").strip()
    if not t:
        return None
    try:
        keys = parse_text(t)
    except KeyframeSyntaxError as e:
        raise ValueError(f"Spring targets: {e}") from None
    out = []
    for k in keys:
        if not isinstance(k["value"], (int, float)) or isinstance(k["value"], bool):
            raise ValueError(f"Spring targets: value at {k['t']}s must be a number")
        out.append([k["t"], k["value"]])
    return out


class Spring(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_Spring", display_name="Spring", category=ANIM,
            description="A value that springs from 'from' to 'to', swinging past it and settling, as a thing on a spring does. "
                        "Connect it to Animate.",
            inputs=[*_kind_inputs("anim", "spring", ["from", "to", "start", "stiffness", "damping",
                                                     "velocity"], optional=("start", "velocity")),
                    io.String.Input("targets", default="", multiline=True, optional=True,
                                    tooltip="Where the spring heads next, one per line: 'seconds: value'.")],
            outputs=[AnimValue.Output("value")])

    @classmethod
    def execute(cls, targets="", **kw) -> io.NodeOutput:
        tg = _targets(targets)
        return io.NodeOutput(anim_out("spring", {**kw, **({"targets": tg} if tg else {})}))


class ValueMath(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        p = lambda n: param_input("anim", "math", n, optional=True)  # noqa: E731
        return io.Schema(
            node_id="C2V_ValueMath", display_name="Value Math", category=ANIM,
            description="Works with changing values: adds, subtracts or multiplies two, or brings one into another range "
                        "(remap), keeps it between limits (clamp), shifts it in time (delay) or repeats it (loop).",
            inputs=[param_input("anim", "math", "op"),
                    AnimValue.Input("a", optional=True, tooltip="The first value."),
                    number("a_value", 0.0, "The first value when nothing is connected to a."),
                    AnimValue.Input("b", optional=True, tooltip="The second value, for add, subtract and multiply."),
                    number("b_value", 0.0, "The second value when nothing is connected to b."),
                    p("in_min"), p("in_max"), p("out_min"), p("out_max"), p("min"), p("max"), p("delay"), p("period"),
                    p("loop_start")],
            outputs=[AnimValue.Output("value")])

    @classmethod
    def execute(cls, op, a=None, a_value=0.0, b=None, b_value=0.0, **kw) -> io.NodeOutput:
        params = {"op": op, "a": _value(a, a_value), **kw}
        if op in ("add", "subtract", "multiply"):
            params["b"] = _value(b, b_value)
        return io.NodeOutput(anim_out("math", params))


class TextAnimator(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        k = ("split", "preset", "mode", "duration", "stagger", "order", "seed", "delay", "amount")
        return io.Schema(
            node_id="C2V_TextAnimator", display_name="Text Animator", category=ANIM,
            description="Brings a text in, or takes it out, character by character, word by word or line by line: rise, drop, "
                        "fade, scale, blur, rotate, flip, wave, typewriter, scramble or a movement of your own.",
            inputs=[Layer.Input("layer", tooltip="A text layer."),
                    *_kind_inputs("chain", "textAnimator", k, optional=("mode", "order", "seed", "delay", "amount")),
                    io.Combo.Input("easing", options=["auto", *EASE_NAMES], default="auto", optional=True,
                                   tooltip="How each one speeds up and slows down; auto = as the preset does.",
                                   extra_dict=easing_widget("easing_custom")),
                    _custom_in(),
                    io.String.Input("properties", default="", multiline=True, optional=True, advanced=True,
                                    tooltip="Your own movement, on top of the preset: {name: [hidden, shown]}, e.g. "
                                            "{\"dy\": [1, 0], \"rotation_y\": [90, 0]}. Names: opacity, scale, dx, "
                                            "dy, rotation, rotation_x, rotation_y, blur, z, fill_opacity (dx, dy, z "
                                            "and blur count in letter heights); a value may also be keyframes in "
                                            "seconds of each unit."),
                    param_input("chain", "textAnimator", "characters", optional=True, advanced=True),
                    param_input("chain", "textAnimator", "perspective", optional=True, advanced=True),
                    param_input("chain", "textAnimator", "space", optional=True, advanced=True)],
            outputs=[Layer.Output("layer")])

    @classmethod
    def execute(cls, layer, easing="auto", easing_custom="", properties="", **kw) -> io.NodeOutput:
        params = {**kw, "easing": _easing(easing, easing_custom)}
        props = parse_json(properties, "properties", None)
        if props:
            params["properties"] = props
        if not params.get("characters"):
            params.pop("characters", None)
        return io.NodeOutput(chain_out(layer, "textAnimator", params))


class Stagger(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_Stagger", display_name="Stagger", category=TIMING,
            description="Groups layers and offsets their start times one after another (forward, reverse, center "
                        "out, edges in, random), or at the times of a list (e.g. beats); optionally gives each the "
                        "same Enter preset.",
            inputs=[io.Autogrow.Input("layers", template=io.Autogrow.TemplatePrefix(
                        Layer.Input("layer"), prefix="layer", min=1, max=100),
                        tooltip="Layers in stacking order (layer0 at the bottom); order below sets who starts first."),
                    number("interval", 0.15, "Seconds between one layer and the next.", "s", 0.0),
                    io.Combo.Input("order", options=list(ORDERS), default="forward", optional=True,
                                   tooltip="Who starts first: forward the first layer, reverse the last, center the middle ones, edges the "
                                           "outer ones, random any."),
                    seed_input(0, "random order: another number gives another order."),
                    io.Combo.Input("preset", options=["none", *enter_exit_names()], default="none", optional=True,
                                   tooltip="An entrance for every layer, as the Enter node gives; none = they just appear."),
                    number("preset_duration", 0.6, "Seconds that entrance takes.", "s", 0.0),
                    io.Combo.Input("easing", options=["auto", *EASE_NAMES], default="auto", optional=True,
                                   tooltip="How that entrance speeds up and slows down; auto = as it is made.", extra_dict=easing_widget()),
                    io.String.Input("times", default="", optional=True,
                                    tooltip="Start of every layer in seconds, e.g. [0, 0.5, 1.2], such as the beats "
                                            "of a Beat Grid; used in place of interval and order. Layers beyond the "
                                            "list follow one interval after the other."),
                    *timing_inputs()],
            outputs=[Layer.Output("layer")])

    @classmethod
    def execute(cls, layers, interval=0.15, order="forward", seed=0, preset="none", preset_duration=0.6,
                easing="auto", times="", start=0.0, duration=0.0) -> io.NodeOutput:
        kids = ordered(layers)
        tl = times_list(times, "Stagger times")
        rk = ranks(len(kids), order, seed)
        out = []
        for i, c in enumerate(kids):
            if tl:
                off = tl[i] if i < len(tl) else tl[-1] + (i - len(tl) + 1) * interval
            else:
                off = rk[i] * interval
            child = dict(c)
            child["start"] = round(float(c.get("start") or 0.0) + off, 6)
            if preset != "none":
                child = append(child, "enter", {"preset": preset, "duration": preset_duration, "easing": easing})
            out.append(child)
        return io.NodeOutput(layer_out("group", {}, start, duration, children=out))


class TimeRemap(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        k = ("speed", "reverse", "offset", "posterize")
        return io.Schema(
            node_id="C2V_TimeRemap", display_name="Time Remap", category=TIMING,
            description="Plays a layer faster, slower, backwards or along a curve: a video, a Group, a Sequence or a Precomp. "
                        "Transform, Enter and Exit after it keep their own time.",
            inputs=[Layer.Input("layer", tooltip="The layer it works on."), *_kind_inputs("chain", "timeRemap", k, optional=k),
                    AnimValue.Input("curve", optional=True,
                                    tooltip="Which second of the content shows when, e.g. Keyframes '0: 0; 1: 0.5 "
                                            "easeIn; 3: 3', or '0: 1.5' to hold one picture. Used in place of "
                                            "speed, reverse and offset."),
                    io.Boolean.Input("fit_duration", default=True, optional=True,
                                     tooltip="The content plays to its end: the layer's duration is divided by speed, or, with "
                                             "duration given and speed 1, the speed that plays the whole content in "
                                             "duration seconds."),
                    number("duration", 0.0, "How long the layer stays, in seconds; 0 = as before (or as fit_duration "
                           "sets it).", "s", 0.0)],
            outputs=[Layer.Output("layer")])

    @classmethod
    def execute(cls, layer, speed=1.0, reverse=False, offset=0.0, posterize=0.0, curve=None,
                fit_duration=True, duration=0.0) -> io.NodeOutput:
        content = intrinsic(layer)
        if fit_duration and duration > 0 and curve is None and speed == 1:
            if content is not None:
                speed = max(content - (0.0 if reverse else offset), 1e-3) / duration
            elif layer["kind"] == "group":
                i, open_ = next((i, c) for i, c in enumerate(layer["children"]) if intrinsic(c) is None)
                raise ValueError(f"Time Remap: the Group has no length to fit into {duration:g} s, its layers.layer{i} ({open_['kind']}) "
                                 "lasts until the Group ends. Give the Group a duration, the seconds its content is made for")
        params: dict = {"speed": speed}
        if reverse:
            params["reverse"] = True
        if offset:
            params["offset"] = offset
        if posterize > 0:
            params["posterize"] = posterize
        if curve is not None:
            params["curve"] = curve
        out = chain_in(layer, "timeRemap", params)
        if duration > 0:
            out["duration"] = float(duration)
        elif fit_duration and curve is None and speed > 0 and abs(speed - 1) > 1e-9:
            if content is not None:
                out["duration"] = round(max(content - (offset if not reverse else 0.0), 1e-3) / speed, 6)
        return io.NodeOutput(out)


def _points(text: str) -> list:
    v = parse_json(text, "points", [])
    if not isinstance(v, list):
        raise ValueError("points: expected [[x, y], ...]")
    return v


class MotionPath(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_MotionPath", display_name="Motion Path", category=ANIM,
            description="Moves a layer along a drawn path or through points, at an even speed, for as long as it is on screen "
                        "or as progress says.",
            inputs=[Layer.Input("layer", tooltip="The layer it works on."),
                    param_input("chain", "motionPath", "path", optional=True,
                                widget={"widgetType": "C2V_PATH", "pathSpace": "canvas", "pathPoints": "points"}),
                    io.String.Input("points", default="", optional=True,
                                    tooltip="Points to travel through, [[x, y], ...], each from 0 to 1 across the "
                                            "canvas; used in place of path."),
                    *_kind_inputs("chain", "motionPath", ["smooth", "closed"], optional=("smooth", "closed")),
                    AnimValue.Input("progress", optional=True, tooltip="Where on the path the layer is, 0 = start, "
                                                                       "1 = end, e.g. from Keyframes or Spring. "
                                                                       "Empty = it travels the whole path while it "
                                                                       "is on screen."),
                    io.Combo.Input("easing", options=EASE_NAMES, default="linear", optional=True,
                                   tooltip="How the trip speeds up and slows down when progress is empty.",
                                   extra_dict=easing_widget()),
                    *_kind_inputs("chain", "motionPath", ["loop", "auto_orient", "orient_offset"],
                                  optional=("loop", "auto_orient", "orient_offset"))],
            outputs=[Layer.Output("layer")])

    @classmethod
    def execute(cls, layer, path="", points="", progress=None, **kw) -> io.NodeOutput:
        params = {k: v for k, v in kw.items()}
        pts = _points(points)
        if pts:
            params["points"] = pts
        elif path.strip():
            params["path"] = path.strip()
        else:
            raise NothingYet("the layer has no way to travel yet: fill in path or points")
        if progress is not None:
            params["progress"] = progress
        return io.NodeOutput(chain_out(layer, "motionPath", params))


class Camera(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        anim = lambda n, tip: AnimValue.Input(n, optional=True, tooltip=tip)  # noqa: E731
        k = ("x", "y", "zoom", "lens", "rotation", "preset", "amount")
        return io.Schema(
            node_id="C2V_Camera", display_name="Camera", category=ANIM,
            description="A camera over a group of layers: pan (x, y), zoom, lens, roll, a ready-made move (push in, pull out, "
                        "pans, Ken Burns, dolly zoom), shake, and depth by the depth of each layer's Transform.",
            inputs=[Layer.Input("layer", tooltip="What the camera films, normally a Group."),
                    *_kind_inputs("chain", "camera", k, optional=k),
                    io.Combo.Input("preset_easing", options=EASE_NAMES, default="easeInOutSine", optional=True,
                                   tooltip="How the ready-made move speeds up and slows down.",
                                   extra_dict=easing_widget()),
                    anim("x_anim", "A changing x, in place of x."), anim("y_anim", "A changing y, in place of y."),
                    anim("zoom_anim", "A changing zoom, in place of zoom."),
                    anim("lens_anim", "A changing lens, in place of lens."),
                    anim("shake_anim", "A changing shake, in place of shake: a hit that dies away, a rumble "
                                       "that builds."),
                    anim("shake_rotation_anim", "A changing tilt, in place of shake_rotation."),
                    *_kind_inputs("chain", "camera", ["shake", "shake_rotation", "shake_frequency", "seed", "parallax"],
                                  optional=("shake", "shake_rotation", "shake_frequency", "seed", "parallax"))],
            outputs=[Layer.Output("layer")])

    @classmethod
    def execute(cls, layer, preset_easing="easeInOutSine", x_anim=None, y_anim=None, zoom_anim=None,
                lens_anim=None, shake_anim=None, shake_rotation_anim=None, **kw) -> io.NodeOutput:
        params = dict(kw)
        for k, a in (("x", x_anim), ("y", y_anim), ("zoom", zoom_anim), ("lens", lens_anim),
                     ("shake", shake_anim), ("shake_rotation", shake_rotation_anim)):
            if a is not None:
                params[k] = a
        params["preset_easing"] = preset_easing
        return io.NodeOutput(chain_out(layer, "camera", params))


NODES = [Oscillator, Spring, ValueMath, TextAnimator, Stagger, TimeRemap, MotionPath, Camera]
__all__ = ["NODES", "times_list"]

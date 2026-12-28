from __future__ import annotations

import copy
import re

from comfy_api.latest import io

from ..schema.build import entry
from .common import CAT, AnimValue, Layer, layer_out, param_input, timing_inputs
from .kindparams import FontNode, convert, font_inputs, numbers, optional, rows, take_font

CURSOR_OPT = ["easing", "overshoot", "outline", "shadow_color", "press_scale", "press_duration", "ripple", "ripple_color",
              "ripple_size", "ripple_width", "ripple_duration", "trail", "trail_color", "trail_width"]
CURSOR_ADV = {"outline", "shadow_color", "press_scale", "press_duration", "ripple_color", "ripple_width", "ripple_duration",
              "trail_color", "trail_width"}


ANCHOR_RE = re.compile(r"^\s*([-+]?[\d.]+)\s*[:,]\s*@(\d+)\s*$")


def point_anchor(a, what: str) -> dict:
    if not (isinstance(a, dict) and a.get("kind") == "ref"):
        raise ValueError(f"{what}: connect an Anchor node")
    return {**a, "params": {**(a.get("params") or {}), "measure": "point"}}


def waypoints(text: str, anchors: dict | None = None) -> list:
    out, lines, anchors = [], [], anchors or {}
    t = (text or "").strip()
    if not t.startswith("["):
        for line in re.split(r"[\n;]", t):
            m = ANCHOR_RE.match(line)
            if m:
                if int(m.group(2)) not in anchors:
                    raise ValueError(f"path: {line.strip()!r} uses anchor{m.group(2)}, which is not connected")
                out.append([float(m.group(1)), point_anchor(anchors[int(m.group(2))], "path")])
            else:
                lines.append(line)
        text = "\n".join(lines)
    for r in rows(text, "path", 3):
        if isinstance(r, dict):
            out.append(r)
        elif isinstance(r, list) and len(r) >= 3:
            out.append([float(r[0]), float(r[1]), float(r[2])])
        else:
            raise ValueError(f"path: a waypoint is 't: x, y' or [t, x, y], got {r!r}")
    if not out:
        raise ValueError("Cursor Layer: path has no waypoints")
    return sorted(out, key=lambda w: w["t"] if isinstance(w, dict) else w[0])


def clicks(text: str) -> list:
    t = (text or "").strip()
    if not t:
        return []
    if t.startswith("["):
        return rows(t, "clicks", 1)
    return [float(x) for x in numbers(t, "clicks")]


class CursorLayer(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_CursorLayer", display_name="Cursor Layer", category=f"{CAT}/Layers",
            description="A mouse pointer (arrow, hand, I-beam) or touch dot that moves along timed waypoints, sinks "
                        "on clicks and leaves ripples. The layer covers the canvas.",
            inputs=[param_input("layer", "cursor", "style"),
                    io.String.Input("path", multiline=True, default="0: 0.8, 0.85\n1: 0.5, 0.5\n2.5: 0.3, 0.4",
                                    tooltip="Where the pointer goes, one place per line: 'seconds: x, y', with x and y from 0 to 1 "
                                            "across the canvas; 'seconds: @0' goes to what anchor0 points at. A list [{t, x, y, "
                                            "easing}] sets the easing of each move."),
                    io.String.Input("clicks", default="", optional=True,
                                    tooltip="When it clicks, in seconds: 1.2, 3."),
                    param_input("layer", "cursor", "size", optional=True),
                    param_input("layer", "cursor", "color", optional=True),
                    *optional("cursor", CURSOR_OPT, CURSOR_ADV),
                    io.Autogrow.Input("anchors", optional=True, template=io.Autogrow.TemplatePrefix(
                        AnimValue.Input("anchor"), prefix="anchor", min=0, max=100),
                        tooltip="Anchor nodes for lines of path: 'seconds: @0' goes to anchor0."),
                    *timing_inputs()],
            outputs=[Layer.Output("layer")])

    @classmethod
    def execute(cls, style, path, clicks="", anchors=None, start=0.0, duration=0.0, **kw) -> io.NodeOutput:
        anchors = {int(k.removeprefix("anchor")): v for k, v in (anchors or {}).items() if v is not None}
        params = convert("cursor", kw)
        params.update(style=style, path=waypoints(path, anchors), clicks=globals()["clicks"](clicks))
        return io.NodeOutput(layer_out("cursor", params, start, duration))


CALLOUT_OPT = ["subtext", "elbow_offset", "weight", "sub_size", "sub_color", "side", "shoulder", "line_color", "line_width", "dot_size", "dash", "arrow",
               "ring", "region", "radius", "fill", "padding", "zoom", "lens_size", "dim", "dim_color", "shape",
               "text_reveal", "enter_duration", "exit_duration", "easing"]
CALLOUT_ADV = {"weight", "sub_size", "sub_color", "side", "shoulder", "line_width", "dot_size", "dash", "arrow", "ring", "radius", "fill",
               "padding", "dim_color", "shape", "easing"}


class CalloutLayer(FontNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_CalloutLayer", display_name="Callout Layer", category=f"{CAT}/Layers",
            description="A label that points at a spot: line (dot, leader, shoulder, text), bubble, bracket, box, "
                        "spotlight, ring (a thin ring round the target with a thin leader), or a magnifier lens over the "
                        "layer connected to source. Enters dot first, then the line draws, then the text (a plate "
                        "grows with its text); exits backwards at the layer end.",
            inputs=[param_input("layer", "callout", "style"), param_input("layer", "callout", "text"),
                    io.String.Input("target", default="0.45, 0.55",
                                    tooltip="The spot it points at: x, y, each from 0 to 1 across the canvas (0.5, 0.5 is the middle)."),
                    io.String.Input("elbow", default="0.65, 0.35",
                                    tooltip="Where the line bends and the text sits (bubble and lens: their middle): x, y from 0 to 1 "
                                            "across the canvas; with elbow_offset counted from the target."),
                    AnimValue.Input("target_anchor", optional=True,
                                    tooltip="Point at another layer instead, wherever it moves: connect an Anchor (a point of a "
                                            "chart, the end of a drawn line, a layer's middle)."),
                    *font_inputs(), param_input("layer", "callout", "size", optional=True),
                    param_input("layer", "callout", "color", optional=True),
                    *optional("callout", CALLOUT_OPT, CALLOUT_ADV),
                    Layer.Input("source", optional=True,
                                tooltip="lens: the layer it magnifies, usually the one below."),
                    *timing_inputs()],
            outputs=[Layer.Output("layer")])

    @classmethod
    def execute(cls, style, text, target, elbow, start=0.0, duration=0.0, source=None, target_anchor=None,
                **kw) -> io.NodeOutput:
        params = convert("callout", take_font(kw))
        params.update(style=style, text=text, target=numbers(target, "target", 2), elbow=numbers(elbow, "elbow", 2))
        if target_anchor is not None:
            params["target"] = point_anchor(target_anchor, "target_anchor")
        if isinstance(params.get("region"), list) and len(params["region"]) != 2:
            raise ValueError("Callout Layer: region is 'width, height'")
        kids = None
        if source is not None:
            child = copy.deepcopy(source)
            if start > 0:
                child["chain"] = [*child.get("chain", []), entry("timeRemap", {"offset": float(start)})]
            kids = [child]
        return io.NodeOutput(layer_out("callout", params, start, duration, children=kids or []))


NODES = [CursorLayer, CalloutLayer]

from __future__ import annotations

import re

from comfy_api.latest import io

from .common import CAT, AnimValue, Layer, NothingYet, anim_out, chain_out, number, param_input, parse_json
from .kindparams import drive, value_inputs

ID_RE = re.compile(r"^[A-Za-z_][\w-]*$")


class Repeater(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        p = lambda n, **k: param_input("chain", "repeater", n, **k)  # noqa: E731
        return io.Schema(
            node_id="C2V_Repeater", display_name="Repeater", category=f"{CAT}/Animation",
            description="Copies of the layer (any kind, groups too) in a line, a circle or a grid, each a "
                        "step further, turned, larger or smaller, later in time or in another colour than the one before.",
            inputs=[Layer.Input("layer", tooltip="The layer it works on."), p("copies"), p("mode"), p("x"), p("y"), p("rotation"), p("scale"),
                    p("delay"), p("start_opacity", optional=True), p("end_opacity", optional=True),
                    number("center_x", 0.5, "radial: middle of the circle from left to right, 0-1 of the canvas width.", "w"),
                    number("center_y", 0.5, "radial: middle of the circle from top to bottom, 0-1 of the canvas height.", "h"),
                    p("angle", optional=True), p("orient", optional=True), p("columns", optional=True),
                    io.String.Input("vary", default="", multiline=True, optional=True, advanced=True,
                                    tooltip="What differs from copy to copy, as a list: [{\"property\": \"params.fill\", \"from\": "
                                            "\"#ff0000\", \"to\": \"#0000ff\", \"mode\": \"linear\"}]; mode linear goes "
                                            "from the first copy to the last, pingpong there and back, random mixes (with seed)."),
                    p("stack", optional=True), *value_inputs()],
            outputs=[Layer.Output("layer")])

    @classmethod
    def execute(cls, layer, center_x=0.5, center_y=0.5, vary="", values=None, value_params="", **kw) -> io.NodeOutput:
        params = drive(kw, values, value_params, "Repeater")
        if (center_x, center_y) != (0.5, 0.5):
            params["center"] = [center_x, center_y]
        v = parse_json(vary, "vary", None)
        if v:
            params["vary"] = v
        return io.NodeOutput(chain_out(layer, "repeater", params))


class Echo(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        p = lambda n, **k: param_input("chain", "echo", n, **k)  # noqa: E731
        return io.Schema(
            node_id="C2V_Echo", display_name="Echo", category=f"{CAT}/Animation",
            description="Draws the layer again as it was a moment ago (or will be), fainter each time: motion trails and "
                        "echoes.",
            inputs=[Layer.Input("layer", tooltip="The layer it works on."), p("count"), p("time"), p("intensity"), p("decay"),
                    p("blend", optional=True), p("stack", optional=True), *value_inputs()],
            outputs=[Layer.Output("layer")])

    @classmethod
    def execute(cls, layer, values=None, value_params="", **kw) -> io.NodeOutput:
        return io.NodeOutput(chain_out(layer, "echo", drive(kw, values, value_params, "Echo")))


class LayerId(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_LayerId", display_name="Layer ID", category=f"{CAT}/Composition",
            description="Gives a layer a name, so an Anchor can follow it. Every name is used once in a film.",
            inputs=[Layer.Input("layer", tooltip="The layer it works on."), io.String.Input("id", default="layer", tooltip="Letters, digits, _ and -.")],
            outputs=[Layer.Output("layer")])

    @classmethod
    def execute(cls, layer, id) -> io.NodeOutput:
        lid = id.strip()
        if not ID_RE.match(lid):
            raise ValueError(f"Layer ID: {id!r} is not a valid id (a letter or _, then letters, digits, _ or -)")
        return io.NodeOutput({**layer, "id": lid})


class Anchor(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        p = lambda n, **k: param_input("anim", "ref", n, **k)  # noqa: E731
        return io.Schema(
            node_id="C2V_Anchor", display_name="Anchor", category=f"{CAT}/Animation",
            description="A value read from another layer while the film plays: its left or right edge, middle or width, or a "
                        "point of it (the end of a line being drawn, the last letter, a point of a chart, an object in a 3D Scene). Connect it to "
                        "Animate, so a label follows that layer, or to panning and gain of an Audio Track, so its sound does.",
            inputs=[Layer.Input("layer", optional=True,
                                tooltip="The layer to measure (it needs an id: Layer ID). The same layer must be in "
                                        "the composition."),
                    io.String.Input("layer_id", default="", optional=True,
                                    tooltip="Id of the layer to measure, when no layer is connected."),
                    p("measure"), p("anchor", optional=True), p("scale", optional=True), p("offset", optional=True),
                    p("default", optional=True)],
            outputs=[AnimValue.Output("value")])

    @classmethod
    def execute(cls, measure, layer=None, layer_id="", anchor="", **kw) -> io.NodeOutput:
        lid = (layer or {}).get("id") if layer is not None else layer_id.strip()
        if not lid:
            raise NothingYet("Anchor: the layer to follow has no name; put a Layer ID node after it (or write its id into layer_id)")
        params = {"layer": lid, "measure": measure, **kw}
        if anchor.strip():
            params["anchor"] = anchor.strip()
        return io.NodeOutput(anim_out("ref", params))


NODES = [Repeater, Echo, LayerId, Anchor]

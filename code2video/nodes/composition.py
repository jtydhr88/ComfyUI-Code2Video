from __future__ import annotations

import json

from comfy_api.latest import io, ui

from ..media import MediaError, image_size, probe_video
from ..render.prepare import plain_media
from ..schema import NothingYet, ValidationError, validate
from ..schema.build import composition as build_comp
from ..schema.constants import FIT_MODES, PARAM_VALUE_TYPES
from ..schema.timing import content_duration
from .common import (CAT, AudioTrack, Composition, Layer, Params, colour_problem, layer_out, number, ordered, param_input, parse_json, resolver,
                     src_mtime, timing_inputs)

DEFAULT_W, DEFAULT_H, DEFAULT_FPS, DEFAULT_DUR = 1920, 1080, 30.0, 5.0
GROUP_PARAMS = ["layout", "columns", "rows", "gap", "area", "align", "justify", "fill", "reflow"]


def _layers_in(name: str = "layers", min_: int = 1):
    return io.Autogrow.Input(name, template=io.Autogrow.TemplatePrefix(
        Layer.Input("layer", tooltip="A layer. layer0 is at the bottom, each next one is drawn over it."), prefix="layer", min=min_, max=100),
        tooltip="Layers in stacking order: layer0 is at the bottom, each next one is drawn above it.")


def _walk(layers):
    for lyr in layers:
        yield lyr
        yield from _walk(lyr.get("children") or [])


def _first_media(layers):
    r = resolver()
    for lyr in _walk(layers):
        if lyr.get("kind") in ("image", "video"):
            try:
                path = r.resolve(lyr["params"]["src"])
            except (MediaError, KeyError):
                continue
            if lyr["kind"] == "image":
                return image_size(path), None
            info = probe_video(path)
            return (info["width"], info["height"]), info["fps"]
    return None, None


def _even(n: int) -> int:
    return max(2, int(n) + int(n) % 2)


class CompositionNode(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_Composition", display_name="Composition", category=f"{CAT}/Composition",
            description="The canvas: size, frame rate, duration, background, and the layers in stacking order "
                        "(layer0 at the bottom). 0 for width, height, fps or duration means: take it from the "
                        "content.",
            inputs=[io.Int.Input("width", default=DEFAULT_W, min=0, max=8192, step=2,
                                 tooltip="Pixels; 0 = size of the first image or video layer (else 1920)."),
                    io.Int.Input("height", default=DEFAULT_H, min=0, max=8192, step=2,
                                 tooltip="Pixels; 0 = size of the first image or video layer (else 1080)."),
                    number("fps", DEFAULT_FPS, "Pictures a second: 24 as in cinema, 30 or 60 online; 0 = as the first video layer (else 30).",
                           "fps", 0.0, optional=False),
                    number("duration", 0.0, "Length of the film in seconds; 0 = until the last layer with a length of its own ends (else 5).",
                           "s", 0.0),
                    io.String.Input("background", default="#000000", tooltip="Colour behind all layers."),
                    _layers_in(),
                    Params.Input("params", optional=True, tooltip="The form with the words, colours and numbers a user can change, from Composition Params."),
                    io.Autogrow.Input("audio", optional=True, template=io.Autogrow.TemplatePrefix(
                        AudioTrack.Input("track"), prefix="track", min=0, max=100),
                        tooltip="Music, narration and sounds, from Audio Track."),
                    io.String.Input("editor", default="", optional=True, socketless=True,
                                    extra_dict={"widgetType": "C2V_COMPOSITION_EDITOR"},
                                    tooltip="Preview and timeline. Dragging a bar edits the layer nodes' inputs.")],
            outputs=[Composition.Output("composition")])

    @classmethod
    def validate_inputs(cls, background=None) -> bool | str:
        return background is None or colour_problem(background) or True

    @classmethod
    def execute(cls, width, height, fps, duration=0.0, background="#000000", layers=None, params=None,
                audio=None, editor="") -> io.NodeOutput:
        lyrs = ordered(layers)
        if not width or not height or not fps:
            size, vfps = _first_media(lyrs)
            if not width or not height:
                w, h = size or (DEFAULT_W, DEFAULT_H)
                width, height = width or _even(w), height or _even(h)
            fps = fps or vfps or DEFAULT_FPS
        duration = duration or content_duration(lyrs) or DEFAULT_DUR
        comp = build_comp(lyrs, width=width, height=height, fps=round(fps, 3), duration=duration,
                          background=background.strip() or "#000000", params=params or {},
                          audio=ordered(audio) or None)
        return io.NodeOutput(comp)


class Group(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_Group", display_name="Group", category=f"{CAT}/Composition",
            description="Layers handled as one: a Transform, Enter or Exit after the group moves them together. layout sets "
                        "them in a grid, a row, a column or a split screen.",
            inputs=[_layers_in(),
                    number("start", 0.0, "When the group appears, in seconds. The start of its layers counts from here: a layer with start 2 in "
                           "a group with start 3 begins at 5 s.", "s", 0.0),
                    number("duration", 0.0, "How long the group stays, in seconds. 0 = until its last layer ends, or to the end of the film when "
                           "one of its layers has no end of its own.", "s", 0.0),
                    *[param_input("layer", "group", n, optional=True, advanced=n not in ("layout", "columns", "gap")
                                  or None) for n in GROUP_PARAMS]],
            outputs=[Layer.Output("layer")])

    @classmethod
    def execute(cls, layers, start=0.0, duration=0.0, **kw) -> io.NodeOutput:
        if isinstance(kw.get("area"), str):
            kw["area"] = parse_json(kw["area"], "area", None)
            if kw["area"] is None:
                del kw["area"]
        if kw.get("layout", "none") == "none":
            kw = {}
        return io.NodeOutput(layer_out("group", kw, start, duration, children=ordered(layers)))


class Precomp(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_Precomp", display_name="Precomp", category=f"{CAT}/Composition",
            description="Puts a whole composition into another as one layer, as often as needed. Its background colour is not "
                        "drawn.",
            inputs=[Composition.Input("composition", tooltip="The film, from a Composition node."),
                    io.String.Input("values", default="{}", multiline=True, optional=True,
                                    tooltip="Other words, colours or numbers for the form of that composition, e.g. {\"text\": \"Hi\"}."),
                    io.Combo.Input("fit", options=list(FIT_MODES), default="contain", optional=True,
                                   tooltip="How it fits this canvas when the shapes differ: contain shows all of it, cover fills the "
                                           "canvas and cuts the edges off, fill stretches it, none keeps its own size."),
                    *timing_inputs()],
            outputs=[Layer.Output("layer")])

    @classmethod
    def execute(cls, composition, values="{}", fit="contain", start=0.0, duration=0.0) -> io.NodeOutput:
        vals = parse_json(values, "values", {}) or {}
        if not isinstance(vals, dict):
            raise ValueError("Precomp: values must be a JSON object")
        return io.NodeOutput(layer_out("precomp", {"composition": composition, "values": vals, "fit": fit},
                                       start, duration))


PARAMS_EXAMPLE = json.dumps({"text": {"type": "string", "default": "Hello"},
                             "color": {"type": "color", "default": "#7fe9ff"}}, indent=1)


class CompositionParams(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_CompositionParams", display_name="Composition Params", category=f"{CAT}/Composition",
            description="A form for the words, colours and numbers of a film, so they can be changed in one place. Text and "
                        "colour fields of layers take a value as {{name}}, JSON fields as {\"$param\": \"name\"}.",
            inputs=[io.String.Input("params", default=PARAMS_EXAMPLE, multiline=True, extra_dict={"widgetType": "C2V_PARAMS_FORM"},
                                    tooltip="The fields of the form: {name: {type, default, label?, labels?, doc?, docs?, options?, min?, max?, step?}}; label: the "
                                            "name shown to people, labels: the same in other languages, {\"zh\": ...}; doc: its tooltip, docs: the same in other "
                                            "languages; options: the "
                                            "values to choose from; min, max, step: the limits of a number; types: " + ", ".join(PARAM_VALUE_TYPES))],
            outputs=[Params.Output("params")])

    @classmethod
    def execute(cls, params) -> io.NodeOutput:
        decl = parse_json(params, "params", {}) or {}
        probe = build_comp([], width=2, height=2, duration=1, params=decl)
        errors = [i for i in validate(probe).errors if i.path.startswith("params")]
        if errors:
            raise ValueError("\n".join(f"{i.path.removeprefix('params.')}: {i.message}" + (f" {i.fix}" if i.fix else "") for i in errors))
        return io.NodeOutput(decl)


class CompositionToJSON(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_CompositionToJSON", display_name="Composition to JSON", category=f"{CAT}/Composition",
            description="The whole composition as text (JSON), to save it or hand it to another program.",
            inputs=[Composition.Input("composition", tooltip="The film, from a Composition node.")],
            outputs=[io.String.Output("json")], is_output_node=True)

    @classmethod
    def execute(cls, composition) -> io.NodeOutput:
        text = json.dumps(composition, ensure_ascii=False, indent=2)
        return io.NodeOutput(text, ui=ui.PreviewText(text))


class JSONToComposition(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_JSONToComposition", display_name="JSON to Composition", category=f"{CAT}/Composition",
            description="A composition from text (JSON), as Composition to JSON writes it. Mistakes in it are listed.",
            inputs=[io.String.Input("json", multiline=True, default="", tooltip="The composition as JSON text.")],
            outputs=[Composition.Output("composition")])

    @classmethod
    def execute(cls, json) -> io.NodeOutput:
        if not json.strip():
            raise NothingYet("json is empty: paste a composition into it")
        comp = parse_json(json, "json")
        report = validate(comp, media_exists=resolver().exists)
        if not report.ok:
            raise ValidationError(report)
        return io.NodeOutput(plain_media(comp))

    @classmethod
    def fingerprint_inputs(cls, json):
        refs = sorted(set(_media_refs(parse_json_safe(json))))
        return [(r, src_mtime(r)) for r in refs]


def parse_json_safe(text):
    try:
        return json.loads(text)
    except (ValueError, TypeError):
        return None


def _media_refs(v):
    if isinstance(v, dict):
        for k, x in v.items():
            if k == "src" and isinstance(x, str):
                yield x
            else:
                yield from _media_refs(x)
    elif isinstance(v, list):
        for x in v:
            yield from _media_refs(x)


NODES = [CompositionNode, Group, Precomp, CompositionParams, CompositionToJSON, JSONToComposition]

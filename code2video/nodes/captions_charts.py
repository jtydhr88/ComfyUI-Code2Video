from __future__ import annotations

import re

from comfy_api.latest import io

from .. import captions as cap
from .. import chartdata
from .common import BIG, CAT, Layer, NothingYet, layer_out, param_input, timing_inputs
from .kindparams import FontNode, convert, font_inputs, optional, take_font


CAPTION_OPT = ["weight", "pop_scale", "pop_from", "leave", "marker_colors", "uppercase", "max_chars", "max_width", "max_lines", "page_gap", "linger", "margin",
               "align", "line_height", "letter_spacing", "stroke_width", "stroke_color", "shadow_color", "shadow_blur",
               "background", "padding", "radius"]
KEY_WORDS = ["key_words", "key_color", "key_scale"]
CAPTION_ADV = {"pop_scale", "pop_from", "marker_colors", "page_gap", "linger", "line_height", "letter_spacing", "stroke_width", "stroke_color",
               "shadow_color", "shadow_blur", "background", "padding", "radius", "align"}


class CaptionsLayer(FontNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_CaptionsLayer", display_name="Captions Layer", category=f"{CAT}/Layers",
            description="Captions with the spoken word highlighted, from Transcribe or another transcription node, from an SRT or "
                        "WebVTT subtitle file, from word times [{text, start, end}], or from plain text spread over the "
                        "duration. key_words names words to show bigger and in a colour of their own.",
            inputs=[io.String.Input("captions", multiline=True, default="",
                                    tooltip="The words: connect Transcribe, or paste subtitles (SRT, WebVTT) or plain text. Times "
                                            "count from the start of the layer."),
                    *font_inputs(), param_input("layer", "captions", "size"), param_input("layer", "captions", "color"),
                    param_input("layer", "captions", "highlight"), param_input("layer", "captions", "highlight_color"),
                    param_input("layer", "captions", "position"), *optional("captions", CAPTION_OPT, CAPTION_ADV),
                    *timing_inputs(), *optional("captions", KEY_WORDS, ())],
            outputs=[Layer.Output("layer")])

    @classmethod
    def execute(cls, captions, size, color, highlight, highlight_color, position, start=0.0, duration=0.0,
                **kw) -> io.NodeOutput:
        words = cap.parse(captions, duration)
        if not words:
            raise NothingYet("captions is empty: connect Transcribe, or type or paste the words")
        params = convert("captions", take_font(kw))
        params.update(words=words, size=size, color=color, highlight=highlight, highlight_color=highlight_color,
                      position=position)
        if not duration:
            duration = max(w["end"] for w in words) + params.get("linger", 0.4)
        return io.NodeOutput(layer_out("captions", params, start, duration))


CHART_OPT = ["colors", "font_size", "text_color", "axis_color", "grid_color", "axis", "labels", "values", "legend",
             "decimals", "separator", "decimal_mark", "locale", "prefix", "suffix", "entrance_duration", "easing",
             "bar_radius", "bar_gap", "line_width", "dots", "inner_radius", "top_n", "period", "period_position", "highlight",
             "highlight_series", "highlight_at", "highlight_color", "dim_others", "tooltip", "tooltip_fill", "tooltip_color",
             "cells", "cell_gap", "cell_color", "start_angle", "sweep", "track_color"]
CHART_ADV = {"colors", "axis_color", "grid_color", "separator", "decimal_mark", "locale", "easing", "bar_radius", "bar_gap",
             "line_width", "dots", "inner_radius", "period_position", "text_color", "highlight_series", "dim_others",
             "tooltip_fill", "tooltip_color", "cell_gap", "cell_color", "start_angle", "track_color"}


class ChartLayer(FontNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_ChartLayer", display_name="Chart Layer", category=f"{CAT}/Layers",
            description="An animated chart from a table: bar, horizontal bar, line, area, pie, donut, or a bar "
                        "chart race (rows are time steps). Width and height are fractions of the canvas.",
            inputs=[io.String.Input("data", multiline=True, default="label,value\nA,3\nB,5\nC,2",
                                    tooltip="The table, one line per bar or point: the name, then its values, separated by commas; the "
                                            "first line names the columns (for a race: period,name,value). JSON works too: {labels, "
                                            "series}, {label: value}, [{label, a, b}], [[label, value], ...]; or {{name}} for a json "
                                            "field of the form."),
                    param_input("layer", "chart", "chart"), param_input("layer", "chart", "width"),
                    param_input("layer", "chart", "height"), param_input("layer", "chart", "entrance"),
                    *font_inputs(), *optional("chart", CHART_OPT, CHART_ADV),
                    io.String.Input("min", default="", optional=True, advanced=True,
                                    tooltip="Where the value axis starts; empty = 0, or the smallest value when that is lower."),
                    io.String.Input("max", default="", optional=True, advanced=True,
                                    tooltip="Where the value axis ends; empty = fits the values."),
                    io.String.Input("steps", multiline=True, default="", optional=True,
                                    tooltip="New values while the chart is on screen: [{\"at\": 4, \"data\": "
                                            "..., \"duration\": 1.5, \"easing\": \"easeInOutCubic\"}, ...] in time "
                                            "order; at = seconds from the layer start, data = CSV text or JSON as "
                                            "in data. Values move from the data shown before to each step's data "
                                            "(missing marks grow from 0); labels switch halfway; the axis follows "
                                            "unless min / max are set."),
                    *timing_inputs()],
            outputs=[Layer.Output("layer")])

    @classmethod
    def execute(cls, data, chart, width, height, entrance, start=0.0, duration=0.0, min="", max="", steps="",
                **kw) -> io.NodeOutput:
        params = convert("chart", take_font(kw))
        ref = re.fullmatch(r"\{\{\s*([A-Za-z_][\w.-]*)\s*\}\}", data.strip())
        params.update(data={"$param": ref.group(1)} if ref else chartdata.parse(data), chart=chart, width=width,
                      height=height, entrance=entrance)
        if steps.strip():
            params["steps"] = chartdata.parse_steps(steps)
            errs = chartdata.check_steps(params["steps"])
            if errs:
                raise ValueError("Chart Layer: " + "; ".join(errs))
        for name, v in (("min", min), ("max", max)):
            if str(v).strip():
                params[name] = float(v)
        errs = [] if ref else chartdata.check(params["data"])
        if errs:
            raise ValueError("Chart Layer: " + "; ".join(errs))
        return io.NodeOutput(layer_out("chart", params, start, duration))


COUNTER_OPT = ["count_duration", "delay", "easing", "separator", "decimal_mark", "locale", "tabular", "size", "weight",
               "color", "letter_spacing", "shadow_color", "shadow_blur", "style", "digits", "rounding", "roll_time", "card_color", "card_gap", "card_radius",
               "text", "from_text", "characters", "step_time", "stagger"]
COUNTER_ADV = {"easing", "separator", "decimal_mark", "locale", "tabular", "letter_spacing", "shadow_color", "shadow_blur",
               "roll_time", "card_color", "card_gap", "card_radius", "from_text", "characters", "step_time", "stagger"}


class CounterLayer(FontNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_CounterLayer", display_name="Counter Layer", category=f"{CAT}/Layers",
            description="A number counting from one value to another: decimals, thousands separator or locale, "
                        "prefix and suffix, easing, equal-width digits.",
            inputs=[io.Float.Input("from", default=0.0, min=-BIG, max=BIG, step=1, tooltip="Start value."),
                    io.Float.Input("to", default=1000.0, min=-BIG, max=BIG, step=1,
                                   tooltip="End value."),
                    param_input("layer", "counter", "decimals"), param_input("layer", "counter", "prefix"),
                    param_input("layer", "counter", "suffix"), *font_inputs(),
                    *optional("counter", COUNTER_OPT, COUNTER_ADV), *timing_inputs()],
            outputs=[Layer.Output("layer")])

    @classmethod
    def execute(cls, decimals, prefix, suffix, start=0.0, duration=0.0, **kw) -> io.NodeOutput:
        kw["from"], kw["to"] = kw.pop("from"), kw.pop("to")
        params = convert("counter", take_font(kw))
        params.update(decimals=decimals, prefix=prefix, suffix=suffix)
        return io.NodeOutput(layer_out("counter", params, start, duration))


NODES = [CaptionsLayer, ChartLayer, CounterLayer]

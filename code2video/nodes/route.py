from __future__ import annotations

from comfy_api.latest import io

from .. import geodata
from ..input_files import file_widget
from .common import (CAT, Layer, image_ref, layer_out, norm_src, param_input, parse_json, resolver, src_mtime,
                     timing_inputs)
from .kindparams import FontNode, convert, font_inputs, numbers, optional, rows, take_font

ROUTE_OPT = ["width", "height", "fit", "smooth", "draw_start", "draw_duration", "easing", "line_color", "line_width",
             "glow", "dash", "ghost_color", "marker", "marker_size", "marker_color", "orient", "stop_color", "stop_size",
             "font_size", "label_color"]
ROUTE_ADV = {"fit", "easing", "ghost_color", "marker_color", "orient", "stop_color", "stop_size", "font_size",
             "label_color"}


def lonlats(text: str, what: str, labels: bool = False) -> list:
    out = []
    for r in rows(text, what, 2, labels=labels):
        out.append(r if isinstance(r, dict) else [float(r[0]), float(r[1]), *r[2:3]] if labels else
                   [float(r[0]), float(r[1])])
    return out


class RouteLayer(FontNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_RouteLayer", display_name="Route Layer", category=f"{CAT}/Layers",
            description="A route drawn on a map picture of yours, with a marker travelling along it and pins at the stops.",
            inputs=[io.String.Input("points", multiline=True, default="2.35, 48.86\n4.83, 45.76\n5.37, 43.30",
                                    tooltip="The way, one place per line: longitude, latitude."),
                    io.String.Input("bounds", default="-5, 41, 10, 51.5",
                                    tooltip="What the map picture shows, in degrees: west, south, east, north."),
                    param_input("layer", "route", "projection"),
                    io.Image.Input("map", optional=True, tooltip="The map picture the way is drawn on."),
                    io.String.Input("map_src", default="", optional=True,
                                    tooltip="A map picture from ComfyUI's input folder, used when nothing is "
                                            "connected to map.", extra_dict=file_widget("image")),
                    io.String.Input("stops", multiline=True, default="", optional=True,
                                    tooltip="Places marked with a pin, one per line: longitude, latitude, label."),
                    *font_inputs(), *optional("route", ROUTE_OPT, ROUTE_ADV), *timing_inputs()],
            outputs=[Layer.Output("layer")])

    @classmethod
    def execute(cls, points, bounds, projection, map=None, map_src="", stops="", start=0.0, duration=0.0,
                **kw) -> io.NodeOutput:
        params = convert("route", take_font(kw))
        params.update(points=lonlats(points, "points"), bounds=numbers(bounds, "bounds", 4), projection=projection)
        if stops.strip():
            params["stops"] = lonlats(stops, "stops", labels=True)
        if map is not None:
            params["map"] = image_ref(map)
        elif map_src.strip():
            params["map"] = norm_src(map_src)
            resolver().resolve(params["map"])
        return io.NodeOutput(layer_out("route", params, start, duration))

    @classmethod
    def fingerprint_inputs(cls, map=None, map_src="", **kw):
        return None if map is not None or not map_src.strip() else src_mtime(map_src)


REGIONS_OPT = ["width", "height", "fill", "stroke_color", "stroke_width"]
REGIONS_ADV = {"stroke_width"}


class RegionsLayer(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_RegionsLayer", display_name="Regions Layer", category=f"{CAT}/Layers",
            description="Countries or other regions of a map, each in a colour that can change over time: "
                        "territories growing year by year, a map coloured by numbers, countries lit one after another. "
                        "The countries of the world come with it; or give your own GeoJSON or SVG file. With the same "
                        "bounds as a Route Layer the two line up.",
            inputs=[io.String.Input("src", default="", tooltip="Empty = the countries of the world. Or your own map "
                                                               "from ComfyUI's input folder: a GeoJSON or SVG file.",
                                    extra_dict=file_widget("regions")),
                    io.String.Input("bounds", default="-180, -90, 180, 90",
                                    tooltip="Which part of the world is shown, in degrees: west, south, east, north "
                                            "(an SVG shows all of itself)."),
                    param_input("layer", "route", "projection"),
                    io.String.Input("id_key", default="", optional=True,
                                    tooltip="Your own GeoJSON: which of its properties names a region; empty = "
                                            "found by itself."),
                    io.String.Input("steps", multiline=True, default="", optional=True,
                                    tooltip="Colours that change over time: [{\"at\": 2, \"fill\": {\"FRA\": "
                                            "\"#c0392b\"}, \"opacity\": {\"DEU\": 0.3}, \"duration\": 0.5}, ...]; "
                                            "at = seconds after the start of the layer, duration = how long the "
                                            "change takes (0 = at once). A step at 0 with duration 0 sets the first "
                                            "colours."),
                    *optional("regions", REGIONS_OPT, REGIONS_ADV), *timing_inputs(),
                    io.String.Input("countries", default="", optional=True,
                                    tooltip="Which countries to draw, by code (FRA, FR) or English name, separated "
                                            "by commas; empty = all.")],
            outputs=[Layer.Output("layer")])

    @classmethod
    def execute(cls, src, bounds, projection, countries="", id_key="", steps="", start=0.0, duration=0.0,
                **kw) -> io.NodeOutput:
        params = convert("regions", kw)
        if src.strip():
            path = resolver().resolve(norm_src(src))
            shapes, box = geodata.load(path, numbers(bounds, "bounds", 4), projection, id_key.strip())
        else:
            shapes = geodata.countries(numbers(bounds, "bounds", 4), projection,
                                       [c for c in countries.replace("\n", ",").split(",") if c.strip()])
            box = [0.0, 0.0, 1.0, 1.0]
        params.update(shapes=shapes, view_box=box)
        if steps.strip():
            params["steps"] = parse_json(steps, "steps", [])
        if not src.strip():
            known = {s["id"] for s in shapes}
            key = lambda k: k if k in known else geodata.country_id(k)  # noqa: E731
            for st in params.get("steps", []):
                for f in ("fill", "opacity"):
                    if isinstance(st, dict) and isinstance(st.get(f), dict):
                        st[f] = {key(k): v for k, v in st[f].items()}
        ids = {s["id"] for s in shapes}
        errs = geodata.check_steps(params.get("steps", []), ids)
        if errs:
            raise ValueError("Regions Layer: " + "; ".join(errs[:10]))
        return io.NodeOutput(layer_out("regions", params, start, duration))

    @classmethod
    def fingerprint_inputs(cls, src="", **kw):
        return src_mtime(src) if src.strip() else None


NODES = [RouteLayer, RegionsLayer]

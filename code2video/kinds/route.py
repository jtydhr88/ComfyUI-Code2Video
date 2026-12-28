from __future__ import annotations

import math

from ..schema.constants import FIT_MODES
from ..schema.registry import Param as P, register
from ..schema.validate import register_check
from ..schema.values import is_param_ref

PROJECTIONS = ("equirectangular", "mercator")
SANS = '"Inter", sans-serif'


def _merc(lat: float) -> float:
    lat = max(min(lat, 85.05113), -85.05113)
    return math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))


def project(lon: float, lat: float, bounds: list[float], projection: str = "equirectangular") -> tuple[float, float]:
    w, s, e, n = bounds
    x = (lon - w) / (e - w)
    if projection == "mercator":
        y = (_merc(n) - _merc(lat)) / (_merc(n) - _merc(s))
    else:
        y = (n - lat) / (n - s)
    return x, y


register("layer", "route", [
    P("points", "json", None, "Route points [[lon, lat], ...] or [{lon, lat}], in order.", required=True,
      animatable=False),
    P("bounds", "json", None, "[west, south, east, north]: lon / lat of the map box edges (the map image corners).",
      required=True, animatable=False),
    P("projection", "enum", "equirectangular", "How the map picture was drawn: equirectangular (lines of latitude "
      "evenly spaced) or mercator (as most web maps).", options=PROJECTIONS, animatable=False),
    P("map", "media", None, "Map image stretched over the box; unset = only the route is drawn.", animatable=False),
    P("width", "number", 1.0, "Box width, fraction of the canvas width.", min=0, unit="w"),
    P("height", "number", 1.0, "Box height, fraction of the canvas height.", min=0, unit="h"),
    P("fit", "enum", "fill", "How the map picture fits its box: fill stretches it over the box, contain shows all "
      "of it, cover fills the box and cuts the edges off. The route follows the picture.", options=FIT_MODES, animatable=False),
    P("smooth", "bool", True, "Draw a smooth curve through the points instead of straight lines.",
      animatable=False),
    P("progress", "number", None, "Drawn fraction of the route length 0-1 instead of the timed drawing; animate it "
      "for any curve.", min=0, max=1, unit="share"),
    P("draw_start", "number", 0.0, "Seconds after the layer start when drawing starts.", min=0, animatable=False, unit="s"),
    P("draw_duration", "number", 2.0, "Seconds the drawing takes.", min=0, animatable=False, unit="s"),
    P("easing", "easing", "easeInOutCubic", "Drawing easing.", animatable=False),
    P("line_color", "color", "#ffd166", "Route colour."),
    P("line_width", "number", 0.006, "Route width, fraction of the canvas height.", min=0, unit="line"),
    P("glow", "number", 0.0, "Glow round the route, fraction of the canvas height; 0 = none.", min=0, unit="line"),
    P("dash", "number", 0.0, "Dash length, fraction of the canvas height; 0 = solid.", min=0, unit="line"),
    P("ghost_color", "color", "", "The whole route drawn faintly under the progress; empty for none."),
    P("marker", "enum", "arrow", "What travels at the head: none, dot, arrow, plane.",
      options=("none", "dot", "arrow", "plane"), animatable=False),
    P("marker_size", "number", 0.035, "Marker size, fraction of the canvas height.", min=0, unit="h"),
    P("marker_color", "color", "#ffffff", "Marker colour."),
    P("orient", "bool", True, "Turn the marker along the route."),
    P("stops", "json", [], "Stops [{lon, lat, label?}] (or [lon, lat, label?]) shown with a pin as the route reaches "
      "them.", animatable=False),
    P("stop_color", "color", "#ef476f", "Pin colour."),
    P("stop_size", "number", 0.018, "Pin size, fraction of the canvas height.", min=0, unit="h"),
    P("font", "string", SANS, "Label font, a CSS font-family list."),
    P("font_size", "number", 0.028, "Label size, fraction of the canvas height.", min=0, unit="font"),
    P("label_color", "color", "#ffffff", "Label colour."),
], "A route on a map: lon / lat points projected onto the box (equirectangular or Web Mercator, bounds = the image "
   "corners), drawn progressively with a marker at the head and pins at the stops. No tiles, no network.",
    script="kinds/route.js")


def _pairs(v, what, path, vv, labels=False):
    if not isinstance(v, list):
        return vv.err(path, f"{what} must be a list")
    for i, p in enumerate(v):
        if isinstance(p, dict):
            ok = all(isinstance(p.get(k), (int, float)) for k in ("lon", "lat")) and set(p) <= {"lon", "lat", "label"}
        else:
            ok = isinstance(p, list) and len(p) in ((2, 3) if labels else (2,)) and all(
                isinstance(x, (int, float)) for x in p[:2])
        if not ok:
            vv.err(f"{path}[{i}]", f"a {what[:-1]} is [lon, lat{', label' if labels else ''}] or {{lon, lat"
                   f"{', label' if labels else ''}}}")
        else:
            lon, lat = (p["lon"], p["lat"]) if isinstance(p, dict) else p[:2]
            if not (-180 <= lon <= 180 and -90 <= lat <= 90):
                vv.err(f"{path}[{i}]", f"lon must be -180..180 and lat -90..90, got {lon}, {lat}")


def _route_check(v, obj, path, layer) -> None:
    p = obj.get("params") or {}
    pts = p.get("points")
    if pts is not None and not is_param_ref(pts):
        _pairs(pts, "points", f"{path}.params.points", v)
        if isinstance(pts, list) and len(pts) < 2:
            v.err(f"{path}.params.points", "a route needs at least two points")
    if p.get("stops") is not None and not is_param_ref(p["stops"]):
        _pairs(p["stops"], "stops", f"{path}.params.stops", v, labels=True)
    b = p.get("bounds")
    if b is not None and not is_param_ref(b):
        if not (isinstance(b, list) and len(b) == 4 and all(isinstance(x, (int, float)) for x in b)):
            v.err(f"{path}.params.bounds", "bounds must be [west, south, east, north] in degrees")
        elif b[0] >= b[2] or b[1] >= b[3]:
            v.err(f"{path}.params.bounds", f"bounds need west < east and south < north, got {b}")
        elif p.get("projection") == "mercator" and (abs(b[1]) > 85.06 or abs(b[3]) > 85.06):
            v.err(f"{path}.params.bounds", "Web Mercator covers latitudes -85.05..85.05")


register_check("layer", "route", _route_check)

register("layer", "regions", [
    P("shapes", "json", None, "Filled regions [{id, d, name?}]: d is an SVG path in view_box units (GeoJSON loaded by "
      "the Regions Layer node: lon / lat projected to 0-1 of the box with bounds and projection, as Route Layer).",
      required=True, animatable=False),
    P("view_box", "json", [0.0, 0.0, 1.0, 1.0], "[x, y, width, height] of the path coordinates that fills the box.",
      animatable=False),
    P("width", "number", 1.0, "Box width, fraction of the canvas width. The map is cut at the box.", min=0, unit="w"),
    P("height", "number", 1.0, "Box height, fraction of the canvas height. The map is cut at the box.", min=0, unit="h"),
    P("fill", "color", "#3a506b", "Fill of every region before the steps change it; a colour with alpha (#3a506b80) shows what is "
      "below."),
    P("stroke_color", "color", "rgba(255,255,255,0.7)", "Border colour; empty for none."),
    P("stroke_width", "number", 0.0012, "Border width, fraction of the canvas height.", min=0, unit="line"),
    P("steps", "json", [], "Changes over time [{at, fill?: {id: colour}, opacity?: {id: 0-1}, duration?, easing?}] in "
      "order of at (seconds from the layer start): from at, the listed regions go from what they showed to these "
      "values over duration seconds (default 0.5; 0 = a cut) with easing (default easeInOutCubic); the rest keep "
      "theirs.", animatable=False),
], "Filled map regions (the bundled Natural Earth countries through the Regions Layer node, or your own GeoJSON or SVG "
   "paths), each with a fill colour and opacity that change over time: territories, choropleths, one region lit after "
   "another. Anchors region_<id> (the region's box centre) for labels and refs.", script="kinds/regions.js")


def _regions_check(v, obj, path, layer) -> None:
    from .. import geodata
    p = obj.get("params") or {}
    shapes, steps = p.get("shapes"), p.get("steps")
    ids = None
    if shapes is not None and not is_param_ref(shapes):
        for e in geodata.check(shapes)[:20]:
            v.err(f"{path}.params.shapes", e)
        if isinstance(shapes, list):
            ids = {s.get("id") for s in shapes if isinstance(s, dict)}
    if steps is not None and not is_param_ref(steps):
        for e in geodata.check_steps(steps, ids)[:20]:
            v.err(f"{path}.params.steps", e)
    vb = p.get("view_box")
    if vb is not None and not (isinstance(vb, list) and len(vb) == 4 and all(isinstance(x, (int, float)) for x in vb)
                               and vb[2] > 0 and vb[3] > 0):
        v.err(f"{path}.params.view_box", "view_box must be [x, y, width, height] with width and height > 0")


register_check("layer", "regions", _regions_check)

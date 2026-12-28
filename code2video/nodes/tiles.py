from __future__ import annotations

import copy

from comfy_api.latest import io

from ..kinds.motion import ORDERS, hash01, ranks
from ..schema.build import append
from ..schema.constants import EASINGS
from .common import CAT, Layer, layer_out, number, parse_json, seed_input

PROPS = {"dx": 0.0, "dy": 0.0, "rotation": 0.0, "rotation_x": 0.0, "rotation_y": 0.0, "scale": 1.0,
         "opacity": 1.0}
DEFAULT_VARY = '[{"property": "dy", "from": -0.4, "to": 0.4, "mode": "random"}, {"property": "opacity", "from": 0, "to": 0}]'


def _values(vary: list, i: int, n: int, label: str) -> dict:
    out = {}
    for v in vary:
        prop = v.get("property")
        if prop not in PROPS:
            raise ValueError(f"Tile Split {label}: property {prop!r} is not one of {', '.join(PROPS)}")
        f = i / (n - 1) if n > 1 else 0.0
        mode = v.get("mode")
        q = 1 - abs(2 * f - 1) if mode == "pingpong" else hash01(int(v.get("seed") or 0), i) if mode == "random" else f
        out[prop] = float(v["from"]) + (float(v["to"]) - float(v["from"])) * q
    return out


def _at(prop: str, base: float, v: dict) -> float:
    return base + v.get(prop, 0.0) if prop in ("dx", "dy") else v.get(prop, base)


def _track(rest: float, keys: list) -> dict | float:
    ks = [{"t": round(t, 6), "value": v, **({"easing": e} if e else {})} for t, v, e in keys]
    if all(k["value"] == rest for k in ks):
        return rest
    return {"v": 1, "kind": "keyframes", "params": {"keys": ks}}


class TileSplit(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_TileSplit", display_name="Tile Split", category=f"{CAT}/Animation",
            description="Cuts a layer into a grid of tiles that fly in to make the layer, one after another, and "
                        "fly apart again if you want. vary says where each tile comes from.",
            inputs=[Layer.Input("layer", tooltip="The layer to cut, without a position: place the tiles with Transform after."),
                    io.Int.Input("columns", default=6, min=1, max=40, tooltip="Tiles from left to right."),
                    io.Int.Input("rows", default=4, min=1, max=40, tooltip="Tiles from top to bottom."),
                    number("width", 0.0, "Width of the layer, fraction of the canvas width; 0 = the width set on it.", "w", 0.0, optional=False),
                    number("height", 0.0, "Height of the layer, fraction of the canvas height; 0 = the height set on it.", "h", 0.0, optional=False),
                    number("duration", 0.6, "Seconds each tile takes to reach its place.", "s", 0.0, optional=False),
                    number("delay", 0.04, "Seconds between one tile and the next.", "s", 0.0, optional=False),
                    io.Combo.Input("order", options=list(ORDERS), default="random",
                                   tooltip="Which tile goes first: forward from the top left, reverse from the bottom right, center from the "
                                           "middle, edges from the ends, random."),
                    seed_input(0, "random order: another number gives another order.", False),
                    io.Combo.Input("easing", options=list(EASINGS), default="easeOutCubic",
                                   tooltip="How the tiles speed up and slow down on their way in."),
                    io.String.Input("vary", default=DEFAULT_VARY, multiline=True,
                                    tooltip="Where each tile comes from: [{property, from, to, mode, seed}]. "
                                            "property: dx or dy (fractions of the canvas), rotation, rotation_x, "
                                            "rotation_y (degrees), scale, opacity; mode: linear (from the first "
                                            "tile to the last), pingpong or random."),
                    number("gap", 0.0, "Space between the tiles, 0-1 of a tile.", "share", 0.0),
                    number("delay_start", 0.0, "Seconds before the first tile moves.", "s", 0.0),
                    number("exit_at", 0.0, "Seconds after the start when the tiles fly apart again; 0 = they stay.", "s", 0.0),
                    io.String.Input("exit_vary", default="", multiline=True, optional=True,
                                    tooltip="Where each tile goes when it leaves, as vary; empty = the same as vary."),
                    io.Combo.Input("exit_easing", options=list(EASINGS), default="easeInCubic", optional=True,
                                   tooltip="How they speed up and slow down on their way out.")],
            outputs=[Layer.Output("layer")])

    @classmethod
    def execute(cls, layer, columns, rows, width, height, duration, delay, order, seed, easing, vary,
                gap=0.0, delay_start=0.0, exit_at=0.0, exit_vary="", exit_easing="easeInCubic") -> io.NodeOutput:
        p = layer.get("params") or {}
        w, h = width or p.get("width"), height or p.get("height")
        if not isinstance(w, (int, float)) or not isinstance(h, (int, float)) or w <= 0 or h <= 0:
            raise ValueError("Tile Split: set width and height (the layer has no width / height params)")
        enter = parse_json(vary, "vary", []) or []
        leave = parse_json(exit_vary, "exit_vary", []) or enter
        n = columns * rows
        rk = ranks(n, order, seed)
        tiles = []
        for i in range(n):
            c, r = i % columns, i // columns
            ax, ay = (c + 0.5) / columns, (r + 0.5) / rows
            fx, fy = 0.5 + (ax - 0.5) * w, 0.5 + (ay - 0.5) * h
            a = _values(enter, i, n, "vary")
            b = _values(leave, i, n, "exit_vary")
            t0 = delay_start + rk[i] * delay
            t1 = t0 + duration
            tr = {"anchor": [ax, ay]}
            for prop, rest in PROPS.items():
                base = fx if prop == "dx" else fy if prop == "dy" else rest
                keys = [(0.0, _at(prop, base, a), None), (t0, _at(prop, base, a), easing), (t1, base, None)]
                if exit_at > 0:
                    e0 = exit_at + rk[i] * delay
                    keys += [(e0, base, exit_easing), (e0 + duration, _at(prop, base, b), None)]
                val = _track(base, keys)
                if prop in ("dx", "dy") or val != rest:
                    tr["x" if prop == "dx" else "y" if prop == "dy" else prop] = val
            seam = 0.002 if gap == 0 else 0.0
            tile = append(copy.deepcopy(layer), "mask", {"mode": "shape", "shape": "rect", "x": ax, "y": ay,
                                                         "width": (1 - gap) / columns + seam,
                                                         "height": (1 - gap) / rows + seam})
            tiles.append(append(tile, "transform", tr))
        return io.NodeOutput(layer_out("group", {}, 0.0, 0.0, children=tiles))


NODES = [TileSplit]

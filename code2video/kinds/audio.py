from __future__ import annotations

import math

from ..render.prepare import register_preparer
from ..schema.registry import Param as P, register
from ..schema.validate import register_check
from ..schema.values import looks_like_anim

register("layer", "spectrum", [
    P("mode", "enum", "spectrum", "spectrum: bars that move with the sound (connect Audio Bands to levels); "
      "waveform: the whole sound drawn once, with a playhead moving over it (connect the sound to audio).", options=("spectrum", "waveform"), animatable=False),
    P("style", "enum", "bars", "bars from the bottom, mirror (bars grow up and down from the middle), line, or "
      "circle (bars around a ring), or loop (a smooth closed outline round the ring, its radius following the levels, "
      "mirrored left to right; stroked line_width wide).", options=("bars", "mirror", "line", "circle", "loop"),
      animatable=False),
    P("levels", "json", [], "Band levels 0-1, usually the Audio Bands value (one array per frame), or a list of "
      "numbers / ANIM_VALUEs."),
    P("bands", "int", 0, "Number of bars; 0 = one for every band of Audio Bands.", min=0, max=512,
      animatable=False),
    P("smoothing", "number", 0.0, "Evens out the heights of neighbouring bars, 0-1.", min=0, max=1, unit="share"),
    *[P("width", "number", 0.8, "Box width, fraction of the canvas width.", min=0, unit="w"),
      P("height", "number", 0.4, "Box height, fraction of the canvas height.", min=0, unit="h")],
    P("fill", "fill", "#4cc9f0", "Colour of the bars or the line, or a gradient."),
    P("gap", "number", 0.3, "Gap between bars, fraction of a bar slot.", min=0, max=0.95, unit="share"),
    P("rounded", "bool", True, "Round bar caps."),
    P("min_height", "number", 0.02, "Smallest bar, fraction of the box height (so silent bands still show).",
      min=0, max=1, unit="share"),
    P("line_width", "number", 0.006, "Line width for style line, fraction of the canvas height.", min=0, unit="line"),
    P("inner_radius", "number", 0.4, "circle: ring radius, fraction of half the smaller box side.", min=0, max=1, unit="share"),
    P("peak_hold", "number", 0.0, "Seconds a band's peak marker holds before falling; 0 = no markers.", min=0,
      animatable=False, unit="s"),
    P("peak_fall", "number", 1.5, "Peak marker fall after the hold, levels per second.", min=0, animatable=False, unit="freq"),
    P("peak_color", "color", "#ffffff", "Peak marker colour."),
    P("peaks", "json", None, "Peak marker levels per frame; filled in by Python from levels and peak_hold.",
      animatable=False),
    P("waveform", "json", [], "waveform mode: peak amplitudes 0-1, evenly spaced over wave_duration.",
      animatable=False),
    P("wave_start", "number", 0.0, "waveform mode: composition seconds of the first waveform column.",
      animatable=False, unit="s"),
    P("wave_duration", "number", 0.0, "waveform mode: seconds the waveform covers.", min=0, animatable=False, unit="s"),
    P("dim_color", "color", "rgba(255,255,255,0.3)", "waveform: colour of the part that has not played yet."),
    P("playhead_color", "color", "#ffffff", "waveform: colour of the playhead line; empty = no line."),
    P("layer_start", "number", 0.0, "Composition seconds where this layer starts; filled in by Python.",
      animatable=False, unit="s"),
], "Audio bars, line, ring or mirrored bars from per-frame band levels, or the static waveform of a track with a "
   "moving playhead. Drawn on a canvas.", script="kinds/audio.js")


def frame_values(p: dict, fps: float, frames: int):
    vals = p.get("values") or []
    rate, start = float(p.get("rate", 100.0)), float(p.get("start", 0.0))
    rest = p.get("rest")
    if not vals:
        return []
    if abs(rate - fps) < 1e-9 and abs(start) < 1e-12 and len(vals) == frames:
        return vals
    multi = isinstance(vals[0], list)
    bands = len(vals[0]) if multi else 1

    def dist(x, b):
        r = rest[b] if multi and isinstance(rest, list) else rest
        return abs(x - r) if isinstance(r, (int, float)) else x

    out = []
    n_vals = len(vals)
    for n in range(frames):
        a = math.ceil((n / fps - start) * rate - 1e-9)
        b = math.ceil(((n + 1) / fps - start) * rate - 1e-9)
        if b <= 0 or a >= n_vals:
            if rest is not None:
                out.append(rest if not multi else list(rest) if isinstance(rest, list) else [rest] * bands)
            else:
                out.append(vals[0] if b <= 0 else vals[-1])
            continue
        a, b = max(a, 0), min(max(b, a + 1), n_vals)
        if b - a <= 1:
            i = min(max(math.floor((n / fps - start) * rate + 0.5), 0), n_vals - 1) if b - a < 1 else a
            out.append(vals[i])
            continue
        win = vals[a:b]
        if multi:
            out.append([max((w[k] for w in win), key=lambda x: dist(x, k)) for k in range(bands)])
        else:
            out.append(max(win, key=lambda x: dist(x, 0)))
    return out


def _prepare_audio(obj: dict, ctx) -> None:
    p = obj.setdefault("params", {})
    vals = p.get("values") or []
    end = float(p.get("start", 0.0)) + len(vals) / float(p.get("rate", 100.0))
    frames = max(round(ctx.duration * ctx.fps), math.ceil(end * ctx.fps - 1e-9))
    p["values"] = frame_values(p, ctx.fps, frames)
    p["rate"], p["start"] = ctx.fps, 0.0
    p["layer_start"] = float(ctx.span.zero) if ctx.span is not None else 0.0


def peak_track(levels: list, fps: float, hold: float, fall: float) -> list:
    if not levels:
        return []
    multi = isinstance(levels[0], list)
    rows = levels if multi else [[x] for x in levels]
    held = [0.0] * len(rows[0])
    since = [0] * len(rows[0])
    out = []
    hold_f = max(int(round(hold * fps)), 0)
    step = fall / fps
    for row in rows:
        for k, x in enumerate(row):
            if x >= held[k]:
                held[k], since[k] = float(x), 0
            else:
                since[k] += 1
                if since[k] > hold_f:
                    held[k] = max(float(x), held[k] - step)
        out.append([round(h, 5) for h in held] if multi else round(held[0], 5))
    return out


def _prepare_spectrum(lyr: dict, ctx) -> None:
    p = lyr.setdefault("params", {})
    p["layer_start"] = float(ctx.span.zero) if ctx.span is not None else 0.0
    lv = p.get("levels")
    if float(p.get("peak_hold", 0) or 0) > 0 and looks_like_anim(lv) and lv.get("kind") == "audio":
        _prepare_audio(lv, ctx)
        lp = lv["params"]
        p["peaks"] = {"v": 1, "kind": "audio", "params": {
            "values": peak_track(lp["values"], ctx.fps, float(p["peak_hold"]), float(p.get("peak_fall", 1.5))),
            "rate": ctx.fps, "start": 0.0, "layer_start": lp["layer_start"]}}
    elif float(p.get("peak_hold", 0) or 0) > 0:
        ctx.warnings.append(f"layers[{ctx.span.path if ctx.span else '?'}]: peak_hold needs levels from Audio Bands; "
                            "no peak markers drawn")


def _check_spectrum(v, obj, path, _layer) -> None:
    params, path = obj.get("params") or {}, f"{path}.params"
    if params.get("mode") == "waveform":
        if not params.get("waveform"):
            v.err(f"{path}.waveform", "waveform mode needs waveform peaks (Spectrum Layer node with an audio input)")
        if not params.get("wave_duration"):
            v.err(f"{path}.wave_duration", "waveform mode needs wave_duration > 0")
    w = params.get("waveform")
    if w is not None and not (isinstance(w, list) and all(isinstance(x, (int, float)) and not isinstance(x, bool)
                                                         for x in w)):
        v.err(f"{path}.waveform", "waveform must be a list of numbers 0-1")


register_preparer("anim", "audio", _prepare_audio)
register_preparer("layer", "spectrum", _prepare_spectrum)
register_check("layer", "spectrum", _check_spectrum)

from __future__ import annotations

from .parts import prim_entries
from .scene import color_lin

MODES = {"pbr": 0, "toon": 4, "unlit": 6}
COLORS = ("shade_color", "rim_color", "outline_color")
NUMBERS = ("shade_threshold", "shade_softness", "rim_width", "rim_strength", "rim_alpha", "matcap_strength", "outline_width",
           "alpha_cutoff")


def from_file(d: dict) -> tuple[str, dict]:
    ext = d.get("extensions") or {}
    if "KHR_materials_unlit" in ext:
        return "unlit", {}
    e = ext.get("VRMC_materials_mtoon")
    if not isinstance(e, dict):
        return "pbr", {}
    base = ((d.get("pbrMetallicRoughness") or {}).get("baseColorFactor") or [1, 1, 1, 1])[:3]
    shade = (e.get("shadeColorFactor") or [0, 0, 0])[:3]
    rim = (e.get("parametricRimColorFactor") or [0, 0, 0])[:3]
    power = max(float(e.get("parametricRimFresnelPowerFactor", 5.0)), 1e-3)
    out = {"shade_color": [min(max(s / max(b, 1e-4), 0.0), 1.0) for s, b in zip(shade, base)],
           "shade_threshold": -float(e.get("shadingShiftFactor", 0.0)),
           "shade_softness": max(1.0 - float(e.get("shadingToonyFactor", 0.9)), 1e-3),
           "rim_color": [float(x) for x in rim], "rim_strength": 1.0 if any(rim) else 0.0,
           "rim_width": min(max(2 * (1 - 0.5 ** (1 / power)) + float(e.get("parametricRimLiftFactor", 0.0)), 0.0), 1.0)}
    mode, w = e.get("outlineWidthMode", "none"), float(e.get("outlineWidthFactor", 0.0))
    if mode in ("screenCoordinates", "worldCoordinates") and w > 0:
        out["outline_width"] = w if mode == "screenCoordinates" else -w
        out["outline_color"] = [float(x) for x in (e.get("outlineColorFactor") or [0, 0, 0])[:3]]
    return "toon", out


def _values(p: dict) -> dict:
    v = {k: color_lin(p.get(k)) for k in COLORS}
    v.update({k: float(p.get(k) or 0) for k in NUMBERS})
    return v


def _entry_values(e: dict) -> dict:
    v = {k: color_lin(e[k]) for k in COLORS if e.get(k)}
    v.update({k: float(e[k]) for k in NUMBERS if e.get(k) is not None})
    return v


def look(mode: str, blend: str, v: dict, matcap: bool, outline: bool) -> tuple[dict, dict]:
    lk = {"mode": MODES.get(mode, 0), "blend": "" if blend in ("", "auto", None) else blend,
          "cut": min(max(v["alpha_cutoff"], 0.004), 1.0), "outline": bool(outline or v["outline_width"]),
          "matcap": bool(matcap) and mode == "toon"}
    s = v["rim_strength"]
    vals = {"tn": [*v["shade_color"], v["shade_threshold"]], "tr": [*(c * s for c in v["rim_color"]), v["rim_width"]],
            "tx": [v["shade_softness"], v["rim_alpha"], v["matcap_strength"], 0.0], "ol": [*v["outline_color"], v["outline_width"]]}
    return lk, vals


def styled(lk: dict) -> bool:
    return bool(lk["mode"] or lk["blend"] or lk["outline"])


def model(p: dict, inf: dict | None, outline_anim: bool) -> dict:
    shading, base = p.get("shading", "file"), _values(p)
    if inf is None:
        mode = "pbr" if shading == "file" else shading
        return {"*": look(mode, p.get("blend"), base, p.get("matcap"), outline_anim)}
    out = {}
    for key, (m, e) in prim_entries(inf, p.get("parts") or []).items():
        fmode, fv = from_file(inf["matdefs"][m]) if m is not None and m < len(inf["matdefs"]) else ("pbr", {})
        v = {**base, **(fv if shading in ("file", "toon") else {}), **_entry_values(e)}
        mode = e.get("shading") or (fmode if shading == "file" else shading)
        out[key] = look(mode, e.get("blend") or p.get("blend"), v, p.get("matcap"), outline_anim)
    return out


def primitive(p: dict, outline_anim: bool) -> tuple[dict, dict]:
    lk, vals = look("toon" if p.get("material") == "toon" else "pbr", p.get("blend"), _values(p), p.get("matcap"),
                    outline_anim)
    if p.get("material") == "basic" and styled(lk):
        lk["mode"] = MODES["unlit"]
    return lk, vals

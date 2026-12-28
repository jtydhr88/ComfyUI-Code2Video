from __future__ import annotations

from comfy_api.latest import io

from ..kinds.core_3d import BLENDS, FINISH
from ..schema.build import entry
from .common import CAT, image_ref, number, param_input, sound

CAT3 = f"{CAT}/3D"


SECONDS = ("move_duration", "animation_offset", "animation2_offset", "animation_time", "video_trim_start")
DEGREES = ("fov", "roll", "image_circle", "outer_cone_angle", "inner_cone_angle", "env_rotation", "spin")
SHARES = ("metalness", "roughness", "opacity", "transmission", "reveal", "reflection", "jitter", "animation_mix", "rim_width", "rim_alpha",
          "alpha_cutoff", "shade_threshold", "shade_softness")
TIMES = ("animation_speed", "video_speed", "explode", "scale", "scale_min", "scale_max", "intensity", "fill", "env_intensity",
         "emissive_intensity", "surface_strength", "normal_scale", "matcap_strength", "rim_strength")


def _unit(name: str) -> str:
    if name in DEGREES or name.startswith("rotation"):
        return "deg"
    return "s" if name in SECONDS else "share" if name in SHARES else "times" if name in TIMES else "whole" if name == "far" else \
        "lh" if name == "outline_width" else "scene" if name not in ("aperture", "max_blur", "reflection_blur", "volume", "ior") else ""


def _f(name, default, tip, lo=None, hi=None, step=None, adv=None, optional=True):
    return number(name, default, tip, _unit(name), lo, hi, step=step, optional=optional, advanced=adv)


def _vec_inputs(prefix: str, default, tip: str, adv=None) -> list:
    return [_f(f"{prefix}_{a}", d, f"{tip} ({a}).", adv=adv) for a, d in zip("xyz", default)]


def _vec(kw: dict, prefix: str, default) -> list[float]:
    return [float(kw.pop(f"{prefix}_{a}", d)) for a, d in zip("xyz", default)]


def _xyz(d, default=(0.0, 0.0, 0.0)) -> list[float]:
    d = d or {}
    return [float(d.get(a, v)) for a, v in zip("xyz", default)]


def _placement_inputs(scale_tip="Size: 1 = as it is, 2 = twice as large.") -> list:
    return [*_vec_inputs("position", (0, 0, 0), "Position, scene units"),
            *_vec_inputs("rotation", (0, 0, 0), "Rotation, degrees"),
            _f("scale", 1.0, scale_tip, 0.0),
            *_vec_inputs("pivot", (0, 0, 0), "Point rotations and scale turn about, from the position, in the "
                                             "object's own units; parts that share one turn together", adv=True),
            io.Boolean.Input("cast_shadow", default=True, optional=True, advanced=True,
                             tooltip="Casts shadows (when the scene has shadows on)."),
            io.Boolean.Input("receive_shadow", default=True, optional=True, advanced=True, tooltip="Receives shadows."),
            _f("opacity", 1.0, "1 = solid, 0 = invisible.", 0.0, 1.0, adv=True)]


def _nums(text: str, n: int, what: str, default) -> list[float]:
    t = str(text or "").strip()
    if not t:
        return list(default)
    v = [float(x) for x in t.strip("[]").replace(";", ",").split(",") if x.strip()]
    if len(v) != n:
        raise ValueError(f"{what} needs {n} numbers, got {text!r}")
    return v


def _name_input():
    return io.String.Input("name", default="", optional=True,
                           tooltip="A name for this object, so an Anchor on the 3D Scene can put a label on it "
                                   "(name/part = a part of a model, name@x,y,z = a point on it).")


def _placement(kw: dict) -> dict:
    out = {"position": _vec(kw, "position", (0, 0, 0)), "rotation": _vec(kw, "rotation", (0, 0, 0)),
           "pivot": _vec(kw, "pivot", (0, 0, 0)),
           "scale": float(kw.pop("scale", 1.0)), "cast_shadow": bool(kw.pop("cast_shadow", True)),
           "receive_shadow": bool(kw.pop("receive_shadow", True)), "opacity": float(kw.pop("opacity", 1.0)),
           "name": str(kw.pop("name", "") or "").strip()}
    return {k: v for k, v in out.items() if v != {"position": [0.0] * 3, "rotation": [0.0] * 3, "pivot": [0.0] * 3,
                                                  "scale": 1.0, "name": "",
                                                  "cast_shadow": True, "receive_shadow": True, "opacity": 1.0}[k]}


TOON_DEFAULTS = {"shade_color": "#999999", "shade_threshold": 0.0, "shade_softness": 0.05, "rim_color": "#ffffff",
                 "rim_width": 0.3, "rim_strength": 0.0, "rim_alpha": 0.0, "matcap_strength": 1.0, "outline_width": 0.0,
                 "outline_color": "#1a1a1a", "blend": "auto", "alpha_cutoff": 0.5}


def _toon_inputs() -> list:
    return [io.String.Input("shade_color", default="#999999", optional=True, advanced=True,
                            tooltip="toon: colour of the shaded side, mixed with the colour of the surface."),
            _f("shade_threshold", 0.0, "toon: where light turns to shade: 0 = halfway round, above 0 more shade, below 0 more light.", -1.0, 1.0, adv=True),
            _f("shade_softness", 0.05, "toon: how soft the edge between light and shade is: 0.01 hard, 0.5 soft.", 0.0, 1.0,
               adv=True),
            io.String.Input("rim_color", default="#ffffff", optional=True, advanced=True,
                            tooltip="toon: colour of the light along the edge of the object."),
            _f("rim_width", 0.3, "toon: how wide that edge light is, 0-1.", 0.0, 1.0, adv=True),
            _f("rim_strength", 0.0, "toon: how strong that edge light is; 0 = none.", 0.0, adv=True),
            _f("rim_alpha", 0.0, "toon: makes see-through cloth denser towards its edges, 0-1.", 0.0, 1.0,
               adv=True),
            io.Image.Input("matcap", optional=True, advanced=True,
                           tooltip="toon: a picture of a lit ball whose shine is laid over the surface: lacquer, "
                                   "foil, metal."),
            _f("matcap_strength", 1.0, "toon: how strong the matcap shows.", 0.0, adv=True),
            _f("outline_width", 0.0, "Outline width, fraction of the layer height (0.002 is about 2 px at 1080p); "
                                     "0 = none.", 0.0, step=0.0005),
            io.String.Input("outline_color", default="#1a1a1a", optional=True, advanced=True, tooltip="Outline colour."),
            io.Combo.Input("blend", options=list(BLENDS), default="auto", optional=True, advanced=True,
                           tooltip="How see-through parts are drawn: auto = as saved in the model; straight or "
                                   "premultiplied for hair, gauze and leaves whose soft edges look wrong."),
            _f("alpha_cutoff", 0.5, "blend straight or premultiplied: parts at least this solid count as solid and hide what is behind them.", 0.0, 1.0, adv=True)]


def _light_path_inputs() -> list:
    return [io.Boolean.Input("seen_by_camera", default=True, optional=True, advanced=True,
                             tooltip="Engine blender: off = the camera does not see it, and it still casts its shadow and shows in "
                                     "mirrors: a window frame, blinds or leaves that only throw their pattern."),
            io.Boolean.Input("cast_caustics", default=False, optional=True, advanced=True,
                             tooltip="Engine blender, for glass: light of a lamp with caustics on gathers into a bright patch behind it."),
            io.Boolean.Input("receive_caustics", default=False, optional=True, advanced=True,
                             tooltip="Engine blender: such patches of light fall on this object.")]


def _light_path(kw: dict) -> dict:
    out = {"seen_by_camera": bool(kw.pop("seen_by_camera", True)), "cast_caustics": bool(kw.pop("cast_caustics", False)),
           "receive_caustics": bool(kw.pop("receive_caustics", False))}
    return {k: v for k, v in out.items() if v != (k == "seen_by_camera")}


def _finish_inputs() -> list:
    return [param_input("object3d", "primitive", k, optional=True, advanced=True) for k in FINISH]


def _finish(kw: dict) -> dict:
    return {k: v for k, d in FINISH.items() if (v := kw.pop(k, d)) != d and v != ""}


def _toon(kw: dict) -> dict:
    out = {"shade_color": str(kw.pop("shade_color", "#999999")).strip() or "#999999",
           "shade_threshold": float(kw.pop("shade_threshold", 0.0)), "shade_softness": float(kw.pop("shade_softness", 0.05)),
           "rim_color": str(kw.pop("rim_color", "#ffffff")).strip() or "#ffffff", "rim_width": float(kw.pop("rim_width", 0.3)),
           "rim_strength": float(kw.pop("rim_strength", 0.0)), "rim_alpha": float(kw.pop("rim_alpha", 0.0)),
           "matcap_strength": float(kw.pop("matcap_strength", 1.0)), "outline_width": float(kw.pop("outline_width", 0.0)),
           "outline_color": str(kw.pop("outline_color", "#1a1a1a")).strip() or "#1a1a1a",
           "blend": kw.pop("blend", "auto"), "alpha_cutoff": float(kw.pop("alpha_cutoff", 0.5))}
    out = {k: v for k, v in out.items() if v != TOON_DEFAULTS[k]}
    matcap = kw.pop("matcap", None)
    if matcap is not None:
        out["matcap"] = image_ref(matcap)
    return out


def _obj(kind: str, params: dict) -> dict:
    return sound({**entry(kind, params), "chain": []}, "object3d")

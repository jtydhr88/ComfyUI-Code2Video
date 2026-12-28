from __future__ import annotations

from ..schema.presets import presets
from ..schema.registry import Param as P, register
from ..schema.validate import register_check
from ..schema.values import is_param_ref, param_names_used

EMITTERS = ("point", "line", "box", "circle", "ring", "image", "layer")
SPRITES = ("dot", "square", "glow", "streak", "image")


def particle_presets() -> dict:
    return presets().get("particles", {})


register("layer", "particles", [
    P("preset", "enum", "none", "Ready-made particles: confetti, snow, dust, sparks and so on. The fields of the "
      "node are what is drawn; an input left out takes the preset's value.",
      options=("none", *particle_presets()), animatable=False),
    P("seed", "int", 1, "Another number gives another arrangement of the particles; the same number always gives "
      "the same one.", animatable=False),
    P("emitter", "enum", "point", "Where the particles are born: point, line (emitter_width long), box, circle, "
      "ring (the edge of a circle), image (the solid parts of emitter_image), layer (along the outline of the Shape "
      "Layer named in emitter_layer).", options=EMITTERS, animatable=False),
    P("x", "number", 0.5, "Middle of the place they are born, from left to right: 0 = left edge of the canvas, 1 = "
      "right edge.", unit="w"),
    P("y", "number", 0.5, "Middle of the place they are born, from top to bottom: 0 = top edge of the canvas, 1 = "
      "bottom edge.", unit="h"),
    P("emitter_width", "number", 0.0, "Width of the place they are born, fraction of the canvas width.", min=0, unit="w"),
    P("emitter_height", "number", 0.0, "Height of the place they are born, fraction of the canvas height.", min=0, unit="h"),
    P("emitter_angle", "number", 0.0, "Turns that place, degrees.", animatable=False, unit="deg"),
    P("emitter_image", "media", None, "Image whose opaque pixels (alpha > 0.5) are birth places, for emitter image.",
      animatable=False),
    P("emitter_layer", "string", "", "emitter layer: the id a Layer ID node gave the Shape Layer whose outline the "
      "particles come from.",
      animatable=False),
    P("rate", "number", 60.0, "How many particles are born every second.", min=0, unit="rate"),
    P("bursts", "json", [], "Extra births all at once: [[t, count], ...] or [{t, count}], seconds from the layer "
      "start.", animatable=False),
    P("emit_start", "number", 0.0, "Seconds after the layer start when the steady emission begins.", min=0,
      animatable=False, unit="s"),
    P("emit_end", "number", -1.0, "Seconds after the layer start when it stops; -1 = the layer end.", min=-1,
      animatable=False, unit="s"),
    P("prewarm", "number", 0.0, "Start as if the particles had already been flying this many seconds, so the first "
      "frame is full.",
      min=0, animatable=False, unit="s"),
    P("lifetime", "number", 2.0, "Seconds a particle lives.", min=0.01, animatable=False, unit="s"),
    P("lifetime_var", "number", 0.3, "Random spread of the lifetime, fraction (0.3 = +-30 %).", min=0, max=1,
      animatable=False, unit="share"),
    P("speed", "number", 0.3, "How fast they set off, in canvas heights a second.", animatable=False, unit="h"),
    P("speed_var", "number", 0.3, "Random spread of the speed, fraction.", min=0, max=1, animatable=False, unit="share"),
    P("direction", "number", -90.0, "Direction of motion in degrees: 0 right, 90 down, -90 up.", animatable=False, unit="deg"),
    P("spread", "number", 30.0, "How far they scatter round direction, degrees: 0 = all the same way, 360 = every "
      "way.", min=0, max=360,
      animatable=False, unit="deg"),
    P("radial", "bool", False, "Fly away from the middle of the place they are born, instead of along direction.",
      animatable=False),
    P("gravity", "vec2", [0.0, 0.0], "Constant pull to the right and down, in canvas heights: 0, 0.5 falls, 0, -0.2 "
      "rises.", animatable=False),
    P("drag", "number", 0.0, "How quickly they slow down; below 0 they speed up (flying through stars).", min=-5, max=50, animatable=False, unit="freq"),
    P("turbulence", "number", 0.0, "How far they are blown about, fraction of the canvas height; 0 = they fly "
      "straight.", min=0,
      animatable=False, unit="h"),
    P("turbulence_scale", "number", 0.25, "Size of the swirls that blow them about, fraction of the canvas height.",
      min=0.001, animatable=False, unit="h"),
    P("turbulence_speed", "number", 0.3, "How fast these swirls change.", min=0,
      animatable=False, unit="freq"),
    P("size", "number", 0.01, "Size of a new particle, fraction of the canvas height: 0.01 is 11 pixels on a 1080 "
      "pixel high film.", min=0, unit="font"),
    P("size_end", "number", -1.0, "Size at the end of life; -1 = the same as size.", min=-1, animatable=False, unit="h"),
    P("size_var", "number", 0.3, "Random spread of the size, fraction.", min=0, max=1, animatable=False, unit="share"),
    P("opacity", "number", 1.0, "Opacity at birth.", min=0, max=1, animatable=False, unit="share"),
    P("opacity_end", "number", -1.0, "Opacity at the end of life; -1 = the same.", min=-1, max=1, animatable=False, unit="share"),
    P("fade_in", "number", 0.1, "Fade in over this fraction of the life.", min=0, max=1, animatable=False, unit="share"),
    P("fade_out", "number", 0.3, "Fade out over this fraction of the life.", min=0, max=1, animatable=False, unit="share"),
    P("colors", "json", ["#ffffff"], "Colours. color_mode pick: each particle takes one at random; life: the colour "
      "runs through the list over its life.", animatable=False),
    P("color_mode", "enum", "pick", "How colors is used.", options=("pick", "life"), animatable=False),
    P("sprite", "enum", "dot", "Look of a particle: dot, square, glow (a soft spot of light), streak (a line along "
      "its flight) or image (the connected sprite_image).", options=SPRITES, animatable=False),
    P("sprite_image", "media", None, "Image for sprite image.", animatable=False),
    P("softness", "number", 0.0, "Softness of the edge of dot and glow: 0 hard, 1 all soft.",
      min=0, max=1, animatable=False, unit="share"),
    P("softness_var", "number", 0.0, "How much the softness differs from particle to particle.", min=0, max=1, animatable=False, unit="share"),
    P("streak_length", "number", 0.06, "sprite streak: length of the streak, as the seconds of flight it covers.", min=0, animatable=False, unit="s"),
    P("aspect", "number", 1.0, "Width / height of square and image sprites (confetti 0.5).", min=0.05,
      animatable=False, unit="times"),
    P("rotation", "number", 0.0, "Start rotation in degrees.", animatable=False, unit="deg"),
    P("rotation_var", "number", 0.0, "Random spread of the start rotation in degrees.", min=0, animatable=False, unit="deg"),
    P("spin", "number", 0.0, "Rotation speed, degrees per second.", animatable=False, unit="deg"),
    P("spin_var", "number", 0.0, "Random spread of the spin, degrees per second (each way).", min=0,
      animatable=False, unit="deg"),
    P("flip", "number", 0.0, "How many times a second they flip over, like falling paper.", min=0,
      animatable=False, unit="freq"),
    P("twinkle", "number", 0.0, "Twinkle depth 0-1: each particle's opacity dips and returns twinkle_speed times a "
      "second, at its own phase (stars, glitter).", min=0, max=1, animatable=False, unit="share"),
    P("twinkle_speed", "number", 3.0, "Twinkles per second.", min=0, animatable=False, unit="freq"),
    P("blend", "enum", "normal", "normal lays them over the picture; add lets their light add up (sparks, glows).", options=("normal", "add"),
      animatable=False),
    P("max_particles", "int", 20000, "Most particles on screen at once; beyond it the oldest vanish.", min=1, max=200000,
      animatable=False),
    P("opacity_scale", "number", 1.0, "Opacity of all particles together; animate it to fade them in or out.",
      min=0, max=1, unit="share"),
], "Particles drawn with WebGL on their own canvas: emitter shapes, rate and bursts, lifetime, velocity cone, "
   "gravity, drag, turbulence, size / opacity / colour over life, sprites, additive blending. Each particle is a "
   "closed-form function of its birth, seed and age, so any frame renders alone. The layer covers the canvas.",
    script="kinds/particles.js")


def _particles_check(v, obj, path, layer) -> None:
    p = obj.get("params") or {}
    b = p.get("bursts")
    if b is not None and not is_param_ref(b):
        ok = isinstance(b, list) and all(
            (isinstance(x, list) and len(x) == 2 and all(isinstance(y, (int, float)) for y in x))
            or (isinstance(x, dict) and set(x) <= {"t", "count"} and isinstance(x.get("t"), (int, float))
                and isinstance(x.get("count"), (int, float))) for x in b)
        if not ok:
            v.err(f"{path}.params.bursts", "bursts must be [[t, count], ...] or [{t, count}]")
    c = p.get("colors")
    if c is not None and not is_param_ref(c):
        from ..schema.value_checks import COLOR_RE
        if not isinstance(c, list) or not c or not all(
                param_names_used(x) or isinstance(x, str) and COLOR_RE.match(x.strip()) for x in c):
            v.err(f"{path}.params.colors", "colors must be a non-empty list of CSS colours")
    if p.get("emitter") == "layer" and not p.get("emitter_layer"):
        v.err(f"{path}.params.emitter_layer", "emitter layer needs emitter_layer (the id of a shape layer).")
    if p.get("emitter") == "image" and not p.get("emitter_image"):
        v.err(f"{path}.params.emitter_image", "emitter image needs emitter_image (a media reference).")
    if p.get("sprite") == "image" and not p.get("sprite_image"):
        v.err(f"{path}.params.sprite_image", "sprite image needs sprite_image (a media reference).")


register_check("layer", "particles", _particles_check)

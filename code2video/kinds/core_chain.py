from ..schema.constants import BLEND_MODES
from ..schema.effects import effect_names
from ..schema.presets import enter_exit_names
from ..schema.registry import Param as P, register

TRANSFORM = [
    P("x", "number", 0.5, "Where the layer is from left to right: 0 = left edge of the canvas, 0.5 = middle, 1 = "
      "right edge.", unit="w"),
    P("y", "number", 0.5, "Where the layer is from top to bottom: 0 = top edge of the canvas, 0.5 = middle, 1 = "
      "bottom edge.", unit="h"),
    P("z", "number", 0.0, "3D objects only: added to the position along Z, scene units.", unit="scene"),
    P("anchor", "vec2", [0.5, 0.5], "Anchor point inside the layer box, 0-1 each."),
    P("scale", "scale", 1.0, "Scale, a number or [x, y]."),
    P("rotation", "number", 0.0, "Turns the layer clockwise, degrees.", unit="deg"),
    P("rotation_x", "number", 0.0, "Tips the layer backwards or forwards, degrees; perspective gives it depth.", unit="deg"),
    P("rotation_y", "number", 0.0, "Turns the layer to the side like a door, degrees; perspective gives it depth.", unit="deg"),
    P("perspective", "number", 0.0, "Distance of the viewer for rotation_x and rotation_y, in canvas widths: 1 "
      "looks strongly 3D, 3 gently; 0 = flat.", min=0, unit="wide"),
    P("opacity", "number", 1.0, "1 = solid, 0 = invisible.", min=0, max=1, unit="share"),
    P("depth", "number", 0.0, "How far away the layer is for a Camera with parallax switched on: 0 moves with the "
      "camera, 1 moves half as much, below 0 is closer to the viewer. Without such a camera it changes nothing.", min=-0.9, unit="times"),
    P("blend", "enum", "normal", "How the layer's colours mix with the picture below it.", options=BLEND_MODES, animatable=False),
    P("motion_blur", "bool", False, "Blur this layer along its movement, as a film camera does. The Motion Blur "
      "node sets how strongly; with one layer switched on, only the switched-on layers blur.", animatable=False),
]

register("chain", "transform", TRANSFORM, "Places the layer. Fields given here replace those of earlier "
         "transform entries; fields left out keep their value.", script="kinds/chain.js",
         targets=("layer", "object3d"))

register("chain", "animate", [
    P("property", "path", None, "What to drive: a transform field (x, opacity, ..., also scale_x, scale_y, anchor_x, "
      "anchor_y), params.<name>[.<sub>...] for a layer param, or @<entry id>.<param> for a chain entry with that id.",
      required=True, animatable=False),
    P("value", "json", None, "An ANIM_VALUE, a {\"$param\": name} reference, or a constant.", required=True),
], "Drives one property over time. Later chain entries win over earlier ones.", script="kinds/chain.js",
    targets=("layer", "object3d"))

_EASING = P("easing", "easing", "auto", "Easing; auto uses the preset's own.", animatable=False)
MASK_MODES = ("shape", "layer", "image")
MASK_SHAPES = ("rect", "roundedRect", "ellipse", "path")

register("chain", "enter", [
    P("preset", "enum", "fade", "How the layer comes in: fade, slide or wipe from a side, scale, pop, blurIn; typewriter for "
      "text, draw for the outline of a shape.", options=tuple(enter_exit_names()), animatable=False),
    P("duration", "number", 0.6, "Seconds the entrance takes.", min=0, animatable=False, unit="s"),
    _EASING,
    P("delay", "number", 0.0, "Seconds the layer waits, unseen, before it enters.", min=0, animatable=False, unit="s"),
], "Entrance animation at the layer start.", script="kinds/chain.js")

register("chain", "exit", [
    P("preset", "enum", "fade", "How the layer goes out: fade, slide or wipe to a side, scale, pop, blurIn; typewriter for "
      "text, draw for the outline of a shape.", options=tuple(enter_exit_names()), animatable=False),
    P("duration", "number", 0.6, "Seconds the exit takes, up to the end of the layer.", min=0, animatable=False, unit="s"),
    _EASING,
], "Exit animation that ends with the layer.", script="kinds/chain.js")

register("chain", "effect", [
    P("name", "enum", None, "The effect, or 'custom' with a shader.",
      options=(*effect_names(), "custom"), required=True, animatable=False),
    P("shader", "json", None, "For name 'custom': {glsl, params, pad} (the Custom Effect node writes it).",
      animatable=False),
    P("hold", "int", 0, "WebGL effects: the effect's clock (u_time, u_frame) and its own animated params step every "
      "hold frames from the layer start, so the frames in between are identical (glitch jumps); 0 = every frame.",
      min=0, animatable=False),
], "A visual effect; its own params sit next to 'name'. Effects run in chain order, in the "
   "layer's own space, before its transform.", script="kinds/effects.js", extra={"open_params": True})

register("chain", "mask", [
    P("mode", "enum", "shape", "What cuts the layer out: shape = a shape in the layer's box, layer = the picture of "
      "another layer (connect source), image = a mask picture stretched over the layer (connect mask).", options=MASK_MODES, animatable=False),
    P("shape", "enum", "rect", "The shape to cut out, for mode shape.", options=MASK_SHAPES, animatable=False),
    P("x", "number", 0.5, "Shape centre x, fraction of the layer box.", unit="box"),
    P("y", "number", 0.5, "Shape centre y, fraction of the layer box.", unit="box"),
    P("width", "number", 1.0, "Shape width, fraction of the layer box.", min=0, unit="box"),
    P("height", "number", 1.0, "Shape height, fraction of the layer box.", min=0, unit="box"),
    P("rotation", "number", 0.0, "Shape rotation, degrees clockwise.", unit="deg"),
    P("radius", "number", 0.05, "Corner radius of roundedRect, fraction of the canvas height.", min=0, unit="line"),
    P("path", "string", "", "shape path: the outline as SVG path data; 0,0 is the layer's top left corner, 1,1 its "
      "bottom right."),
    P("feather", "number", 0.0, "Soft edge, fraction of the canvas height.", min=0, unit="h"),
    P("invert", "bool", False, "Keep the outside instead of the inside."),
    P("source", "layer", None, "Matte layer for mode layer; its start is on the same clock as this layer's (the parent's).",
      animatable=False),
    P("matte", "enum", "alpha", "mode layer: show this layer where the other one is solid (alpha) or where it is "
      "bright (luma).", options=("alpha", "luma"),
      animatable=False),
    P("src", "media", None, "Picture for mode image (a core MASK or IMAGE turned into a media reference).",
      animatable=False),
], "Masks the layer by a shape, by another layer (track matte, in the parent's space, applied after the layer's "
   "transform) or by a picture. Shape and image masks run in chain order with the effects.",
    script="kinds/effects.js")

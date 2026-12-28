from pathlib import Path

from ..schema.constants import FIT_MODES
from ..schema.registry import Param as P, register
from .captions_charts import box_params

SHADER_DIR = Path(__file__).resolve().parents[2] / "web" / "runtime" / "shaders"
SHADER_PRESETS = tuple(sorted(p.stem for p in SHADER_DIR.glob("*.frag")))
MAX_TEXTURES = 16

register("layer", "lottie", [
    P("src", "media", None, "Media reference of the Lottie JSON file.", required=True, animatable=False),
    *box_params(),
    P("fit", "enum", "contain", "How the animation fills its box.", options=FIT_MODES, animatable=False),
    P("speed", "number", 1.0, "Playback speed.", min=0.01, animatable=False, unit="times"),
    P("loop", "bool", True, "Play the animation again and again; off = stop on its last picture.", animatable=False),
    P("segment_start", "number", 0.0, "First frame of the animation that is played.", min=0, animatable=False, unit="frames"),
    P("segment_end", "number", 0.0, "Frame of the animation where it stops; 0 = its end.", min=0,
      animatable=False, unit="frames"),
    P("frame", "number", None, "Lottie frame shown instead of the timed playback; animate it to remap time.",
      min=0, unit="frames"),
], "A Lottie animation (lottie-web, SVG renderer, expressions off), seeked to the exact frame.",
    script="kinds/lottie.js")

register("layer", "shader", [
    P("code", "text", "", "GLSL ES 3.00 fragment shader; empty uses the preset. Inputs as ComfyUI's GLSL Shader "
      "node: v_texCoord, u_resolution, u_image0-15, out fragColor0; plus u_time (layer seconds), u_frame, u_fps, "
      "u_duration, and a uniform per key of uniforms. Shadertoy mainImage() with iTime / iResolution / iFrame "
      "also works.", animatable=False),
    P("preset", "enum", SHADER_PRESETS[0] if SHADER_PRESETS else "gradientFlow", "Ready-made moving pattern. It is "
      "drawn while code is empty.", options=SHADER_PRESETS or ("gradientFlow",), animatable=False),
    P("uniforms", "json", {}, "{name: value}: number, [x, y(, z, w)], colour string (vec3 / vec4) or bool; "
      "values may be keyframes. Set as uniform u_<name> (a name that starts with u_ is used as is).",
      animatable=False),
    *box_params(),
    P("images", "media_list", [], "Textures u_image0, u_image1, ... in order.", animatable=False),
], "A GLSL fragment shader on its own WebGL2 canvas.", script="kinds/shader.js")

register("layer", "code", [
    P("code", "text", "", "JavaScript that defines renderAt(t, params) (or window.composition = {ready, renderAt}); t "
      "is the layer time in seconds. It draws on the 2D context of <canvas id=\"stage\"> (sized to the layer, cleared "
      "before every call) in a sandbox without files or network; the same t and params must give the same picture. "
      "three.js, WebGL and HTML documents render in Chrome.", required=True,
      animatable=False),
    P("params", "json", {}, "Passed to renderAt as params; values may be keyframes.", animatable=False),
    *box_params(),
    P("three", "bool", False, "Lets the code draw in 3D with three.js (THREE); the layer is then drawn by Chrome.", animatable=False),
    P("assets", "media_list", [], "Files given to the code in order as assets[i] = {name, type, url}; pictures also have "
      "width and height and go straight into drawImage.", animatable=False),
], "JavaScript that draws one layer: free-form or procedural pictures and motion.",
    script="kinds/code.js")

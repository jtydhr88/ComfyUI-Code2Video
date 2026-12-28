from __future__ import annotations

from ..schema.registry import Param as P, register
from ..schema.validate import register_check
from .core_3d import TONE_MAPPING

DISPLAYS = ("scene", *TONE_MAPPING)

register("chain", "lensFilm", [
    P("exposure", "number", 0.0, "Brightens or darkens the whole picture as the aperture of a camera does, in stops: 1 is twice the "
      "light, -1 half of it."),
    P("glare", "number", 0.0, "Share of the light the lens scatters around: bright places glow and the shadows near them lift. "
      "0.03 is a clean lens, 0.15 a hazy one.", min=0, max=1, unit="share"),
    P("glare_size", "number", 0.12, "How far that glow reaches, fraction of the layer height.", min=0, max=1, unit="lh"),
    P("softness", "number", 0.0, "Radius of the fine blur of an old or wide open lens, fraction of the layer height; 0.001 is one "
      "pixel at 1080.", min=0, max=0.05, unit="lh"),
    P("chromatic_aberration", "number", 0.0, "Distance between the red and the blue picture in the corners, fraction of the layer "
      "height; none in the middle.", min=0, max=0.05, unit="lh"),
    P("distortion", "number", 0.0, "Bends straight lines: above 0 outwards as a wide lens (barrel), below 0 inwards (pincushion). The "
      "picture keeps filling the layer.", min=-1, max=1, unit="share"),
    P("vignette", "number", 0.0, "Darkens towards the corners; 1 takes two stops of light from them.", min=0, max=1, unit="share"),
    P("halation", "number", 0.0, "Coloured glow around very bright places, light that goes through the film and comes back from its base.",
      min=0, unit="times"),
    P("halation_size", "number", 0.02, "How far that glow reaches, fraction of the layer height.", min=0, max=1, unit="lh"),
    P("halation_color", "color", "#ff4a1c", "Colour of that glow."),
    P("contrast", "number", 1.0, "Steepness of the tone curve around middle grey; 1 = unchanged.", min=0.5, max=2, unit="times"),
    P("shadows", "number", 0.0, "Tone curve below middle grey, in stops: above 0 opens the shadows, below 0 deepens them.", min=-2, max=2),
    P("highlights", "number", 0.0, "Tone curve above middle grey, in stops: below 0 holds the bright places back, above 0 lifts them.",
      min=-2, max=2),
    P("grain", "number", 0.0, "Film grain, a new pattern in every frame, as a share of the light: 0.05 is fine, 0.2 coarse.", min=0, max=1,
      unit="share"),
    P("grain_size", "number", 0.002, "Size of a grain, fraction of the layer height.", min=0, max=0.05, unit="lh"),
    P("tone_mapping", "enum", "scene", "How the light is brought into the range of the screen at the end: scene = as the first 3D Scene in the "
      "layer says, none where there is no 3D Scene; or one of the 3D Scene's ways for everything in the layer.",
      options=DISPLAYS, animatable=False),
], "The lens and the film stock of the whole picture. It works on the light itself: 3D Scenes in the layer hand over their picture from before "
   "tone mapping, other layers are turned back into light, then come glare, softness, colour fringes, distortion, vignette, halation, tone curve "
   "and grain, and the tone mapping last. Effects before it in the chain work on that light too, effects after it on the finished picture.",
    script="kinds/effects.js")


def _check(v, obj, path, _layer):
    chain = (_layer or {}).get("chain") or []
    if sum(isinstance(e, dict) and e.get("kind") == "lensFilm" for e in chain) > 1 and obj is not next(e for e in chain if e.get("kind") == "lensFilm"):
        v.warn(path, "a second Lens and Film on the same layer works on the finished picture of the first.", "keep one, or put the scenes in a Group "
               "and connect it once after the Group")


register_check("chain", "lensFilm", _check)

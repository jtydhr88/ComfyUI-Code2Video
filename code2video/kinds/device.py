from __future__ import annotations

from ..schema.registry import Param as P, register

DEVICES = ("phone", "tablet", "laptop", "browser", "monitor", "window")
SCREEN_ASPECT = {"phone": 9 / 19.5, "tablet": 3 / 4, "laptop": 16 / 10, "browser": 16 / 10, "monitor": 16 / 9,
                 "window": 4 / 3}

register("layer", "device", [
    P("device", "enum", "phone", "Frame: phone, tablet, laptop (lid and base), browser (window with tabs and an "
      "address bar), monitor (on a stand), window (an app window with a title bar).", options=DEVICES,
      animatable=False),
    P("width", "number", 0.0, "Device width, fraction of the canvas width; 0 = fit 80 % of the canvas height "
      "(phone, tablet) or 60 % of its width (the others).", min=0, animatable=False, unit="w"),
    P("screen_aspect", "number", 0.0, "Screen width / height; 0 = the device's usual one (phone 9:19.5, tablet 3:4, "
      "laptop and browser 16:10, monitor 16:9, window 4:3).", min=0, animatable=False),
    P("theme", "enum", "dark", "Frame colours.", options=("dark", "light"), animatable=False),
    P("color", "color", "", "Body colour; empty = from the theme."),
    P("accent", "color", "", "Detail colour (buttons, camera, title bar dots, laptop base, monitor stand); empty = from the theme."),
    P("screen_color", "color", "#000000", "Screen background behind the content."),
    P("title", "string", "", "Window title (window, browser tab)."),
    P("url", "string", "example.com", "Address bar text (browser)."),
    P("url_size", "number", 0.0, "Address bar text size, fraction of the canvas height; 0 = fit the bar (about 1.3 % of the height for a browser 60 % wide). The bar grows to fit a larger size.", min=0, animatable=False, unit="font"),
    P("url_color", "color", "", "Address bar text colour; empty = from the theme."),
    P("shadow", "number", 0.45, "Drop shadow opacity under the device; 0 = none.", min=0, max=1, unit="share"),
    P("reflection", "number", 0.0, "Glare across the screen, opacity 0-1.", min=0, max=1, unit="share"),
], "A device frame drawn with DOM and SVG whose screen shows the children; the children are laid out on the screen "
   "as their canvas (positions and sizes are fractions of the screen). Tilt it in 2.5D with Transform "
   "(perspective, rotation_x / rotation_y).", script="kinds/device.js", children=True)

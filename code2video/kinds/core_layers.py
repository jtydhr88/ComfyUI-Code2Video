from ..schema.constants import FIT_MODES, SHAPES, TEXT_ALIGN
from ..schema.registry import Param as P, register

BOX = [
    P("width", "number", 1.0, "Width of the box the picture sits in, fraction of the canvas width: 1 = all of it.", min=0, unit="w"),
    P("height", "number", 1.0, "Height of the box the picture sits in, fraction of the canvas height.", min=0, unit="h"),
    P("fit", "enum", "contain", "How the picture fits its box: contain shows all of it, cover fills the box and "
      "cuts the edges off, fill stretches it, none keeps its own size.", options=FIT_MODES, animatable=False),
    P("radius", "number", 0.0, "Corner radius, fraction of the canvas height.", min=0, unit="line"),
]

CARETS = ("none", "bar", "underscore", "block")
TEXT_EXTRA = [
    P("caret", "enum", "none", "Typing caret after the last shown character (typewriter preset, Text Animator "
      "typewriter): bar, underscore or block.", options=CARETS, animatable=False),
    P("caret_color", "color", "", "Caret colour; empty = the text colour."),
    P("caret_blink", "number", 1.0, "Blink period in seconds while not typing; 0 = steady.", min=0, animatable=False, unit="s"),
    P("variation", "json", {}, "Settings of a variable font, e.g. {\"wght\": 650}; the bundled Inter, JetBrains "
      "Mono and Noto Sans SC have wght, the boldness."),
    P("font_features", "string", "", "Extras of the font, e.g. tnum (digits of equal width), liga 0 (no joined "
      "letters).", animatable=False),
    P("path", "string", "", "Curve the text runs along, as SVG path data: x is a fraction of the canvas width, y of "
      "its height; align sets where on it the text starts. Empty = a straight line.",
      animatable=False),
    P("path_offset", "number", 0.0, "Where the text sits on the path, 0-1 of its length.", unit="share"),
    P("path_loop", "bool", False, "Repeat the text along the path (period: the path length, or the text width when "
      "longer): a seamless ticker.", animatable=False),
    P("path_shift", "number", 0.0, "Baseline shift off the path in em; positive moves the text up.", unit="em"),
    P("auto_fit", "enum", "none", "Fit the text to fit_width: shrink only makes it smaller, scale makes it exactly "
      "that wide. Not with max_width.", options=("none", "shrink", "scale"), animatable=False),
    P("fit_width", "number", 0.0, "Width the text is fitted into by auto_fit, fraction of the canvas width; 0 = "
      "off. Once the text fills it, a larger size changes nothing: widen this too.", min=0, unit="w"),
    P("markup", "bool", False, "Style parts of the text: <span color=\"#ffcc00\" weight=\"800\">word</span>, <b>, "
      "<i>, <u>. A span takes color, background, weight, italic, font, size (fraction of the canvas height) and "
      "underline; write &lt; &gt; &amp; for the signs themselves.", animatable=False),
]
SHAPE_EXTRA = [
    P("trim_start", "number", 0.0, "Where the drawn part of the outline starts, 0-1 of its length; move it to draw "
      "the outline off.",
      min=0, max=1, unit="share"),
    P("trim_end", "number", 1.0, "Where the drawn part of the outline ends, 0-1 of its length; move it from 0 to 1 "
      "to draw the outline on.", min=0, max=1, unit="share"),
    P("trim_offset", "number", 0.0, "Shifts the drawn part along the outline, in turns (wraps round).", unit="share"),
    P("trim_mode", "enum", "sequential", "An outline of several pieces: sequential draws one after the other, "
      "simultaneous all at once.", options=("sequential", "simultaneous"), animatable=False),
    P("dash", "json", [], "Dash pattern [dash, gap, ...], fractions of the canvas height; [] = solid."),
    P("dash_offset", "number", 0.0, "Shifts the dash pattern, fraction of the canvas height (march with keyframes).", unit="line"),
    P("taper_start", "number", 1.0, "Stroke width at the start of the drawn outline, times stroke_width (tapered "
      "strokes; follows trim paths).", min=0, unit="times"),
    P("taper_end", "number", 1.0, "Stroke width at the end of the drawn outline, times stroke_width.", min=0, unit="times"),
    P("taper_profile", "json", [], "Width stops between the ends: [[position 0-1 of the drawn length, width times "
      "stroke_width], ...], e.g. [[0.5, 1.6]] for a swoosh that swells in the middle; [] = straight from start to end.",
      animatable=False),
    P("line_cap", "enum", "butt", "Stroke ends.", options=("butt", "round", "square"), animatable=False),
    P("line_join", "enum", "miter", "Stroke corners.", options=("miter", "round", "bevel"), animatable=False),
    P("stroke_style", "enum", "solid", "Look of the outline: solid is one clean line, pencil two thin grainy lines, "
      "crayon three waxy ones, chalk a powdery broken one. Its thickness is stroke_width: set that above 0 to see "
      "it.",
      options=("solid", "pencil", "crayon", "chalk"), animatable=False),
    P("fill_style", "enum", "solid", "hatch / crosshatch fill the shape with hand-ruled lines in the fill colour "
      "instead of a solid fill (drawn on line by line with trim and the draw preset; textured like the outline when "
      "stroke_style is not solid).", options=("solid", "hatch", "crosshatch"), animatable=False),
    P("hatch_angle", "number", 45.0, "Direction of the hatch lines, degrees.", unit="deg"),
    P("hatch_gap", "number", 0.02, "Space between the hatch lines, fraction of the canvas height.", min=0.001, unit="line"),
    P("hatch_width", "number", 0.002, "Hatch line width, fraction of the canvas height.", min=0, unit="line"),
    P("seed", "int", 1, "Hand-drawn styles: another number gives another wobble of the lines; the same number "
      "always draws the same ones.",
      animatable=False),
    P("boil", "number", 0.0, "Hand-drawn styles: how many times a second the lines are drawn anew, so they shiver "
      "as in drawn animation; 0 = they stand still.", min=0, animatable=False, unit="rate"),
    P("text", "string", "", "shape text: the words whose letters are the shape. In a Math Layer: the formula in "
      "LaTeX (\\frac, \\sqrt, \\sum, matrices, aligned, cases, Greek, accents; \\textcolor{c}{...} colours a term)."),
    P("part", "string", "", "Draw only the parts of the formula marked \\class{name}{...} with these names, "
      "separated by commas (rest = everything outside a class); empty = the whole formula.", animatable=False),
    P("font", "string", "Inter", "shape text: the font, one of Inter, Bebas Neue, JetBrains Mono, EB Garamond, "
      "Nunito, Montserrat, Kaushan Script, Noto Sans SC, Noto Serif SC, Long Cang.", animatable=False),
    P("font_size", "number", 0.2, "Letter size of shape text or of a formula, fraction of the canvas height.", min=0, unit="font"),
    P("weight", "int", 400, "shape text: how bold the letters are, 400 regular, 700 bold (100-900).", min=100, max=900,
      animatable=False),
    P("letter_spacing", "number", 0.0, "shape text: letter spacing in em.", unit="em"),
    P("glyphs", "json", None, "shape text: glyph outlines, written by the render's Python step; leave empty.",
      animatable=False),
]
LAYOUTS = ("none", "grid", "row", "column", "split2", "split2v", "split3", "split4")
GROUP_LAYOUT = [
    P("layout", "enum", "none", "Place the children: grid (columns x rows cells), row / column (a stack sized by "
      "the children), split2 / split2v / split3 / split4 (split-screen cells the children fill).", options=LAYOUTS,
      animatable=False),
    P("columns", "int", 0, "grid: columns; 0 = from rows, or square-ish.", min=0, max=64, animatable=False),
    P("rows", "int", 0, "grid: rows; 0 = as many as needed.", min=0, max=64, animatable=False),
    P("gap", "number", 0.02, "Space between cells or stacked children, fraction of the canvas height.", min=0, unit="line"),
    P("area", "json", [0, 0, 1, 1], "[left, top, width, height] of the laid-out area, fractions of the canvas."),
    P("align", "enum", "center", "row / column: cross-axis alignment; grid: alignment inside the cell.",
      options=("start", "center", "end"), animatable=False),
    P("justify", "enum", "start", "row / column: distribution along the stack.",
      options=("start", "center", "end", "spaceBetween", "spaceAround", "spaceEvenly"), animatable=False),
    P("fill", "bool", False, "grid: children with a width / height (shapes, images, video, ...) take the cell size, "
      "groups and precomps scale to fit it. Always on for the split layouts.", animatable=False),
    P("reflow", "bool", False, "grid: children that are not on screen give up their cell (row / column always "
      "reflow).", animatable=False),
]

register("layer", "text", [
    P("text", "text", "", "The words to show. {{name}} puts in a value of the Composition Params form, {frame} and "
      "{time} the current frame number and seconds."),
    P("font", "string", "\"Inter\", sans-serif", "CSS font-family list; bundled: Inter, Bebas Neue, JetBrains Mono, Noto Sans SC, Noto Serif SC, Long Cang; a font file: \"input:fonts/<file>\"."),
    P("size", "number", 0.08, "Letter size as a fraction of the canvas height: 0.08 is 8 % of the height, 86 pixels "
      "on a 1080 pixel high film. With auto_fit on, fit_width limits it.", min=0, unit="font"),
    P("weight", "int", 400, "How bold the letters are: 400 is regular, 700 bold (100-900).", min=100, max=900),
    P("italic", "bool", False, "Slant the letters."),
    P("color", "fill", "#ffffff", "Colour of the text, or a gradient across it."),
    P("align", "enum", "center", "Line up several lines at the left, centre or right of the text.", options=TEXT_ALIGN, animatable=False),
    P("line_height", "number", 1.2, "Line height, multiple of the font size.", min=0, unit="times"),
    P("letter_spacing", "number", 0.0, "Letter spacing in em.", unit="em"),
    P("max_width", "number", 0.0, "Width at which the text breaks into a new line, fraction of the canvas width; 0 "
      "= it breaks only where you press Enter.", min=0, unit="w"),
    P("stroke_width", "number", 0.0, "Thickness of the outline, fraction of the canvas height; 0 = no outline.", min=0, unit="line"),
    P("stroke_color", "color", "#000000", "Colour of the outline; it shows when stroke_width is above 0."),
    P("shadow_color", "color", "", "Colour of the shadow; empty = no shadow. Move it with shadow_x and shadow_y or "
      "soften it with shadow_blur to see it."),
    P("shadow_blur", "number", 0.0, "Shadow blur, fraction of the canvas height.", min=0, unit="line"),
    P("shadow_x", "number", 0.0, "Shadow offset x, fraction of the canvas height.", unit="line"),
    P("shadow_y", "number", 0.0, "Shadow offset y, fraction of the canvas height.", unit="line"),
    P("background", "fill", "", "Colour of a box behind the text; empty = no box."),
    P("padding", "number", 0.0, "Space between the text and the edge of that box, fraction of the canvas height.", min=0, unit="line"),
    *TEXT_EXTRA,
], "A text. The box is as large as the text; position it with Transform.", script="kinds/text.js")

register("layer", "image", [
    P("src", "media", None, "Media reference of the image.", required=True, animatable=False),
    *BOX,
], "A still image in a box.", script="kinds/media.js")

register("layer", "video", [
    P("src", "media", None, "Media reference of the video.", required=True, animatable=False),
    *BOX[:3],
    P("trim_start", "number", 0.0, "Skip this many seconds at the beginning of the video.", min=0, animatable=False, unit="s"),
    P("loop", "bool", False, "Play the video again when the layer lasts longer than it.", animatable=False),
    P("audio", "bool", False, "Play the video's own sound in the film.", animatable=False),
    P("volume", "number", 1.0, "Loudness of the video's sound: 1 = as recorded, 0.5 = half.", min=0, animatable=False, unit="times"),
], "A video, frame-accurate under seeking. Without a duration the layer lasts as long as the source.",
    script="kinds/media.js")

register("layer", "shape", [
    P("shape", "enum", "rect", "The shape to draw.", options=SHAPES, animatable=False),
    P("width", "number", 0.2, "Width of the shape, fraction of the canvas width: 0.2 is a fifth of it.", min=0, unit="w"),
    P("height", "number", 0.2, "Height of the shape, fraction of the canvas height.", min=0, unit="h"),
    P("radius", "number", 0.0, "Corner radius of rect, fraction of the canvas height.", min=0, unit="line"),
    P("sides", "int", 6, "Polygon sides.", min=3, max=64),
    P("points", "int", 5, "Star points.", min=2, max=64),
    P("inner_radius", "number", 0.5, "Star inner radius, fraction of the outer one.", min=0, max=1, unit="share"),
    P("path", "string", "", "shape path: the outline as SVG path data in a box from 0,0 (top left) to 1,1 (bottom "
      "right)."),
    P("fill", "fill", "#ffffff", "Colour inside the shape, or a gradient; empty = only the outline."),
    P("stroke_width", "number", 0.0, "Thickness of the outline, fraction of the canvas height; 0 = no outline.", min=0, unit="line"),
    P("stroke_color", "fill", "#000000", "Colour of the outline, or a gradient; it shows when stroke_width is above "
      "0."),
    *SHAPE_EXTRA,
], "A vector shape drawn with SVG.", script="kinds/shape.js")

register("layer", "background", [
    P("fill", "fill", "#000000", "Colour of the whole canvas, or a gradient."),
], "Fills the canvas.", script="kinds/shape.js")

register("layer", "group", GROUP_LAYOUT, "Holds child layers; the chain applies to the group as one picture. "
         "Children times are relative to the group start. layout places the children in a grid or a row / column.",
         script="kinds/group.js", children=True)

register("layer", "sequence", [
    P("transitions", "transitions", [], "One {preset, duration, easing} per seam; missing seams cut.",
      animatable=False),
], "Plays its children one after the other; each child needs a duration. A transition overlaps the two "
   "children by its duration.", script="kinds/sequence.js", children=True)

register("layer", "precomp", [
    P("composition", "composition", None, "The nested composition.", required=True, animatable=False),
    P("values", "json", {}, "Param values for the nested composition.", animatable=False),
    P("fit", "enum", "contain", "How the nested canvas is scaled into this canvas.", options=FIT_MODES,
      animatable=False),
], "A composition used as one layer. Without a duration it lasts as long as the nested composition.",
    script="kinds/group.js")

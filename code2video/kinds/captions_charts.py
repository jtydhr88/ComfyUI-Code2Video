from .. import captions as cap
from .. import chartdata
from ..schema.constants import TEXT_ALIGN
from ..schema.registry import Param as P, register
from ..schema.validate import register_check
from ..schema.values import is_param_ref

PALETTE = ["#4cc9f0", "#f72585", "#ffd166", "#06d6a0", "#9b5de5", "#ff8c42", "#3a86ff", "#ef476f", "#8ac926",
           "#ffca3a"]
SANS = '"Inter", sans-serif'


def box_params(w=1.0, h=1.0):
    return [P("width", "number", w, "Box width, fraction of the canvas width.", min=0, unit="w"),
            P("height", "number", h, "Box height, fraction of the canvas height.", min=0, unit="h")]


def _number_format():
    return [
        P("decimals", "int", 0, "Digits after the decimal mark.", min=0, max=10),
        P("separator", "string", ",", "Sign between the thousands; empty = none. locale wins over it."),
        P("decimal_mark", "string", ".", "Sign before the decimals. locale wins over it."),
        P("locale", "string", "", "Write the number as a country does: en-US 1,234.5, de-DE 1.234,5, zh-CN and so "
          "on. Empty = use separator and decimal_mark."),
        P("prefix", "string", "", "Text before the number, e.g. $."),
        P("suffix", "string", "", "Text after the number, e.g. % or k."),
    ]


register("layer", "captions", [
    P("words", "json", None, "Words with times in seconds from the layer start: [{text, start, end, new_page?, keep?}]. "
      "new_page starts a new caption page at that word (SRT cues set it); keep puts the word on the line of the word "
      "before it when both fit on one line.", required=True, animatable=False),
    P("font", "string", SANS, "CSS font-family list; bundled: Inter, Bebas Neue, JetBrains Mono, EB Garamond, Nunito, "
      "Montserrat, Kaushan Script, Noto Sans SC, Noto Serif SC, Long Cang; a font file: \"input:fonts/<file>\"."),
    P("size", "number", 0.055, "Font size, fraction of the canvas height.", min=0, unit="font"),
    P("weight", "int", 700, "How bold the letters are: 400 is regular, 700 bold (100-900).", min=100, max=900),
    P("color", "color", "#ffffff", "Text colour."),
    P("highlight", "enum", "color", "How the spoken word is shown: none; color = the current word in "
      "highlight_color; karaoke = words fill with highlight_color as they are spoken; pop = the current word grows "
      "and takes highlight_color; marker = each word appears when spoken, wiped in with a highlighter bar behind "
      "it (lyric videos).", options=("none", "color", "karaoke", "pop", "marker"), animatable=False),
    P("highlight_color", "color", "#ffd60a", "Colour of the current (karaoke: spoken; marker: bar) words."),
    P("marker_colors", "json", [], "marker: a list of bar colours used in turn word by word, e.g. [\"#ffd60a\", "
      "\"#4cc9f0\"]; empty = highlight_color.",
      animatable=False),
    P("pop_scale", "number", 1.2, "pop: how much larger the spoken word gets, 1.2 = 20 % larger.", min=0, unit="times"),
    P("pop_from", "number", 1.0, "pop: scale the current word starts from when it is spoken (1 = grows from full size; "
      "0.7 = scales in from small).", min=0, unit="times"),
    P("leave", "enum", "page", "How a page leaves: page = all at once at its end; words = word by word in reading "
      "order, each fading out (marker: its letters first, then its bar) so the last one is gone at the page end.",
      options=("page", "words"), animatable=False),
    P("uppercase", "bool", False, "Show the captions in capital letters."),
    P("max_chars", "int", 32, "Most characters on a line; 0 = only max_width limits.", min=0),
    P("max_width", "number", 0.8, "Line width limit, fraction of the canvas width.", min=0, unit="w"),
    P("max_lines", "int", 2, "Lines per caption page; the next word starts a new page.", min=1, max=10),
    P("page_gap", "number", 0.8, "A pause longer than this (seconds) between words starts a new page.", min=0, unit="s"),
    P("linger", "number", 0.4, "Seconds a page stays after its last word unless the next page starts.", min=0, unit="s"),
    P("position", "enum", "bottom", "Where the caption block sits on the canvas.",
      options=("bottom", "center", "top"), animatable=False),
    P("margin", "number", 0.1, "Distance from the top or bottom edge, fraction of the canvas height.", min=0, unit="h"),
    P("align", "enum", "center", "Line alignment.", options=TEXT_ALIGN, animatable=False),
    P("line_height", "number", 1.25, "Line height, multiple of the font size.", min=0, unit="times"),
    P("letter_spacing", "number", 0.0, "Letter spacing in em.", unit="em"),
    P("stroke_width", "number", 0.0, "Outline width, fraction of the canvas height.", min=0, unit="line"),
    P("stroke_color", "color", "#000000", "Outline colour."),
    P("shadow_color", "color", "rgba(0,0,0,0.75)", "Shadow colour; empty for none."),
    P("shadow_blur", "number", 0.008, "Shadow blur, fraction of the canvas height.", min=0, unit="line"),
    P("background", "fill", "", "Colour of a box behind the captions; empty = no box."),
    P("padding", "number", 0.012, "Box padding, fraction of the canvas height.", min=0, unit="line"),
    P("radius", "number", 0.01, "Box corner radius, fraction of the canvas height.", min=0, unit="line"),
    P("key_words", "string", "", "Words to emphasise wherever they are spoken, separated by commas or lines: words or "
      "phrases (free shipping, 山雾茶), compared without case and punctuation. They are shown at key_scale in key_color.",
      animatable=False),
    P("key_color", "color", "#39e75f", "Colour of the key words, also while they are spoken (karaoke: the colour that "
      "fills them)."),
    P("key_scale", "number", 1.25, "Size of the key words, multiple of the text size.", min=0.1, animatable=False, unit="times"),
], "Captions from word timings, paged by line length and pauses, with the spoken word highlighted and key words emphasised. The layer covers "
   "the canvas; position places the block.", script="kinds/captions.js")

register("layer", "chart", [
    P("data", "json", None, "{labels: [...], series: [{name, values: [...], color?}]}: rows (labels) are "
      "categories, or time steps for a race.", required=True, animatable=False),
    P("steps", "json", [], "The data changing over time inside the chart: [{at, data, duration?, easing?}] in order "
      "of at (seconds from the layer start). From at, every value moves from the data shown before to this step's "
      "data over duration seconds (default 1; 0 = a cut) with easing (default easeInOutCubic); marks missing on one "
      "side grow from or shrink to 0, labels and series names switch halfway, the value axis follows unless min / max "
      "are set.", animatable=False),
    P("chart", "enum", "bar", "Chart kind. race = bar chart race over the labels as time steps; stacked = the "
      "series stacked in one bar per label; segments = one row per label with a bar of cells lit by the value "
      "(progress bars); gauge = a radial progress arc of the first value (sweep 360 = a ring); radar = one "
      "polygon per series over the labels as axes.",
      options=("bar", "hbar", "line", "area", "pie", "donut", "race", "stacked", "segments", "gauge", "radar"),
      animatable=False),
    *box_params(0.8, 0.6),
    P("colors", "json", PALETTE, "Colours of the bars, lines or slices, used in turn, as a list: [\"#4cc9f0\", "
      "\"#f72585\"].",
      animatable=False),
    P("font", "string", SANS, "CSS font-family list."),
    P("font_size", "number", 0.028, "Label size, fraction of the canvas height.", min=0, unit="font"),
    P("text_color", "color", "#ffffff", "Label colour."),
    P("axis_color", "color", "rgba(255,255,255,0.6)", "Axis line colour."),
    P("grid_color", "color", "rgba(255,255,255,0.15)", "Grid line colour; empty for none."),
    P("axis", "bool", True, "Draw the axes and their tick labels."),
    P("labels", "bool", True, "Draw category labels."),
    P("values", "bool", True, "Draw value labels."),
    P("legend", "bool", False, "Draw a legend (series names, or pie slices)."),
    P("min", "number", None, "Value axis minimum; unset = 0 or the data minimum if lower."),
    P("max", "number", None, "Value axis maximum; unset = from the data."),
    *_number_format(),
    P("entrance", "enum", "grow", "Entrance: grow = all marks grow together; draw = marks drawn one after the "
      "other (lines trace); count = grow while value labels count up; none.",
      options=("grow", "draw", "count", "none"), animatable=False),
    P("entrance_duration", "number", 1.0, "Entrance length in seconds.", min=0, animatable=False, unit="s"),
    P("easing", "easing", "easeOutCubic", "Entrance easing.", animatable=False),
    P("progress", "number", None, "Entrance progress 0-1 instead of the timed entrance; animate it for any curve.",
      min=0, max=1, unit="share"),
    P("bar_radius", "number", 0.004, "Bar corner radius, fraction of the canvas height.", min=0, unit="line"),
    P("bar_gap", "number", 0.25, "Gap between bars, fraction of a slot.", min=0, max=0.95, unit="share"),
    P("line_width", "number", 0.005, "Line width, fraction of the canvas height.", min=0, unit="line"),
    P("dots", "bool", True, "Dots on line points."),
    P("inner_radius", "number", 0.55, "Donut hole, fraction of the radius.", min=0, max=0.95, unit="share"),
    P("top_n", "int", 8, "race: number of bars shown at once.", min=1, max=50),
    P("period", "number", 1.0, "race: seconds each step of the data (year, month) lasts.", min=0.01, animatable=False, unit="s"),
    P("period_position", "enum", "bottom", "Race: where the current label (year) is shown: bottom = large and faint "
      "in the lower right; top = solid in the upper right, above the bars; none.",
      options=("bottom", "top", "none"), animatable=False),
    P("highlight", "int", -1, "Which bar, point, slice or row to highlight, counted from 0; -1 = none. In a race: "
      "the place whose bar takes highlight_color, 0 = the leader.", min=-1,
      animatable=False),
    P("highlight_series", "int", 0, "With several lines or bar colours: which one holds the highlighted mark, "
      "counted from 0.", min=0, animatable=False),
    P("highlight_at", "number", 0.0, "Seconds after the layer start when the highlight and its tooltip appear.",
      min=0, animatable=False, unit="s"),
    P("highlight_color", "color", "#ffd166", "Colour of the highlighted mark; empty keeps its colour."),
    P("dim_others", "number", 0.4, "Opacity of the other marks while highlighted.", min=0, max=1, unit="share"),
    P("tooltip", "string", "{label}: {value}", "Tooltip over the highlighted mark ({label}, {value}, {series}); "
      "empty for none."),
    P("tooltip_fill", "fill", "#ffffff", "Tooltip background."),
    P("tooltip_color", "color", "#111111", "Tooltip text colour."),
    P("cells", "int", 20, "Segments: cells per row.", min=1, max=200, animatable=False),
    P("cell_gap", "number", 0.2, "Segments: gap between cells, fraction of a cell.", min=0, max=0.9, unit="share"),
    P("cell_color", "color", "rgba(255,255,255,0.15)", "Segments: colour of unlit cells."),
    P("start_angle", "number", -135.0, "Gauge: start angle in degrees, 0 = up, clockwise.", animatable=False, unit="deg"),
    P("sweep", "number", 270.0, "Gauge: arc length in degrees (360 = a full ring).", min=1, max=360,
      animatable=False, unit="deg"),
    P("track_color", "color", "rgba(255,255,255,0.15)", "Gauge: colour of the empty track; radar: grid colour."),
], "A chart drawn with SVG: bar, horizontal bar, line, area, pie, donut, or a bar chart race over time. Every frame "
   "is computed from the time alone.", script="kinds/chart.js")

register("layer", "counter", [
    P("from", "number", 0.0, "Start value."),
    P("to", "number", 100.0, "End value."),
    P("value", "number", None, "Shown instead of the count when set; animate it (Animate params.value) for any "
      "curve."),
    P("count_duration", "number", 1.5, "Seconds the count takes; 0 = the whole layer.", min=0, animatable=False, unit="s"),
    P("delay", "number", 0.0, "Seconds after the layer start before counting.", min=0, animatable=False, unit="s"),
    P("easing", "easing", "easeOutCubic", "Count easing.", animatable=False),
    *_number_format(),
    P("tabular", "bool", True, "Give every digit the same width, so the number does not jitter while it counts."),
    P("style", "enum", "plain", "plain: the number changes in place; roll: every digit rolls like a mileage "
      "counter; flap: every digit is a card that flips, as on a departure board.", options=("plain", "roll", "flap"), animatable=False),
    P("digits", "int", 0, "Least number of integer digits, padded with zeros (2 shows 7 as 07).", min=0, max=20,
      animatable=False),
    P("rounding", "enum", "nearest", "plain: nearest rounds the count to the shown decimals; reached shows the last "
      "value the count has passed (a clock counting 0 to 10 shows 9 until it reaches 10). roll and flap always show "
      "the value reached.", options=("nearest", "reached"), animatable=False),
    P("roll_time", "number", 1.0, "roll / flap: fraction of each one-unit step over which a digit moves (1 = "
      "continuously, 0.3 = it snaps over the last 30 %).", min=0.01, max=1, animatable=False, unit="share"),
    P("card_color", "fill", "#1d1f27", "flap: card colour, or a gradient over the whole card (e.g. a lighter top half "
      "and a darker bottom half)."),
    P("card_gap", "number", 0.06, "flap: space between cards, fraction of the font size.", min=0, unit="share"),
    P("card_radius", "number", 0.08, "flap: card corner radius, fraction of the font size.", min=0, unit="share"),
    P("text", "string", "", "roll / flap: letters instead of the number, one cell per character, each stepping "
      "through characters from its from_text character to its own (a split-flap board); from / to are ignored.",
      animatable=False),
    P("from_text", "string", "", "text: the characters the cells show before they step; empty = the first of "
      "characters.", animatable=False),
    P("characters", "string", " ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789:.-/", "text: the order the cells step "
      "through; it wraps round.", animatable=False),
    P("step_time", "number", 0.06, "text: seconds per character step.", min=0.001, animatable=False, unit="s"),
    P("stagger", "number", 0.05, "text: seconds between the starts of neighbouring cells, left to right.",
      animatable=False, unit="s"),
    P("font", "string", SANS, "CSS font-family list."),
    P("size", "number", 0.15, "Font size, fraction of the canvas height.", min=0, unit="font"),
    P("weight", "int", 700, "How bold the letters are: 400 is regular, 700 bold (100-900).", min=100, max=900),
    P("color", "color", "#ffffff", "Text colour."),
    P("letter_spacing", "number", 0.0, "Letter spacing in em.", unit="em"),
    P("shadow_color", "color", "", "Shadow colour; empty for none."),
    P("shadow_blur", "number", 0.0, "Shadow blur, fraction of the canvas height.", min=0, unit="line"),
], "A number counting from one value to another, formatted with separators, prefix and suffix.",
    script="kinds/counter.js")


def _checker(name, fn):
    def run(v, obj, path, layer):
        val = (obj.get("params") or {}).get(name)
        if val is None or is_param_ref(val) or (isinstance(val, str) and "{{" in val):
            return
        for e in fn(val)[:20]:
            v.err(f"{path}.params.{name}", e)
    return run


def _chart_fields(v, comp, path, _):
    fields = comp.get("params") if isinstance(comp.get("params"), dict) else {}

    def walk(layers, at):
        for i, lyr in enumerate(layers if isinstance(layers, list) else []):
            if not isinstance(lyr, dict):
                continue
            data = (lyr.get("params") or {}).get("data") if lyr.get("kind") == "chart" else None
            name = data["$param"] if is_param_ref(data) else None
            field = fields.get(name)
            if isinstance(field, dict) and chartdata.check(field.get("default")):
                v.err(f"{at}[{i}].params.data", f"the form value {name!r} is no chart data, which is {{labels: [...], series: [{{name, values}}]}}.",
                      "for a table pasted in the form, link data to the data or totals output of a Table node (C2V_Table), and its text to a "
                      f"Form Value node (C2V_FormValue) with name {name}")
            walk(lyr.get("children"), f"{at}[{i}].children")
    walk(comp.get("layers"), f"{path}.layers".lstrip("."))


register_check("layer", "captions", _checker("words", cap.check))
register_check("composition", "composition", _chart_fields)
_chart_data, _chart_steps = _checker("data", chartdata.check), _checker("steps", chartdata.check_steps)
register_check("layer", "chart", lambda v, obj, path, layer: (_chart_data(v, obj, path, layer),
                                                              _chart_steps(v, obj, path, layer)))

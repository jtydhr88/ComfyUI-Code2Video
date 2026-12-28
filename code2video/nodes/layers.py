from __future__ import annotations

from comfy_api.latest import io
from PIL import ImageColor
from pygments import lex
from pygments.lexers import get_lexer_by_name, guess_lexer
from pygments.styles import get_style_by_name
from pygments.token import Token

from ..input_files import file_widget
from ..media import SEQUENCE, MediaError, probe_video, sequence_files, sequence_video
from ..schema.constants import SHAPES
from ..schema.markup import escape
from .common import (CAT, Layer, NothingYet, empty_layer, image_ref, layer_out, norm_src, number, param_input, parse_fill, parse_json,
                     resolver, src_mtime, timing_inputs, video_ref)
from .kindparams import FontNode, font_inputs, take_font

TEXT_PARAMS = ["weight", "italic", "align", "line_height", "letter_spacing", "max_width", "stroke_width",
               "stroke_color", "shadow_color", "shadow_blur", "shadow_x", "shadow_y", "background", "padding",
               "caret", "caret_color", "caret_blink", "variation", "font_features", "path", "path_offset", "path_loop",
               "path_shift", "auto_fit", "fit_width"]
SHAPE_PARAMS = ["width", "height", "radius", "sides", "points", "inner_radius", "path", "stroke_width", "stroke_color",
                "trim_start", "trim_end", "trim_offset", "trim_mode", "dash", "dash_offset", "taper_start", "taper_end",
                "taper_profile", "line_cap", "line_join", "text", "font", "font_size", "weight", "letter_spacing"]
SHAPE_STYLE_PARAMS = ["stroke_style", "fill_style", "hatch_angle", "hatch_gap", "hatch_width", "seed", "boil"]
BOX = ["width", "height", "fit", "radius"]
VIDEO_PARAMS = ["trim_start", "loop", "audio", "volume"]
ADVANCED = {"stroke_width", "stroke_color", "shadow_color", "shadow_blur", "shadow_x", "shadow_y", "background", "padding",
            "letter_spacing", "line_height", "italic", "sides", "points", "inner_radius", "path", "radius", "volume",
            "caret_color", "caret_blink", "variation", "font_features", "path_offset", "path_loop", "path_shift", "fit_width",
            "trim_offset", "trim_mode", "dash", "dash_offset", "taper_start", "taper_end", "taper_profile", "line_cap",
            "line_join", "text", "font", "font_size", "hatch_angle", "hatch_gap", "hatch_width", "seed", "boil",
            "weight", "auto_fit"}
JSON_INPUTS = {"variation", "dash", "taper_profile"}
PATH_WIDGETS = {"text": {"widgetType": "C2V_PATH", "pathSpace": "canvas"},
                "shape": {"widgetType": "C2V_PATH", "pathSpace": "shape"}}


def _parse(kw: dict) -> dict:
    for k in ("background", "stroke_color", "color", "fill"):
        if isinstance(kw.get(k), str):
            kw[k] = parse_fill(kw[k])
    for k in JSON_INPUTS & set(kw):
        if isinstance(kw[k], str):
            kw[k] = parse_json(kw[k], k, None)
            if kw[k] is None:
                del kw[k]
    return kw


def _still(p: dict) -> dict:
    drawn = p.get("stroke_style", "solid") != "solid" or p.get("fill_style", "solid") != "solid"
    return p if drawn else {k: v for k, v in p.items() if k != "seed"}


def _optional(kind: str, names: list[str]) -> list:
    return [param_input("layer", kind, n, optional=True, advanced=n in ADVANCED and (kind, n) != ("shape", "stroke_width") or None,
                        widget=PATH_WIDGETS.get(kind) if n == "path" else None) for n in names]


class TextLayer(FontNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_TextLayer", display_name="Text Layer", category=f"{CAT}/Layers",
            description="Text on the canvas: size, font, colour, outline, shadow, a box behind it, a curve to run along. Place it with "
                        "Transform, bring it in with Enter or Text Animator.",
            inputs=[param_input("layer", "text", "text", default="Hello"), param_input("layer", "text", "size"),
                    param_input("layer", "text", "color"), *font_inputs(), *_optional("text", TEXT_PARAMS),
                    *timing_inputs(), *_optional("text", ["markup"])],
            outputs=[Layer.Output("layer")])

    @classmethod
    def execute(cls, text, size, color, start=0.0, duration=0.0, **kw) -> io.NodeOutput:
        take_font(kw)
        return io.NodeOutput(layer_out("text", _parse({"text": text, "size": size, "color": color, **kw}), start,
                                       duration))


class ShapeLayer(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_ShapeLayer", display_name="Shape Layer", category=f"{CAT}/Layers",
            description="A shape: rectangle, ellipse, polygon, star, line, your own outline or letters, solid or hand-drawn "
                        "(pencil, crayon or chalk outlines, hatched fills). An outline shows when stroke_width is above 0.",
            inputs=[io.Combo.Input("shape", options=[s for s in SHAPES if s != "math"], default="rect",
                                   tooltip="The shape to draw: path takes the outline from path, text the letters from text."),
                    param_input("layer", "shape", "fill"), *_optional("shape", SHAPE_PARAMS), *timing_inputs(), *_optional("shape", SHAPE_STYLE_PARAMS)],
            outputs=[Layer.Output("layer")])

    @classmethod
    def execute(cls, shape, fill, start=0.0, duration=0.0, **kw) -> io.NodeOutput:
        if shape == "text" and not str(kw.get("text", "")).strip():
            raise NothingYet("shape text draws the words in text, and text is empty")
        return io.NodeOutput(layer_out("shape", _still(_parse({"shape": shape, "fill": fill, **kw})), start, duration))


class BackgroundLayer(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_BackgroundLayer", display_name="Background Layer", category=f"{CAT}/Layers",
            description="Fills the canvas with a colour or a gradient.",
            inputs=[param_input("layer", "background", "fill", default="#101820"), *timing_inputs()],
            outputs=[Layer.Output("layer")])

    @classmethod
    def execute(cls, fill, start=0.0, duration=0.0) -> io.NodeOutput:
        return io.NodeOutput(layer_out("background", {"fill": parse_fill(fill)}, start, duration))


class ImageLayer(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_ImageLayer", display_name="Image Layer", category=f"{CAT}/Layers",
            description="A still picture, connected or from a file, in a box on the canvas. With neither it draws nothing: a place "
                        "to fill later, which Check Composition names.",
            inputs=[io.Image.Input("image", optional=True, tooltip="The picture; of several the first is shown."),
                    io.Mask.Input("mask", optional=True, tooltip="Which parts of the picture are see-through, as Load Image gives it."),
                    io.String.Input("src", default="", optional=True,
                                    tooltip="A picture from ComfyUI's input folder, shown when nothing is connected to image.", extra_dict=file_widget("image")),
                    *_optional("image", BOX), *timing_inputs()],
            outputs=[Layer.Output("layer")])

    @classmethod
    def execute(cls, start=0.0, duration=0.0, image=None, mask=None, src="", **kw) -> io.NodeOutput:
        if image is not None:
            ref = image_ref(image, mask)
        elif src.strip():
            ref = norm_src(src)
            resolver().resolve(ref)
        else:
            return io.NodeOutput(empty_layer(start, duration, kw))
        return io.NodeOutput(layer_out("image", {"src": ref, **kw}, start, duration))

    @classmethod
    def fingerprint_inputs(cls, src="", image=None, mask=None, **kw):
        return None if image is not None else src_mtime(src)


class VideoLayer(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_VideoLayer", display_name="Video Layer", category=f"{CAT}/Layers",
            description="A video clip, connected or from a file. With neither it draws nothing: a place to fill later, which Check "
                        "Composition names. With duration 0 it plays to its own end. Where the clip itself is see-through "
                        "(ProRes 4444 .mov, VP8 / VP9 .webm with alpha, PNG or Animation .mov) the layers below show. "
                        "Numbered pictures in src (plates/frame_%04d.png) play as a clip at fps.",
            inputs=[io.Video.Input("video", optional=True, tooltip="The clip."),
                    io.String.Input("src", default="", optional=True,
                                    tooltip="A clip from ComfyUI's input folder, played when nothing is connected to video; or "
                                            "numbered pictures (plates/frame_%04d.png), played at fps.", extra_dict=file_widget("video")),
                    *_optional("video", BOX[:3]), *_optional("video", VIDEO_PARAMS),
                    io.Mask.Input("mask", optional=True,
                                  tooltip="Cuts something out of the clip: one mask for each of its frames, white = shown, as "
                                          "segmentation and background removal nodes give."),
                    io.Video.Input("mask_video", optional=True,
                                   tooltip="The same cut-out as a black and white video, white = shown; used when no mask is "
                                           "connected."),
                    io.Boolean.Input("mask_invert", default=False, optional=True,
                                     tooltip="Swap what is shown and what is cut away."),
                    *timing_inputs(),
                    number("fps", 24.0, "Numbered pictures in src: how many are shown a second. A clip keeps its own speed.", "fps", 0.001),
                    io.Combo.Input("alpha", options=["straight", "premultiplied"], default="straight", optional=True,
                                   tooltip="Numbered pictures in src with see-through parts: straight for ordinary PNGs; "
                                           "premultiplied when their soft edges look dark (as some 3D programs save them).")],
            outputs=[Layer.Output("layer")])

    @classmethod
    def execute(cls, start=0.0, duration=0.0, video=None, src="", mask=None, mask_video=None, mask_invert=False,
                fps=24.0, alpha="straight", **kw) -> io.NodeOutput:
        if video is not None:
            ref = video_ref(video)
        elif src.strip():
            ref = norm_src(src)
            if SEQUENCE.search(ref):
                ref = sequence_video(resolver(), ref, fps, alpha == "premultiplied")
        else:
            return io.NodeOutput(empty_layer(start, duration, kw))
        path = resolver().resolve(ref)
        info = probe_video(path)
        if not duration and not kw.get("loop"):
            duration = max(info["duration"] - kw.get("trim_start", 0.0), 1e-3)
        out = layer_out("video", {"src": ref, **kw}, start, duration)
        from .handoff import matte_entry
        m = matte_entry(info["fps"], mask, mask_video, mask_invert)
        if m is not None:
            out["chain"].append(m)
        return io.NodeOutput(out)

    @classmethod
    def fingerprint_inputs(cls, src="", video=None, **kw):
        if video is None and SEQUENCE.search(norm_src(src)):
            try:
                files = sequence_files(resolver(), norm_src(src))[1]
            except MediaError:
                return None
            return len(files), max(f.stat().st_mtime_ns for f in files)
        return None if video is not None else src_mtime(src)


LANGUAGES = ["auto", "python", "javascript", "typescript", "tsx", "jsx", "json", "bash", "rust", "go", "c", "cpp",
             "csharp", "java", "kotlin", "swift", "ruby", "php", "lua", "sql", "html", "xml", "css", "scss", "yaml",
             "toml", "markdown", "glsl", "dockerfile", "diff", "text"]
THEMES = ["abap", "algol", "algol_nu", "arduino", "autumn", "borland", "bw", "colorful", "default", "dracula", "emacs",
          "friendly", "friendly_grayscale", "fruity", "github-dark", "gruvbox-dark", "gruvbox-light", "igor", "inkpot",
          "lilypond", "lovelace", "manni", "material", "monokai", "murphy", "native", "nord", "nord-darker", "one-dark",
          "paraiso-dark", "paraiso-light", "pastie", "perldoc", "rainbow_dash", "rrt", "sas", "solarized-dark",
          "solarized-light", "staroffice", "stata-dark", "stata-light", "tango", "trac", "vim", "vs", "xcode", "zenburn"]


def _hex(c: str | None) -> str | None:
    return None if not c or c == "inherit" else c if c.startswith("#") else "#" + c


def highlight(code: str, language: str, theme: str, numbers: bool) -> tuple[str, str, str]:
    style = get_style_by_name(theme)
    code = code.expandtabs(4).rstrip("\n")
    lexer = guess_lexer(code) if language == "auto" else get_lexer_by_name(language)
    color = _hex(style.style_for_token(Token.Text)["color"]) or \
        ("#000000" if sum(ImageColor.getrgb(style.background_color)) > 384 else "#ffffff")
    lines: list[list] = [[]]
    for ttype, value in lex(code, lexer):
        while not style.styles_token(ttype):
            ttype = ttype.parent
        s = style.style_for_token(ttype)
        a = tuple((k, v) for k, v in (("color", _hex(s["color"])), ("weight", "700" if s["bold"] else None),
                                       ("italic", "true" if s["italic"] else None),
                                       ("underline", "true" if s["underline"] else None),
                                       ("background", _hex(s["bgcolor"]))) if v and not (k == "color" and v == color))
        for k, part in enumerate(value.split("\n")):
            if k:
                lines.append([])
            if not part:
                continue
            pa = () if part.isspace() else a
            if lines[-1] and lines[-1][-1][0] == pa:
                lines[-1][-1][1].append(part)
            else:
                lines[-1].append((pa, [part]))
    while len(lines) > 1 and not lines[-1]:
        lines.pop()
    body = ["".join(("<span " + " ".join(f'{k}="{v}"' for k, v in a) + ">" if a else "") + escape("".join(t)) +
                    ("</span>" if a else "") for a, t in ln) for ln in lines]
    if numbers:
        w = len(str(len(body)))
        dim = _hex(style.line_number_color) or color + "80"
        body = [f'<span color="{dim}">{str(i + 1).rjust(w)}  </span>{ln}' for i, ln in enumerate(body)]
    return "\n".join(body), color, style.background_color


class SourceCode(FontNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_SourceCode", display_name="Source Code", category=f"{CAT}/Layers",
            description="Program code in the colours of a code editor, on the theme's background. Reveal it line by line or token by token with a Text "
                        "Animator (split line / word / char) or an enter typewriter.",
            inputs=[io.String.Input("code", default="def hello(name):\n    return f\"Hello, {name}!\"", multiline=True,
                                    tooltip="The code to show."),
                    io.Combo.Input("language", options=LANGUAGES, default="python", tooltip="Its language, which decides the colours; auto guesses it."),
                    io.Combo.Input("theme", options=THEMES, default="github-dark",
                                   tooltip="Colours of the code and of the box behind it."),
                    param_input("layer", "text", "size", default=0.035),
                    io.Boolean.Input("line_numbers", default=True, optional=True, tooltip="Number the lines at the left."),
                    param_input("layer", "text", "line_height", default=1.5, optional=True),
                    param_input("layer", "text", "padding", default=0.03, optional=True),
                    *font_inputs("JetBrains Mono"), *timing_inputs()],
            outputs=[Layer.Output("layer")])

    @classmethod
    def execute(cls, code, language, theme, size, line_numbers=True, line_height=1.5, padding=0.03, start=0.0,
                duration=0.0, **kw) -> io.NodeOutput:
        if language not in LANGUAGES or theme not in THEMES:
            raise ValueError(f"Source Code: unknown language {language!r} or theme {theme!r}")
        text, color, background = highlight(code, language, theme, line_numbers)
        return io.NodeOutput(layer_out("text", {
            "text": text, "markup": True, "size": size, "color": color, "background": background, "align": "left",
            "line_height": line_height, "padding": padding,
            "font": take_font({"font": "JetBrains Mono", **kw})["font"]}, start, duration))


class MathLayer(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_MathLayer", display_name="Math Layer", category=f"{CAT}/Layers",
            description="A formula written in LaTeX, clean or hand-drawn (pencil, crayon or chalk strokes, hatch fills): draw it on "
                        "with the draw preset or trim_end, colour a term with \\textcolor{c}{...}, and give a term its own "
                        "layer by marking it \\class{name}{...} and setting part.",
            inputs=[io.String.Input("latex", default="e^{i\\pi} + 1 = 0", multiline=True,
                                    tooltip="LaTeX. {{name}} puts in a value of the Composition Params form, as in a Text Layer: 2 \\times {{angle}}^\\circ."),
                    param_input("layer", "shape", "font_size", default=0.08),
                    param_input("layer", "shape", "fill"),
                    param_input("layer", "shape", "part", optional=True),
                    *_optional("shape", ["stroke_width", "stroke_color", "trim_start", "trim_end", "trim_mode", "line_cap",
                                         "line_join"]),
                    *timing_inputs(),
                    *_optional("shape", ["trim_offset", "dash", "dash_offset", "taper_start", "taper_end", "taper_profile",
                                         *SHAPE_STYLE_PARAMS])],
            outputs=[Layer.Output("layer")])

    @classmethod
    def execute(cls, latex, font_size, fill, start=0.0, duration=0.0, **kw) -> io.NodeOutput:
        if not latex.strip():
            raise NothingYet("latex is empty: write a formula into it")
        return io.NodeOutput(layer_out("shape", _parse({"shape": "math", "text": latex, "font_size": font_size,
                                                        "fill": fill, **_still(kw)}), start, duration, names={"text": "latex"}))


NODES = [TextLayer, ShapeLayer, BackgroundLayer, ImageLayer, VideoLayer, SourceCode, MathLayer]

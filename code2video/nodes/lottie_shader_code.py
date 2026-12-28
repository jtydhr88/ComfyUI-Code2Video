from __future__ import annotations

import json
import re

from comfy_api.latest import io

from ..input_files import file_widget
from ..kinds.lottie_shader_code import MAX_TEXTURES
from .common import (CAT, Layer, NothingYet, image_ref, layer_out, norm_src, ordered, param_input, parse_json, resolver, src_mtime,
                     timing_inputs)
from .kindparams import optional, with_keyframes


def _files(text: str) -> list[str]:
    return [norm_src(s) for s in re.split(r"[\n,]", text or "") if s.strip()]


class LottieLayer(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_LottieLayer", display_name="Lottie Layer", category=f"{CAT}/Layers",
            description="A Lottie animation: a small drawn animation saved as a .json file. With duration 0 it plays once, or to "
                        "the end of the film when loop is on.",
            inputs=[io.String.Input("src", default="", optional=True,
                                    tooltip="The .json file, from ComfyUI's input folder.", extra_dict=file_widget("lottie")),
                    io.String.Input("json", default="", multiline=True, optional=True,
                                    tooltip="Or the text of that file, pasted here; used when src is empty."),
                    *optional("lottie", ["width", "height", "fit", "speed", "loop", "segment_start", "segment_end"],
                          {"segment_start", "segment_end", "fit"}),
                    *timing_inputs()],
            outputs=[Layer.Output("layer")])

    @classmethod
    def execute(cls, src="", json="", start=0.0, duration=0.0, **kw) -> io.NodeOutput:
        r = resolver()
        if src.strip():
            ref = norm_src(src)
            data = _load_lottie(r.resolve(ref).read_text(encoding="utf-8"), ref)
        elif json.strip():
            data = _load_lottie(json, "json input")
            ref = r.store_bytes(json.strip().encode("utf-8"), "json")
        else:
            raise NothingYet("choose a Lottie file in src, or paste its text into json")
        if not duration and not kw.get("loop", True):
            fr, ip, op = float(data["fr"]), float(data.get("ip", 0)), float(data["op"])
            a = max(kw.get("segment_start", 0.0), ip)
            b = min(kw["segment_end"], op) if kw.get("segment_end") else op
            duration = max(b - a, 1) / fr / kw.get("speed", 1.0)
        return io.NodeOutput(layer_out("lottie", {"src": ref, **kw}, start, duration))

    @classmethod
    def fingerprint_inputs(cls, src="", json="", **kw):
        return src_mtime(src) if src.strip() else None


def _load_lottie(text: str, what: str) -> dict:
    data = parse_json(text, f"Lottie {what}")
    if not isinstance(data, dict) or not all(k in data for k in ("fr", "op", "layers")):
        raise ValueError(f"Lottie {what}: not a Lottie animation (needs fr, op, layers)")
    return data


def _images_in(n: int, tip: str):
    return io.Autogrow.Input("images", optional=True, template=io.Autogrow.TemplatePrefix(
        io.Image.Input("image"), prefix="image", min=0, max=n), tooltip=tip)


class ShaderLayer(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_ShaderLayer", display_name="Shader Layer", category=f"{CAT}/Layers",
            description="A moving pattern: one of the presets, or your own GLSL ES 3.00 fragment shader. It has "
                        "the names of core's GLSL Shader node (v_texCoord, u_resolution, u_image0-15, fragColor0) plus u_time, "
                        "u_frame, u_fps, u_duration; Shadertoy mainImage() also runs. A mistake in the code stops "
                        "the render and names the line.",
            inputs=[io.String.Input("code", multiline=True, default="", extra_dict={"widgetType": "C2V_CODE"},
                                    tooltip="Your own shader, drawn in place of the preset; empty = the preset."),
                    param_input("layer", "shader", "preset"),
                    io.String.Input("uniforms", default="", multiline=True, optional=True,
                                    tooltip="Settings of the pattern, e.g. {\"speed\": 0.5, \"color1\": \"#ff0000\"}; those left out keep "
                                            "their usual value. \"keys: 0: 0.2; 3: 1 easeInOutSine\" as a value changes it over time. In "
                                            "your own code a setting is called u_<name>."),
                    _images_in(MAX_TEXTURES, "Pictures for your own shader: u_image0, u_image1, ... in order."),
                    *optional("shader", ["width", "height"]), *timing_inputs()],
            outputs=[Layer.Output("layer")])

    @classmethod
    def execute(cls, code, preset, uniforms="", images=None, start=0.0, duration=0.0, **kw) -> io.NodeOutput:
        u = with_keyframes(parse_json(uniforms, "uniforms", {}))
        if not isinstance(u, dict):
            raise ValueError("Shader Layer: uniforms must be a JSON object {name: value}")
        params = {"code": code, "preset": preset, "uniforms": u, "images": [image_ref(img) for img in ordered(images)],
                  **kw}
        return io.NodeOutput(layer_out("shader", params, start, duration))


class CodeLayer(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_CodeLayer", display_name="Code Layer", category=f"{CAT}/Layers",
            description="Draws one layer with JavaScript: renderAt(t, params) paints the 2D canvas "
                        "document.getElementById('stage') (sized to the layer). Runs in a sandbox without files or "
                        "network. Same t and params must give the same picture: the renderer draws frames in several "
                        "orders and compares. Put colours, words and amounts in params, where a person can change them. "
                        "three.js, WebGL and HTML documents render in Chrome.",
            inputs=[io.String.Input("code", multiline=True, tooltip="The program that draws the layer.",
                                    default="function renderAt(t, params) {\n  const c = document.getElementById('stage'), "
                                            "g = c.getContext('2d');\n  g.clearRect(0, 0, c.width, c.height);\n  "
                                            "g.fillStyle = params.color || '#7fe9ff';\n  g.beginPath();\n  "
                                            "g.arc(c.width / 2 + Math.sin(t * 2) * c.width / 3, c.height / 2, "
                                            "c.height / 8, 0, 7);\n  g.fill();\n}\n"),
                    io.String.Input("params", default="{}", multiline=True, optional=True,
                                    tooltip="Colours, words and amounts for the code, e.g. {\"color\": \"#ff8800\"}, which reads them as "
                                            "params.color; \"keys: 0: 0; 2: 1\" as a value changes it over time."),
                    param_input("layer", "code", "three", optional=True),
                    _images_in(100, "Pictures for the code: g.drawImage(assets[0], ...)."),
                    io.String.Input("files", default="", optional=True, advanced=True,
                                    tooltip="More files from ComfyUI's input folder for the code, one per line; in assets they come "
                                            "after the connected pictures.", extra_dict=file_widget("any", many=True)),
                    *optional("code", ["width", "height"]), *timing_inputs()],
            outputs=[Layer.Output("layer")])

    @classmethod
    def execute(cls, code, params="{}", images=None, files="", start=0.0, duration=0.0, **kw) -> io.NodeOutput:
        if not code.strip():
            raise NothingYet("code is empty: write the program that draws the layer")
        pv = with_keyframes(parse_json(params, "params", {}))
        if not isinstance(pv, dict):
            raise ValueError("Code Layer: params must be a JSON object")
        refs = [image_ref(img) for img in ordered(images)] + _files(files)
        r = resolver()
        for ref in refs:
            r.resolve(ref)
        out = {"code": code, "params": pv, **kw, "assets": refs}
        return io.NodeOutput(layer_out("code", out, start, duration))

    @classmethod
    def fingerprint_inputs(cls, files="", **kw):
        return json.dumps([src_mtime(f) for f in re.split(r"[\n,]", files or "") if f.strip()]) if files.strip() else None


NODES = [LottieLayer, ShaderLayer, CodeLayer]

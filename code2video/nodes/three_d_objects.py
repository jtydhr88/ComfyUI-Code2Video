from __future__ import annotations

import os
import tempfile
from pathlib import Path

from comfy_api.latest import io

from ..fonts import bundled
from ..input_files import file_widget
from ..kinds.core_3d import GROUPED, LAYOUTS, MATERIALS, MODEL_SURFACES, SHADINGS, SHAPES_3D, SURFACES
from ..schema import registry
from .common import NothingYet, Object3D, image_ref, norm_src, ordered, param_input, parse_json, resolver, seed_input, src_mtime, video_ref
from .three_d_inputs import (CAT3, _f, _finish, _finish_inputs, _light_path, _light_path_inputs, _name_input, _nums, _obj, _placement, _placement_inputs, _toon,
                             _toon_inputs, _xyz)
from .kindparams import FontNode

FILE_TYPES = [io.File3DAny, io.File3DGLB, io.File3DGLTF, io.File3DFBX, io.File3DOBJ, io.File3DSTL, io.File3DPLY]


def _model_ref(model_3d) -> str:
    r = resolver()
    src = model_3d.get_source()
    if isinstance(src, str) and os.path.isfile(src):
        return r.ref_for_path(src)
    fmt = (model_3d.format or "glb").lower()
    fd, tmp = tempfile.mkstemp(prefix="c2v-model-", suffix=f".{fmt}")
    os.close(fd)
    try:
        Path(tmp).write_bytes(model_3d.get_bytes())
        return r.store_file(tmp)
    finally:
        Path(tmp).unlink(missing_ok=True)


class Model3D(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_3DModel", display_name="3D Model", category=CAT3,
            description="A model file (GLB, GLTF, BLEND, ABC, USD, VDB, FBX, OBJ, STL, PLY) for a 3D Scene, connected or from a file, "
                        "with the animation it brings and, from Blender, Alembic, USD and OpenVDB files, the shapes that change over time.",
            inputs=[io.MultiType.Input(io.File3DAny.Input("model_3d", optional=True, tooltip="The model, from Load "
                                                                                             "3D or a node that "
                                                                                             "makes one."), types=FILE_TYPES),
                    io.String.Input("src", default="", optional=True,
                                    tooltip="A model from ComfyUI's input folder, used when nothing is connected to "
                                            "model_3d.", extra_dict=file_widget("model")),
                    io.Load3DModelInfo.Input("model_info", optional=True, advanced=True,
                                             tooltip="Place, turn and size as set in a 3D viewer, in place of "
                                                     "position, rotation and scale; its animation is used when "
                                                     "animation is empty."),
                    io.Int.Input("model_index", default=0, min=0, max=999, optional=True, advanced=True,
                                 tooltip="With several models in model_info: which one, 0 = the first."),
                    *_placement_inputs(),
                    _f("fit", 0.0, "Brings the model to this size, centred, in scene units, whatever size it was made in; "
                                   "0 = its own size.", 0.0),
                    io.String.Input("animation", default="", optional=True,
                                    tooltip="Animation clip name or index (\"0\"). Empty = none; a Blender, Alembic, USD or OpenVDB file that changes "
                                            "over time then plays as a whole."),
                    _f("animation_speed", 1.0, "How fast the animation plays: 2 = twice as fast."),
                    _f("animation_offset", 0.0, "The second of the animation the layer starts with."),
                    io.Boolean.Input("animation_loop", default=True, optional=True,
                                     tooltip="Loop; off = hold the last pose."),
                    _f("animation_time", -1.0, "Holds the animation at this second; animate it to play the animation your own way. "
                                               "-1 = off.",
                       adv=True),
                    io.String.Input("tint", default="", optional=True, advanced=True,
                                    tooltip="Multiplies every material colour, e.g. #ffd0a0; empty = none."),
                    _f("metalness", 1.0, "How metallic it looks: 1 = as saved in the model, 0 = not at all.", 0.0, adv=True),
                    _f("roughness", 1.0, "How dull it looks: 1 = as saved in the model, 0 = mirror-smooth.", 0.0, adv=True),
                    io.Boolean.Input("wireframe", default=False, optional=True, advanced=True, tooltip="Draw only its edges."),
                    _name_input(),
                    io.String.Input("parts_json", default="", multiline=True, optional=True,
                                    tooltip="Changes to parts of the model by name: [{\"name\": \"Lid\", "
                                            "\"position\": [0, 0.3, 0], \"color\": \"#ff5500\"}]. A name may hold * "
                                            "for any letters; a part takes visible, opacity, color, tint, emissive, "
                                            "metalness, roughness, position, rotation, scale, explode and pivot, "
                                            "and the 3D Primitive's inputs from clearcoat to roughness_variation, with "
                                            "surface, surface_strength and surface_repeat. "
                                            "Parts turn about their middle, with \"pivot\": \"origin\" about their "
                                            "own origin; joints of a skeleton turn on top of the animation. Animate "
                                            "one with Animate on params.parts.0.position."),
                    _f("explode", 0.0, "Exploded view: each part moves away from the model's centre by this "
                                       "multiple of its offset from it (0 = assembled); animate it.", 0.0),
                    io.String.Input("animation2", default="", optional=True, advanced=True,
                                    tooltip="A second clip of the same file, mixed in by animation_mix; empty = none."),
                    _f("animation2_offset", 0.0, "The second clip's time at the layer start, seconds.", adv=True),
                    _f("animation_mix", 0.0, "How much of the second animation is mixed in, 0-1; animate params.animation_mix 0 -> 1 "
                                             "over a time to cross-fade.", 0.0, 1.0, adv=True),
                    io.Combo.Input("surface", options=list(MODEL_SURFACES), default="none", optional=True, advanced=True,
                                   tooltip="Covers the model with marble or stone, coloured by tint; for GLB models."),
                    _f("surface_strength", 1.0, "Vein contrast and roughness variation of the surface.", 0.0, adv=True),
                    io.String.Input("markers_json", default="", multiline=True, optional=True, advanced=True,
                                    tooltip="Names for points of the model, for an agent that asks where they are: "
                                            "{\"face\": {\"point\": [0, 1.6, 0.1], \"facing\": [0, 0, 1], \"up\": "
                                            "[0, 1, 0], \"size\": 0.25}} in the model's own coordinates, part = the "
                                            "part it moves with. They are not drawn."),
                    io.Combo.Input("shading", options=list(SHADINGS), default="file", optional=True,
                                   tooltip="How the surfaces are shaded: file = as saved in the model, pbr = "
                                           "realistic, toon = like a cartoon, unlit = flat colours."),
                    *_toon_inputs(), *_light_path_inputs()],
            outputs=[Object3D.Output("object3d")])

    @classmethod
    def execute(cls, model_3d=None, src="", model_info=None, model_index=0, fit=0.0, animation="",
                animation_speed=1.0, animation_offset=0.0, animation_loop=True, animation_time=-1.0, animation2="",
                animation2_offset=0.0, animation_mix=0.0, tint="", metalness=1.0, roughness=1.0, wireframe=False,
                surface="none", surface_strength=1.0, parts_json="", explode=0.0, markers_json="", shading="file",
                **kw) -> io.NodeOutput:
        if model_3d is not None and not isinstance(model_3d, str):
            ref = _model_ref(model_3d)
        elif (isinstance(model_3d, str) and model_3d.strip()) or src.strip():
            ref = norm_src(model_3d if isinstance(model_3d, str) and model_3d.strip() else src)
            resolver().resolve(ref)
        else:
            raise NothingYet("connect a model to model_3d, or choose a file in src")
        params = {"src": ref, **_placement(kw), **_toon(kw), **_light_path(kw)}
        if shading != "file":
            params["shading"] = shading
        if model_info:
            infos = model_info if isinstance(model_info, list) else [model_info]
            mi = infos[min(model_index, len(infos) - 1)]
            params["position"] = _xyz(mi.get("position"))
            q = mi.get("quaternion") or {}
            params["quaternion"] = [float(q.get(a, 1.0 if a == "w" else 0.0)) for a in "xyzw"]
            params.pop("rotation", None)
            sc = _xyz(mi.get("scale"), (1, 1, 1))
            params["scale_xyz"] = sc
            params.pop("scale", None)
            anim = mi.get("animation") or {}
            if "clip" in anim and not animation.strip():
                animation = str(int(anim["clip"]))
                animation_offset = float(anim.get("time", 0.0)) if animation_offset == 0.0 else animation_offset
        extra = {"fit": fit, "animation": animation.strip(), "animation_speed": animation_speed,
                 "animation_offset": animation_offset, "animation_loop": animation_loop, "animation_time": animation_time,
                 "animation2": animation2.strip(), "animation2_offset": animation2_offset, "animation_mix": animation_mix,
                 "tint": tint.strip(), "metalness": metalness, "roughness": roughness, "wireframe": wireframe,
                 "surface": surface, "surface_strength": surface_strength}
        defaults = {"fit": 0.0, "animation": "", "animation_speed": 1.0, "animation_offset": 0.0, "animation_loop": True,
                    "animation_time": -1.0, "animation2": "", "animation2_offset": 0.0, "animation_mix": 0.0, "tint": "",
                    "metalness": 1.0, "roughness": 1.0, "wireframe": False, "surface": "none", "surface_strength": 1.0}
        params.update({k: v for k, v in extra.items() if v != defaults[k]})
        parts = parse_json(parts_json, "parts_json", [])
        if parts:
            if not isinstance(parts, list):
                raise ValueError("3D Model: parts_json must be a JSON list of {name, ...}")
            params["parts"] = parts
        if explode:
            params["explode"] = explode
        markers = parse_json(markers_json, "markers_json", {})
        if markers:
            if not isinstance(markers, dict) or not all(isinstance(m, dict) and isinstance(m.get("point"), list) and
                                                        len(m["point"]) == 3 for m in markers.values()):
                raise ValueError("3D Model: markers_json is a JSON object of {name: {point: [x, y, z], ...}}")
            params["markers"] = markers
        return io.NodeOutput(_obj("model", params))

    @classmethod
    def fingerprint_inputs(cls, src="", model_3d=None, **kw):
        return None if model_3d is not None else src_mtime(src)


FONTS = [f["family"] for f in bundled()]


class Primitive3D(FontNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_3DPrimitive", display_name="3D Primitive", category=CAT3,
            description="A box, sphere, plane, cylinder, cone, torus, extruded text or extruded SVG path with a "
                        "material; an IMAGE or VIDEO input becomes its texture (cards, screens). Centred on the "
                        "origin.",
            inputs=[io.Combo.Input("shape", options=list(SHAPES_3D), default="box", tooltip="The form: text makes solid letters, svg gives an outline depth."),
                    _f("width", 1.0, "Size x (sphere / cylinder / cone / torus: diameter).", 0.0, optional=False),
                    _f("height", 1.0, "Size y.", 0.0, optional=False),
                    _f("depth", 1.0, "Size z (box); for text and svg the extrusion depth is extrude_depth.", 0.0),
                    io.String.Input("color", default="#ffffff", tooltip="Base colour (multiplies a texture)."),
                    io.Combo.Input("material", options=list(MATERIALS), default="standard", optional=True,
                                   tooltip="standard = lit PBR; basic = unlit flat colour (exact colours, cards); "
                                           "shadow = shadow catcher (only the shadows it receives, black at its "
                                           "opacity, over the layers below); toon = cel shading by the lights (the "
                                           "shade_ and rim_ inputs)."),
                    _f("metalness", 0.0, "How metallic it looks: 0 = plastic, wood, paper, 1 = metal.", 0.0, 1.0),
                    _f("roughness", 0.5, "How dull it is: 0 = a mirror, 1 = chalk.", 0.0, 1.0),
                    io.String.Input("text", default="", multiline=True, optional=True, tooltip="shape text: the words."),
                    io.Combo.Input("font", options=FONTS, default="Inter", optional=True,
                                   tooltip="The typeface of the text."),
                    io.Int.Input("weight", default=400, min=100, max=900, step=100, optional=True,
                                 tooltip="How bold the text is: 400 regular, 700 bold (100-900)."),
                    _f("text_size", 0.5, "Height of the letters, scene units.", 0.0),
                    _f("extrude_depth", 0.1, "Extrusion depth of text and svg.", 0.0),
                    _f("bevel", 0.0, "Bevel size of text and svg.", 0.0, adv=True),
                    io.String.Input("path", default="", optional=True,
                                    tooltip="SVG path data for shape svg, fitted into width x height."),
                    io.Image.Input("texture", optional=True, tooltip="A picture on the surface."),
                    io.Mask.Input("texture_mask", optional=True, advanced=True,
                                  tooltip="The see-through parts of that picture, as Load Image gives them."),
                    io.Video.Input("video", optional=True, tooltip="A video playing on the surface."),
                    io.String.Input("texture_src", default="", optional=True, advanced=True,
                                    tooltip="The picture from a file in ComfyUI's input folder.",
                                    extra_dict=file_widget("image")),
                    io.Boolean.Input("size_from_texture", default=False, optional=True,
                                     tooltip="Set the height so that the picture or video is not stretched."),
                    io.String.Input("texture_region", default="", optional=True, advanced=True,
                                    tooltip="Part of the texture or video shown: x0, y0, x1, y1 as fractions of the "
                                            "image (y down), e.g. 0, 0, 0.5, 0.5 for the top-left quarter; empty = "
                                            "all. size_from_texture uses this part's aspect."),
                    _f("video_speed", 1.0, "How fast the video plays: 2 = twice as fast.", 0.0, adv=True),
                    _f("video_trim_start", 0.0, "Seconds skipped at the video start.", 0.0, adv=True),
                    io.Boolean.Input("video_loop", default=True, optional=True, advanced=True, tooltip="Play the video again and again."),
                    io.String.Input("emissive", default="#000000", optional=True, advanced=True,
                                    tooltip="Colour the surface glows in by itself; #000000 = none."),
                    _f("emissive_intensity", 1.0, "Emission strength.", 0.0, adv=True),
                    io.Combo.Input("side", options=["front", "double"], default="front", optional=True, advanced=True,
                                   tooltip="double also draws the back of thin things such as a plane."),
                    io.Boolean.Input("wireframe", default=False, optional=True, advanced=True, tooltip="Draw only its edges."),
                    io.Boolean.Input("flat_shading", default=False, optional=True, advanced=True, tooltip="Show the facets of round forms."),
                    io.Int.Input("segments", default=48, min=3, max=512, optional=True, advanced=True,
                                 tooltip="How round curved shapes are: more = smoother."),
                    _f("tube", 0.15, "Torus tube radius.", 0.0, adv=True),
                    _f("radius", 0.0, "Corner radius of box and plane (rounded screens, device bodies).", 0.0),
                    _f("transmission", 0.0, "Glass: share of light passing through (0-1); reflections and highlights "
                                            "stay, what is behind shows through.", 0.0, 1.0),
                    io.Combo.Input("surface", options=list(SURFACES), default="none", optional=True,
                                   tooltip="A ready-made surface: brushed or scratched metal, concrete, noise."),
                    _f("surface_strength", 1.0, "Relief and roughness variation of the surface.", 0.0, adv=True),
                    io.Image.Input("roughness_map", optional=True, advanced=True,
                                   tooltip="A picture that says where the surface is rough (bright) and where it "
                                           "shines (dark), in its green channel."),
                    io.Image.Input("metalness_map", optional=True, advanced=True,
                                   tooltip="A picture that says where the surface is metal (bright), in its blue "
                                           "channel."),
                    io.Image.Input("normal_map", optional=True, advanced=True, tooltip="A normal map: a picture "
                                                                                       "that gives the surface fine "
                                                                                       "bumps."),
                    _f("normal_scale", 1.0, "Strength of the normal map.", 0.0, adv=True),
                    io.String.Input("texture_tiling", default="", optional=True, advanced=True,
                                    tooltip="Map tiling: repeat_u, repeat_v[, offset_u, offset_v], e.g. 4, 4 (per face; "
                                            "per scene unit on text and svg); empty = once."),
                    _name_input(),
                    *[i for i in _placement_inputs() if i.id != "scale"],
                    _f("ior", 1.5, "Index of refraction of the glass (1.5 glass, 1.33 water).", 1.0, 2.333, adv=True),
                    _f("thickness", 0.0, "Glass thickness, scene units: above 0 what is behind is refracted (e.g. the "
                                         "lens's depth); 0 = thin glass, no bending.", 0.0),
                    *_toon_inputs(), *_light_path_inputs(), *_finish_inputs()],
            outputs=[Object3D.Output("object3d")])

    @classmethod
    def execute(cls, shape, width, height, color, depth=1.0, material="standard", metalness=0.0, roughness=0.5,
                text="", font="Inter", weight=400, text_size=0.5, extrude_depth=0.1, bevel=0.0, path="",
                texture=None, texture_mask=None, video=None, texture_src="", size_from_texture=False,
                texture_region="", video_speed=1.0, video_trim_start=0.0, video_loop=True, emissive="#000000", emissive_intensity=1.0,
                side="front", wireframe=False, flat_shading=False, segments=48, tube=0.15, radius=0.0,
                transmission=0.0, ior=1.5, thickness=0.0, surface="none", surface_strength=1.0, roughness_map=None,
                metalness_map=None, normal_map=None, normal_scale=1.0, texture_tiling="", **kw) -> io.NodeOutput:
        aspect = None
        p: dict = {"shape": shape, "size": [width, height, depth], "color": color.strip() or "#ffffff"}
        if video is not None:
            p["video"] = video_ref(video)
            w, h = video.get_dimensions()
            aspect = h / w
        elif texture is not None:
            p["texture"] = image_ref(texture, texture_mask)
            aspect = texture.shape[1] / texture.shape[2]
        elif texture_src.strip():
            from ..media import image_size
            p["texture"] = norm_src(texture_src)
            w, h = image_size(resolver().resolve(p["texture"]))
            aspect = h / w
        if texture_region.strip():
            r = [float(v) for v in texture_region.replace(";", ",").split(",") if v.strip()]
            if len(r) != 4:
                raise ValueError(f"3D Primitive: texture_region needs x0, y0, x1, y1, got {texture_region!r}")
            p["texture_region"] = r
            if aspect:
                aspect *= (r[3] - r[1]) / max(r[2] - r[0], 1e-9)
        if size_from_texture and aspect:
            p["size"][1] = round(width * aspect, 6)
        if shape == "text":
            if not text.strip():
                raise NothingYet("shape text draws the words in text, and text is empty")
            p.update(text=text, font=font, weight=weight, text_size=text_size)
        if shape == "svg":
            if not path.strip():
                raise NothingYet("shape svg draws the outline in path, and path is empty")
            p["path"] = path.strip()
        if shape in ("text", "svg"):
            p.update(depth=extrude_depth, bevel=bevel)
        opt = {"material": material, "metalness": metalness, "roughness": roughness, "emissive": emissive.strip(),
               "emissive_intensity": emissive_intensity, "side": side, "wireframe": wireframe,
               "flat_shading": flat_shading, "segments": segments, "tube": tube, "video_speed": video_speed,
               "video_trim_start": video_trim_start, "video_loop": video_loop}
        dflt = {"material": "standard", "metalness": 0.0, "roughness": 0.5, "emissive": "#000000",
                "emissive_intensity": 1.0, "side": "front", "wireframe": False, "flat_shading": False, "segments": 48,
                "tube": 0.15, "video_speed": 1.0, "video_trim_start": 0.0, "video_loop": True}
        p.update({k: v for k, v in opt.items() if v != dflt[k] and (k != "emissive" or v)})
        if "video" not in p:
            for k in ("video_speed", "video_trim_start", "video_loop"):
                p.pop(k, None)
        if shape != "torus":
            p.pop("tube", None)
        extra = {"radius": radius, "transmission": transmission, "ior": ior, "thickness": thickness, "surface": surface,
                 "surface_strength": surface_strength, "normal_scale": normal_scale}
        dflt = {"radius": 0.0, "transmission": 0.0, "ior": 1.5, "thickness": 0.0, "surface": "none",
                "surface_strength": 1.0, "normal_scale": 1.0}
        p.update({k: v for k, v in extra.items() if v != dflt[k]})
        for key, img in (("roughness_map", roughness_map), ("metalness_map", metalness_map), ("normal_map", normal_map)):
            if img is not None:
                p[key] = image_ref(img)
        if texture_tiling.strip():
            t = [float(v) for v in texture_tiling.replace(";", ",").split(",") if v.strip()]
            if len(t) not in (2, 4):
                raise ValueError(f"3D Primitive: texture_tiling needs repeat_u, repeat_v[, offset_u, offset_v], got "
                                 f"{texture_tiling!r}")
            p["texture_repeat"] = t[:2]
            if len(t) == 4:
                p["texture_offset"] = t[2:]
        p.update(_placement(kw))
        p.update(_toon(kw))
        p.update(_light_path(kw))
        p.update(_finish(kw))
        return io.NodeOutput(_obj("primitive", p))

    @classmethod
    def fingerprint_inputs(cls, texture_src="", texture=None, video=None, **kw):
        return None if texture is not None or video is not None or not texture_src.strip() else src_mtime(texture_src)


class Group3D(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_3DGroup", display_name="3D Group", category=CAT3,
            description="Objects that move, turn, scale and fade as one (an assembly, a vehicle, a robot arm): the "
                        "group's placement and its Transform 3D / Animate act on all of them, each keeping its own "
                        "animation inside. Groups nest, so a scene holds more than 100 objects.",
            inputs=[io.Autogrow.Input("objects", template=io.Autogrow.TemplatePrefix(
                        Object3D.Input("object"), prefix="object", min=1, max=100),
                        tooltip="Models, primitives, instances, emitters and groups."),
                    _name_input(), *_placement_inputs()],
            outputs=[Object3D.Output("object3d")])

    @classmethod
    def execute(cls, objects, **kw) -> io.NodeOutput:
        objs = ordered(objects)
        if not objs:
            raise ValueError("3D Group: connect at least one object")
        bad = [o.get("kind") for o in objs if o.get("kind") not in GROUPED]
        if bad:
            raise ValueError(f"3D Group: holds models, primitives, instances, emitters and groups; connect {bad[0]} "
                             "objects to the 3D Scene")
        return io.NodeOutput(_obj("group", {"objects": objs, **_placement(kw)}))


class Instances3D(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_3DInstances", display_name="3D Instances", category=CAT3,
            description="Many copies of one 3D Primitive as one object: a grid of tiles, a random field or a ring of "
                        "particles, or a list; per copy a random scale, turn and colour, a tile of the texture (a photo "
                        "cut into pieces), a travelling wave, spin and a staggered reveal.",
            inputs=[Object3D.Input("template", tooltip="The 3D Primitive that is repeated, with its colour and "
                                                       "texture."),
                    io.Combo.Input("layout", options=list(LAYOUTS), default="grid", optional=True,
                                   tooltip="grid (grid x spacing), random (count in a box of size), ring (count on a "
                                           "circle of diameter size x, facing out) or list (list_json)."),
                    io.Int.Input("count", default=100, min=0, max=100000, optional=True,
                                 tooltip="Copies for random and ring."),
                    io.String.Input("grid", default="10, 10, 1", optional=True, tooltip="Columns, rows, layers."),
                    io.String.Input("spacing", default="1, 1, 1", optional=True, tooltip="Grid cell size x, y, z."),
                    io.String.Input("size", default="10, 10, 10", optional=True,
                                    tooltip="Box of the random layout; x is the ring's diameter."),
                    io.String.Input("list_json", default="", multiline=True, optional=True, advanced=True,
                                    tooltip="layout list: every copy on its own: [{position, rotation, scale, "
                                            "color, region}, ...]."),
                    seed_input(1, "Another number gives another random arrangement; the same number always gives the same one."),
                    _f("jitter", 0.0, "Random position offset, fraction of the spacing.", 0.0),
                    _f("scale_min", 1.0, "Smallest random scale.", 0.0),
                    _f("scale_max", 1.0, "Largest random scale.", 0.0),
                    io.String.Input("turn", default="0, 0, 0", optional=True,
                                    tooltip="Random rotation up to these degrees about x, y, z."),
                    io.String.Input("colors", default="", optional=True,
                                    tooltip="Colours picked at random per copy, e.g. #ffd166, #06d6a0; empty = none."),
                    io.String.Input("tiles", default="", optional=True,
                                    tooltip="columns, rows: copy i shows tile i of the template's texture (row by row)."),
                    _f("wave_amplitude", 0.0, "Height of a travelling wave over x / z."),
                    _f("wave_length", 4.0, "Wavelength.", 0.001),
                    _f("wave_speed", 1.0, "Wave speed, units per second."),
                    _f("spin", 0.0, "Spin of each copy about its own random axis, degrees per second."),
                    _f("reveal", 1.0, "Share of the copies shown; animate 0 -> 1 for a staggered build.", 0.0, 1.0),
                    io.Combo.Input("reveal_order", options=["index", "random", "center"], default="index",
                                   optional=True, tooltip="Which copies appear first: in their order, at random, or from the middle."),
                    _name_input(), *_placement_inputs()],
            outputs=[Object3D.Output("object3d")])

    @classmethod
    def execute(cls, template, layout="grid", count=100, grid="10, 10, 1", spacing="1, 1, 1", size="10, 10, 10",
                list_json="", seed=1, jitter=0.0, scale_min=1.0, scale_max=1.0, turn="0, 0, 0", colors="", tiles="",
                wave_amplitude=0.0, wave_length=4.0, wave_speed=1.0, spin=0.0, reveal=1.0, reveal_order="index",
                **kw) -> io.NodeOutput:
        if not isinstance(template, dict) or template.get("kind") != "primitive":
            raise ValueError("3D Instances: the template is a 3D Primitive")
        p: dict = {"template": [{**template, "chain": []}], "layout": layout}
        if layout in ("random", "ring"):
            p["count"] = count
        if layout == "grid":
            p.update(grid=_nums(grid, 3, "3D Instances: grid", (10, 10, 1)),
                     spacing=_nums(spacing, 3, "3D Instances: spacing", (1, 1, 1)))
        if layout in ("random", "ring"):
            p["size"] = _nums(size, 3, "3D Instances: size", (10, 10, 10))
        if layout == "list":
            items = parse_json(list_json, "list_json", [])
            if not isinstance(items, list):
                raise ValueError("3D Instances: list_json must be a JSON list of {position, rotation, scale, color, "
                                 "region}")
            p["list"] = items
        cols = [c.strip() for c in colors.replace(";", ",").split(",") if c.strip()]
        tl = _nums(tiles, 2, "3D Instances: tiles", ()) if tiles.strip() else None
        extra = {"seed": seed, "jitter": jitter, "scale_range": [scale_min, scale_max],
                 "turn": _nums(turn, 3, "3D Instances: turn", (0, 0, 0)), "colors": cols, "tiles": tl,
                 "wave_amplitude": wave_amplitude, "wave_length": wave_length, "wave_speed": wave_speed, "spin": spin,
                 "reveal": reveal, "reveal_order": reveal_order}
        dflt = {"seed": 1, "jitter": 0.0, "scale_range": [1.0, 1.0], "turn": [0.0, 0.0, 0.0], "colors": [], "tiles": None,
                "wave_amplitude": 0.0, "wave_length": 4.0, "wave_speed": 1.0, "spin": 0.0, "reveal": 1.0,
                "reveal_order": "index"}
        p.update({k: v for k, v in extra.items() if v != dflt[k]})
        return io.NodeOutput(_obj("instances", {**p, **_placement(kw)}))


EMITTER_ADVANCED = ("lifetime_var", "speed_var", "drag", "size_var", "fade_in", "fade_out", "softness")


class Emitter3D(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        o = lambda n: param_input("object3d", "emitter", n, optional=True,  # noqa: E731
                                  advanced=n in EMITTER_ADVANCED or None)
        vec = lambda i, d: io.String.Input(i, default=d, optional=True,  # noqa: E731
                                           tooltip=registry().get("object3d", "emitter").param(i).doc + " x, y, z.")
        return io.Schema(
            node_id="C2V_3DEmitter", display_name="3D Particle Emitter", category=CAT3,
            description="Glowing particles in a 3D Scene (sparks, embers, fireflies, dust in light): round sprites "
                        "facing the camera, born in a volume at a rate, moved by velocity, gravity or buoyancy, drag and "
                        "turbulence, with size, colour and fade over their life and flicker. They emit light, are hidden "
                        "by the scene's surfaces and glow with the 3D Scene's bloom. Any frame renders alone.",
            inputs=[o("shape"), vec("extent", "1, 1, 1"), o("rate"), o("lifetime"), o("prewarm"),
                    vec("velocity", "0, 1, 0"), o("spread"), vec("gravity", "0, 0, 0"), o("turbulence"),
                    o("turbulence_scale"), o("turbulence_speed"), o("size"), o("size_end"), o("color"), o("color_end"),
                    o("intensity"), o("flicker"), o("flicker_speed"), o("seed"), o("lifetime_var"), o("speed_var"),
                    o("drag"), o("size_var"), o("fade_in"), o("fade_out"), o("softness"),
                    *[i for i in _placement_inputs() if i.id not in ("cast_shadow", "receive_shadow", "opacity")],
                    _name_input(), o("time_offset"), o("min_size")],
            outputs=[Object3D.Output("object3d")])

    @classmethod
    def execute(cls, extent="1, 1, 1", velocity="0, 1, 0", gravity="0, 0, 0", **kw) -> io.NodeOutput:
        reg = registry().get("object3d", "emitter")
        p = {"extent": _nums(extent, 3, "3D Particle Emitter: extent", (1, 1, 1)),
             "velocity": _nums(velocity, 3, "3D Particle Emitter: velocity", (0, 1, 0)),
             "gravity": _nums(gravity, 3, "3D Particle Emitter: gravity", (0, 0, 0))}
        placement = _placement(kw)
        p = {k: v for k, v in {**p, **kw}.items() if v != reg.param(k).default}
        return io.NodeOutput(_obj("emitter", {**p, **placement}))

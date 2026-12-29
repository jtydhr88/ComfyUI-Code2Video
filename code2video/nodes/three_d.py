from __future__ import annotations

import math
import re

from comfy_api.latest import io

from ..input_files import file_widget
from ..kinds.core_3d import ENGINES, LIGHT_TYPES, SHADOWS, TONE_MAPPING, names
from ..schema.build import entry, layer
from ..schema.constants import BLEND_MODES, EASINGS
from .common import (CAT, Layer, Object3D, chain_in, complete, easing_widget, image_ref, layer_out, norm_src, ordered, param_input, parse_json,
                     resolver, src_mtime, surroundings_refs, timing_inputs)
from .three_d_inputs import CAT3, _f, _obj, _vec, _vec_inputs, _xyz
from .three_d_objects import Emitter3D, Group3D, Instances3D, Model3D, Primitive3D


SRC = re.compile(r'"src"\s*:\s*"([^"]+)"')


def camera_key(info: dict, t: float, easing: str | None) -> dict:
    k: dict = {"t": float(t), "position": _xyz(info.get("position"), (0, 0, 5)),
               "target": _xyz(info.get("target"))}
    for f in ("fov", "near", "far"):
        if info.get(f) is not None:
            k[f] = float(info[f])
    if info.get("up"):
        k["up"] = _xyz(info["up"], (0, 1, 0))
    q = info.get("quaternion")
    if q and info.get("useCustomUp"):
        k["quaternion"] = [float(q.get(a, 1.0 if a == "w" else 0.0)) for a in "xyzw"]
    fr = info.get("frustum")
    if info.get("cameraType") == "orthographic" and isinstance(fr, dict) and "top" in fr and "bottom" in fr:
        k["ortho_height"] = abs(float(fr["top"]) - float(fr["bottom"]))
    zoom = float(info.get("zoom") or 1)
    if zoom != 1:
        k["fov"] = math.degrees(2 * math.atan(math.tan(math.radians(k.get("fov", 50)) / 2) / zoom))
        if "ortho_height" in k:
            k["ortho_height"] /= zoom
    if easing:
        k["easing"] = easing
    return k


class Camera3D(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_3DCamera", display_name="3D Camera", category=CAT3,
            description="A camera for a 3D Scene. Aim it in Load 3D and connect its camera_info, several for a camera move from one "
                        "to the next, or set position, target and fov here.",
            inputs=[io.Autogrow.Input("cameras", optional=True, template=io.Autogrow.TemplatePrefix(
                        io.Load3DCamera.Input("camera"), prefix="camera", min=0, max=100),
                        tooltip="Cameras of a move, in the order they are passed, each set up in Load 3D; a list "
                                "(Create Camera Orbit) adds all of them."),
                    io.String.Input("times", default="", optional=True,
                                    tooltip="Seconds from the layer start for each connected camera, e.g. 0, 2.5, 4; "
                                            "empty = spread over move_duration."),
                    _f("move_duration", 3.0, "Seconds from the first to the last connected camera when times is "
                                             "empty.", 0.0),
                    io.Combo.Input("easing", options=["linear", *[e for e in EASINGS if e not in ("linear", "step")]],
                                   default="easeInOutCubic", optional=True, tooltip="Easing of each move.",
                                   extra_dict=easing_widget()),
                    *_vec_inputs("position", (0, 0, 5), "Camera position when no camera is connected"),
                    *_vec_inputs("target", (0, 0, 0), "Look-at point when no camera is connected"),
                    _f("fov", 50.0, "Vertical field of view, degrees: up to 179 in perspective, up to 360 with projection "
                                   "fisheye.", 0.1, 360.0),
                    _f("roll", 0.0, "Roll about the view axis, degrees."),
                    _f("near", 0.1, "What is closer to the camera than this is not drawn.", 0.0, adv=True),
                    _f("far", 1000.0, "What is farther from the camera than this is not drawn.", 0.0, adv=True),
                    io.Combo.Input("projection", options=["perspective", "orthographic", "fisheye"], default="perspective",
                                   optional=True, advanced=True,
                                   tooltip="perspective: far things look smaller, as to the eye; orthographic: they do not, as "
                                           "in a plan; fisheye: a round, very wide picture, with fov up to 180 degrees and beyond."),
                    _f("ortho_height", 0.0, "Orthographic view height; 0 = what the perspective view shows at the "
                                            "target.", 0.0, adv=True),
                    io.String.Input("keys_json", default="", optional=True, advanced=True,
                                    tooltip="A camera move as text: [{t, position, target, fov, roll, easing}, ...] "
                                            "with t in seconds; added after the connected cameras."),
                    io.Boolean.Input("dof", default=False, optional=True,
                                     tooltip="Depth of field: what is not at the focus distance gets blurred."),
                    _f("focus", 0.0, "Focus distance; 0 = the distance to the target.", 0.0, adv=True),
                    _f("aperture", 0.02, "How fast the blur grows away from the focus plane: disc radius = 0.4 x layer "
                                         "width x this x distance in scene units, up to max_blur.", 0.0, adv=True),
                    _f("max_blur", 0.01, "The largest blur: disc radius = 0.4 x layer width x this. 0.01 is 8 px at 1920.", 0.0, adv=True),
                    _f("image_circle", 0.0, "Fisheye: the angle the lens covers, degrees; the picture is black outside "
                                            "that circle. 0 = the same as fov, a circle as high as the layer; wider "
                                            "than fov (e.g. 360) fills the frame.", 0.0, 360.0, adv=True)],
            outputs=[Object3D.Output("object3d")])

    @classmethod
    def execute(cls, cameras=None, times="", move_duration=3.0, easing="easeInOutCubic", fov=50.0, roll=0.0,
                near=0.1, far=1000.0, projection="perspective", ortho_height=0.0, keys_json="", dof=False, focus=0.0,
                aperture=0.02, max_blur=0.01, image_circle=0.0, **kw) -> io.NodeOutput:
        infos = [c for cam in ordered(cameras) for c in (cam if isinstance(cam, list) else [cam])]
        p: dict = {"position": _vec(kw, "position", (0, 0, 5)), "target": _vec(kw, "target", (0, 0, 0)), "fov": fov}
        if infos:
            ts = parse_json(f"[{times}]" if times.strip() and not times.strip().startswith("[") else times, "times",
                            None)
            if ts is None:
                n = len(infos)
                ts = [move_duration * i / max(n - 1, 1) for i in range(n)]
            if not isinstance(ts, list) or len(ts) != len(infos):
                raise ValueError(f"3D Camera: {len(infos)} camera(s) connected but times has "
                                 f"{len(ts) if isinstance(ts, list) else 'no'} entries")
            keys = [camera_key(i, t, easing) for i, t in zip(infos, ts)]
            first = infos[0]
            if first.get("cameraType") == "orthographic":
                projection = "orthographic"
        else:
            keys = []
        extra = parse_json(keys_json, "keys_json", [])
        if not isinstance(extra, list):
            raise ValueError("3D Camera: keys_json must be a JSON list of keys")
        keys = sorted(keys + extra, key=lambda k: k.get("t", 0))
        if keys:
            p["keys"] = keys
        opt = {"roll": roll, "near": near, "far": far, "projection": projection,
               "ortho_height": ortho_height, "image_circle": image_circle, "dof": dof, "focus": focus, "aperture": aperture, "max_blur": max_blur}
        dflt = {"roll": 0.0, "near": 0.1, "far": 1000.0, "projection": "perspective", "ortho_height": 0.0,
                "image_circle": 0.0, "dof": False, "focus": 0.0, "aperture": 0.02, "max_blur": 0.01}
        p.update({k: v for k, v in opt.items() if v != dflt[k]})
        return io.NodeOutput(_obj("camera", p))


def env_keys(environment, color_space: str, env_times: str, env_maps_json: str) -> list[dict]:
    times = parse_json(f"[{env_times.strip().strip('[]')}]", "env_times", [])
    if times and (environment is None or len(times) != len(environment)):
        raise ValueError(f"3D Lights: env_times has {len(times)} entries and environment {0 if environment is None else len(environment)} picture(s)")
    given = parse_json(env_maps_json, "env_maps_json", [])
    if not isinstance(given, list) or not all(isinstance(k, dict) and isinstance(k.get("src"), str) for k in given):
        raise ValueError("3D Lights: env_maps_json must be a JSON list of {t, src}")
    keys = [{"t": t, "src": src} for t, src in zip(times, surroundings_refs(environment, color_space) if times else [])]
    keys += [{**k, "src": norm_src(k["src"])} for k in given]
    return sorted(keys, key=lambda k: k.get("t", 0))


class Lights3D(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_3DLights", display_name="3D Lights", category=CAT3,
            description="Light for a 3D Scene: a lamp or the sun, soft light from sky and ground (fill), and surroundings that shiny "
                        "things reflect: a photo studio (env_preset) or a 360 degree panorama. A scene without this node gets soft light.",
            inputs=[io.Combo.Input("light", options=["none", *LIGHT_TYPES], default="directional",
                                   tooltip="The kind of light: directional = the sun, point = a bulb, spot = a "
                                           "spotlight, rectArea = a soft box (casts no shadow on the pygfx and raycast engines), "
                                           "ambient and hemisphere = light from everywhere; none = no light here."),
                    io.String.Input("color", default="#ffffff", optional=True, tooltip="Colour of the light."),
                    _f("intensity", 3.0, "Brightness: about 1-5 for directional and ambient, 10-100 for point and spot, "
                                         "which get weaker with the distance.", 0.0),
                    *_vec_inputs("position", (2, 4, 3), "Light position"),
                    *_vec_inputs("target", (0, 0, 0), "Light target (directional, spot, rect area)", adv=True),
                    _f("range", 0.0, "Point / spot range; 0 = unlimited.", 0.0, adv=True),
                    _f("outer_cone_angle", 30.0, "Spot outer cone, degrees.", 1.0, 90.0, adv=True),
                    _f("inner_cone_angle", 20.0, "Spot inner cone (full strength), degrees.", 0.0, 90.0, adv=True),
                    _f("rect_width", 2.0, "Rect area light width.", 0.0, adv=True),
                    _f("rect_height", 1.0, "Rect area light height.", 0.0, adv=True),
                    _f("volume", 0.0, "Spot light: density of the air its cone lights up (a visible light shaft), "
                                      "about 0.01-0.1; 0 = none.", 0.0),
                    io.String.Input("ground_color", default="#444444", optional=True, advanced=True,
                                    tooltip="hemisphere: colour of the light from below."),
                    io.Boolean.Input("cast_shadow", default=True, optional=True,
                                     tooltip="Casts shadows when the scene has shadows on."),
                    _f("fill", 0.6, "Sky / ground fill light strength; 0 = none. The fills of all connected 3D Lights add up.", 0.0),
                    io.String.Input("sky_color", default="#ffffff", optional=True, advanced=True, tooltip="fill: colour of the light from above."),
                    io.String.Input("fill_ground_color", default="#606060", optional=True, advanced=True, tooltip="fill: colour of the light from below."),
                    io.String.Input("lights_json", default="", optional=True, advanced=True,
                                    tooltip="More lights as text: [{type, color, intensity, position, target, "
                                            "range, inner_cone_angle, outer_cone_angle, ground_color, width, "
                                            "height, cast_shadow, radius, volume, caustics, only}], position and "
                                            "target as {x, y, z}, only as a list of names."),
                    io.Image.Input("environment", optional=True,
                                   tooltip="A 360 degree panorama that lights the scene and is mirrored in it, in "
                                           "place of env_preset. It is taken as an ordinary sRGB picture; for an .hdr or .exr "
                                           "file from Load Image set environment_color_space to linear. Several pictures with "
                                           "env_times are surroundings that change over time."),
                    io.String.Input("environment_src", default="", optional=True, advanced=True,
                                    tooltip="The same from a picture, .hdr or .exr file in ComfyUI's input folder.",
                                    extra_dict=file_widget("surroundings")),
                    _f("env_intensity", 1.0, "How brightly the surroundings light the scene and show in reflections.", 0.0),
                    _f("env_rotation", 0.0, "Turns the surroundings round the scene, degrees.", adv=True),
                    io.Boolean.Input("env_background", default=False, optional=True,
                                     tooltip="Show that panorama behind the scene."),
                    _f("radius", 0.0, "Size of the lamp: larger = softer shadows, 0 = hard ones. directional: degrees of sky it "
                                      "covers; point and spot: scene units.", 0.0),
                    param_input("object3d", "lights", "env_preset", optional=True),
                    io.Boolean.Input("caustics", default=False, optional=True, advanced=True,
                                     tooltip="Engine blender: the lamp gathers a bright patch behind glass with cast_caustics on, on objects "
                                             "with receive_caustics on."),
                    io.String.Input("only", default="", optional=True, advanced=True,
                                    tooltip="Engine blender: the lamp lights only the objects and groups with these names, e.g. bottle, "
                                            "label*; empty = everything."),
                    io.String.Input("env_times", default="", optional=True, advanced=True,
                                    tooltip="Seconds at which each picture of environment is reached, e.g. 0, 5, 10: the surroundings go over "
                                            "from one to the next. Empty = the first picture all the time."),
                    io.String.Input("env_maps_json", default="", optional=True, advanced=True,
                                    tooltip="The same with files of ComfyUI's input folder, as text: [{t, src, easing}], e.g. "
                                            '[{"t": 0, "src": "noon.hdr"}, {"t": 10, "src": "dusk.hdr"}].'),
                    io.Combo.Input("environment_color_space", options=["sRGB", "linear"], default="sRGB", optional=True,
                                   tooltip="What the values of the pictures in environment are. sRGB = an ordinary picture: png, jpg, webp or one "
                                           "made by a model. linear = light itself, as Load Image gives an .hdr or .exr file, dim or bright.")],
            outputs=[Object3D.Output("object3d")])

    @classmethod
    def execute(cls, light, intensity=3.0, color="#ffffff", range=0.0, outer_cone_angle=30.0, inner_cone_angle=20.0,
                rect_width=2.0, rect_height=1.0, volume=0.0, ground_color="#444444", cast_shadow=True, radius=0.0,
                fill=0.6,
                sky_color="#ffffff", fill_ground_color="#606060", lights_json="", environment=None,
                environment_src="", env_intensity=1.0, env_rotation=0.0, env_background=False,
                env_preset="none", caustics=False, only="", env_times="", env_maps_json="",
                environment_color_space="sRGB", **kw) -> io.NodeOutput:
        pos, tgt = _vec(kw, "position", (2, 4, 3)), _vec(kw, "target", (0, 0, 0))
        lights = []
        if light != "none":
            L: dict = {"type": light, "color": color.strip() or "#ffffff", "intensity": intensity}
            if light not in ("ambient", "hemisphere"):
                L["position"] = dict(zip("xyz", pos))
            if light in ("directional", "spot", "rectArea"):
                L["target"] = dict(zip("xyz", tgt))
            if light in ("point", "spot") and range > 0:
                L["range"] = range
            if light == "spot":
                L.update(outer_cone_angle=outer_cone_angle, inner_cone_angle=min(inner_cone_angle, outer_cone_angle))
                if volume > 0:
                    L["volume"] = volume
            if light == "rectArea":
                L.update(width=rect_width, height=rect_height)
            if light == "hemisphere":
                L["ground_color"] = ground_color
            if not cast_shadow:
                L["cast_shadow"] = False
            if light in ("directional", "point", "spot") and radius > 0:
                L["radius"] = radius
            if light not in ("ambient", "hemisphere"):
                L.update({"caustics": True} if caustics else {}, **({"only": names(only)} if names(only) else {}))
            lights.append(L)
        more = parse_json(lights_json, "lights_json", [])
        lights += more if isinstance(more, list) else [more]
        p: dict = {"lights": lights}
        if fill > 0:
            p["environment"] = {"color": sky_color, "ground_color": fill_ground_color, "intensity": fill}
        maps = env_keys(environment, environment_color_space, env_times, env_maps_json)
        if maps:
            p["env_maps"] = maps
        elif environment is not None:
            p["env_map"] = surroundings_refs(environment[:1], environment_color_space)[0]
        elif environment_src.strip():
            p["env_map"] = norm_src(environment_src)
            resolver().resolve(p["env_map"])
        elif env_preset != "none":
            p["env_preset"] = env_preset
        if p.keys() & {"env_map", "env_maps", "env_preset"}:
            p.update({k: v for k, v, d in (("env_intensity", env_intensity, 1.0), ("env_rotation", env_rotation, 0.0),
                                           ("env_background", env_background, False)) if v != d})
        return io.NodeOutput(_obj("lights", p))

    @classmethod
    def fingerprint_inputs(cls, environment=None, environment_src="", env_maps_json="", **kw):
        files = [environment_src] if environment is None and (environment_src or "").strip() else []
        return [src_mtime(f) for f in (*files, *SRC.findall(env_maps_json or ""))] or None


class Scene3D(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        o = lambda n, **k: param_input("layer", "scene3d", n, optional=True, **k)  # noqa: E731
        return io.Schema(
            node_id="C2V_3DScene", display_name="3D Scene", category=CAT3,
            description="Puts 3D objects, a camera and lights together as one layer. The layers below show around the objects.",
            inputs=[io.Autogrow.Input("objects", template=io.Autogrow.TemplatePrefix(
                        Object3D.Input("object"), prefix="object", min=1, max=100),
                        tooltip="What is in the scene: models, primitives, cameras, lights."),
                    *timing_inputs(), o("width"), o("height"), o("background"), o("camera"),
                    io.Combo.Input("tone_mapping", options=list(TONE_MAPPING), default="neutral", optional=True,
                                   tooltip="How very bright light is brought into the range of the picture: neutral keeps the colours, aces, "
                                           "agx and cineon look like film, none cuts off at white."),
                    o("exposure"),
                    io.Combo.Input("shadows", options=list(SHADOWS), default="off", optional=True,
                                   tooltip="Shadows: off, basic (hard edges), pcf (smooth edges), vsm (soft)."),
                    o("shadow_map_size", advanced=True), o("antialias", advanced=True),
                    o("supersample", advanced=True),
                    io.Combo.Input("engine", options=list(ENGINES), default="pygfx", optional=True,
                                   advanced=True, tooltip="What draws the scene: pygfx is fast; raycast draws like "
                                                          "ComfyUI's Render Mesh, slower; blender uses the Blender "
                                                          "installed on this machine, so that metal and glass mirror the "
                                                          "things around them, a second or more per frame."),
                    _f("reflection", 0.0, "Mirror reflection in a floor at height reflection_y: the scene drawn from "
                                          "below the floor, under the scene, at this opacity; 0 = none. The floor "
                                          "lets it through where its opacity is below 1 (or where there is no floor).",
                       0.0, 1.0),
                    _f("reflection_y", 0.0, "Height of the reflecting floor, scene units."),
                    _f("reflection_blur", 0.004, "Blur of the reflection, fraction of the canvas.", 0.0),
                    o("fog"), o("fog_near"), o("fog_far"),
                    o("ambient_occlusion"), o("ao_radius", advanced=True),
                    o("bloom"), o("bloom_threshold"), o("bloom_radius"), o("ray_traced_shadows", advanced=True),
                    o("samples", advanced=True), o("bounces", advanced=True), o("clamp", advanced=True),
                    o("volume_bounces", advanced=True), o("noise_threshold", advanced=True)],
            outputs=[Layer.Output("layer")])

    @classmethod
    def execute(cls, objects, start=0.0, duration=0.0, tone_mapping="neutral", shadows="off", shadow_map_size=2048,
                engine="pygfx", reflection=0.0, reflection_y=0.0, reflection_blur=0.004,
                fog="", fog_near=5.0, fog_far=30.0, ambient_occlusion=0.0, ao_radius=0.25, bloom=0.0,
                bloom_threshold=1.0, bloom_radius=0.04, samples=128, bounces=12, clamp=10.0,
                volume_bounces=8, noise_threshold=0.015, **kw) -> io.NodeOutput:
        objs = ordered(objects)
        if not objs:
            raise ValueError("3D Scene: connect at least one object")
        p = complete("layer", "scene3d", {"objects": objs, **kw})
        if str(fog or "").strip():
            p.update(fog=fog.strip(), fog_near=fog_near, fog_far=fog_far)
        if ambient_occlusion > 0:
            p.update(ambient_occlusion=ambient_occlusion, ao_radius=ao_radius)
        if bloom > 0:
            p.update(bloom=bloom, bloom_threshold=bloom_threshold, bloom_radius=bloom_radius)
        for k, v, d in (("tone_mapping", tone_mapping, "neutral"), ("shadows", shadows, "off"),
                        ("shadow_map_size", shadow_map_size, 2048),
                        ("engine", engine, "pygfx"), ("samples", samples, 128), ("bounces", bounces, 12), ("clamp", clamp, 10.0),
                        ("volume_bounces", volume_bounces, 8), ("noise_threshold", noise_threshold, 0.015)):
            if v != d:
                p[k] = v
        if reflection <= 0:
            return io.NodeOutput(layer_out("scene3d", p, start, duration))
        mirrored = layer("scene3d", {**p, "objects": [mirror_object(o, reflection_y) for o in objs]},
                         name="reflection", chain=[entry("transform", {"scale": [-1, 1], "opacity": reflection})])
        if reflection_blur > 0:
            mirrored = chain_in(mirrored, "effect", {"name": "blur", "radius": round(reflection_blur / 2.3, 6)}, {"radius": "reflection_blur / 2.3"})
        return io.NodeOutput(layer_out("group", {}, start, duration, children=[mirrored, layer("scene3d", p)]))


def _flip(v, h):
    return [v[0], 2 * h - v[1], v[2]] if isinstance(v, (list, tuple)) and len(v) == 3 else v


def mirror_object(o: dict, h: float) -> dict:
    kind, p = o["kind"], dict(o["params"])
    if kind == "camera":
        if o.get("chain"):
            raise ValueError("3D Scene reflection: move the camera with keys (keys_json or connected cameras), not "
                             "with Animate or Transform 3D")
        if p.get("quaternion") or any(k.get("quaternion") for k in p.get("keys") or []):
            raise ValueError("3D Scene reflection: cameras with a quaternion are not mirrored; use target")
        down = lambda u: [u[0], -u[1], u[2]]  # noqa: E731
        p["position"] = _flip(p.get("position", [0, 0, 5]), h)
        p["target"] = _flip(p.get("target", [0, 0, 0]), h)
        p["up"] = down(p.get("up") or [0, 1, 0])
        p["keys"] = [{**k, **{f: _flip(k[f], h) for f in ("position", "target") if f in k},
                      **({"up": down(k["up"])} if "up" in k else {})} for k in p.get("keys") or []]
        if not p["keys"]:
            del p["keys"]
    elif kind == "lights":
        def light(L):
            L = dict(L)
            for f in ("position", "target"):
                if isinstance(L.get(f), dict):
                    L[f] = {**L[f], "y": 2 * h - float(L[f].get("y", 0))}
            if L.get("type") == "hemisphere":
                L["color"], L["ground_color"] = L.get("ground_color", "#444444"), L.get("color", "#ffffff")
            return L
        p["lights"] = [light(L) for L in p.get("lights") or []]
        env = p.get("environment")
        if isinstance(env, dict) and env.get("ground_color"):
            p["environment"] = {**env, "color": env["ground_color"], "ground_color": env.get("color", "#ffffff")}
    return {**o, "params": p}


class Transform3D(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_Transform3D", display_name="Transform 3D", category=CAT3,
            description="Moves and turns a 3D object on top of its own placement: x / y add to its position (scene "
                        "units), rotations turn it after its own rotation. "
                        "Several Transform 3D nodes add up.",
            inputs=[Object3D.Input("target", display_name="object to place", tooltip="The object, light or camera to move."),
                    _f("x", 0.0, "Moves it, scene units."),
                    _f("y", 0.0, "Moves it, scene units."),
                    _f("rotation_x", 0.0, "Degrees about X."), _f("rotation_y", 0.0, "Degrees about Y."),
                    _f("rotation", 0.0, "Degrees about Z (on a camera: roll).")],
            outputs=[Object3D.Output("target", display_name="placed object")])

    @classmethod
    def execute(cls, target, **kw) -> io.NodeOutput:
        params = {k: v for k, v in kw.items() if v}
        return io.NodeOutput(chain_in(target, "transform", params) if params else target)


class LayersImport(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_LayersImport", display_name="Layers Import", category=f"{CAT}/Composition",
            description="Layers made with core's Add Layer or Layers From Bounding Boxes, as a group of picture layers with their "
                        "place, opacity, blend mode, rotation and masks.",
            inputs=[io.Layers.Input("layers", tooltip="The layers, from Add Layer or Layers From Bounding Boxes."), *timing_inputs()],
            outputs=[Layer.Output("layer")])

    @classmethod
    def execute(cls, layers, start=0.0, duration=0.0) -> io.NodeOutput:
        return io.NodeOutput(layers_group(layers, start, duration))


def layers_group(doc: dict, start: float = 0.0, duration: float = 0.0) -> dict:
    items = [i for i in (doc or {}).get("layers") or [] if isinstance(i, dict) and i.get("image") is not None]
    frames = []
    for item in sorted(items, key=lambda i: int(i.get("z_index", 0) or 0)):
        img = item["image"]
        for n in range(img.shape[0]):
            mask = item.get("mask")
            if mask is not None and mask.ndim == 3:
                mask = mask[min(n, mask.shape[0] - 1):min(n, mask.shape[0] - 1) + 1]
            w = int(item.get("w") or 0) or int(img.shape[2])
            h = int(item.get("h") or 0) or int(img.shape[1])
            one = img[n:n + 1]
            if one.shape[-1] == 4:
                alpha = one[..., 3]
                mask = 1.0 - alpha * (1.0 - _fit_mask(mask, alpha.shape[1:])) if mask is not None else 1.0 - alpha
                one = one[..., :3]
            frames.append((item, one, mask, w, h))
    if not frames:
        raise ValueError("Layers Import: the document has no raster layers")
    canvas = doc.get("canvas")
    if isinstance(canvas, (list, tuple)) and len(canvas) == 2 and canvas[0] and canvas[1]:
        cw, ch = int(canvas[0]), int(canvas[1])
    else:
        cw, ch = 1, 1
        for i, _, _, w, h in frames:
            bx, by, bw, bh = _placed_bounds(float(i.get("x", 0) or 0), float(i.get("y", 0) or 0), w, h,
                                            float(i.get("rotation", 0) or 0))
            cw, ch = max(cw, bx + bw), max(ch, by + bh)
    kids = []
    for item, img, mask, w, h in frames:
        x, y = float(item.get("x", 0) or 0), float(item.get("y", 0) or 0)
        tr: dict = {"x": round((x + w / 2) / cw, 6), "y": round((y + h / 2) / ch, 6)}
        if item.get("rotation"):
            tr["rotation"] = round(math.degrees(float(item["rotation"])), 4)
        op = float(item.get("opacity", 1.0)) * (1.0 if item.get("visible", True) else 0.0)
        if op != 1.0:
            tr["opacity"] = op
        blend = item.get("blend_mode", "normal")
        if blend != "normal" and blend in BLEND_MODES:
            tr["blend"] = blend
        sx, sy = -1.0 if item.get("flip_h") else 1.0, -1.0 if item.get("flip_v") else 1.0
        if (sx, sy) != (1.0, 1.0):
            tr["scale"] = [sx, sy]
        kids.append(layer("image", {"src": image_ref(img, mask), "width": round(w / cw, 6), "height": round(h / ch, 6),
                                    "fit": "fill"}, chain=[entry("transform", tr)], name=item.get("name") or None))
    return layer_out("group", {}, start, duration, children=kids)


def _fit_mask(mask, hw):
    import torch.nn.functional as tf
    m = mask[:1].float()
    return m if tuple(m.shape[1:]) == tuple(hw) else tf.interpolate(m[:, None], size=tuple(hw), mode="bilinear")[:, 0]


def _placed_bounds(x, y, w, h, rotation):
    cx, cy, c, s = x + w / 2, y + h / 2, math.cos(rotation), math.sin(rotation)
    xs = [cx + dx * c - dy * s for dx, dy in ((-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2))]
    ys = [cy + dx * s + dy * c for dx, dy in ((-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2))]
    bx, by = math.floor(min(xs)), math.floor(min(ys))
    return bx, by, max(1, math.ceil(max(xs)) - bx), max(1, math.ceil(max(ys)) - by)


NODES = [Model3D, Primitive3D, Camera3D, Lights3D, Scene3D, Group3D, Instances3D, Emitter3D, Transform3D, LayersImport]

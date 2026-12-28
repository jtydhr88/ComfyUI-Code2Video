from __future__ import annotations

import torch
from comfy_api.latest import io

from ..media import probe_video
from ..kinds.device import SCREEN_ASPECT
from ..schema.build import entry
from .common import CAT, Layer, Object3D, image_ref, layer_out, number, param_input, resolver, timing_inputs, video_ref
from .kindparams import convert, optional

DEVICE_OPT = ["width", "screen_aspect", "theme", "color", "accent", "screen_color", "title", "url", "url_size", "url_color",
              "shadow", "reflection"]
DEVICE_ADV = {"color", "accent", "screen_color", "screen_aspect", "url_color"}
SLAB = {"phone": (0.04, 0.15), "tablet": (0.05, 0.07)}
BODY = {"dark": "#1c1d21", "light": "#dcdee3"}


def screen_layer(screen, fit: str) -> dict:
    if isinstance(screen, dict):
        return screen
    box = {"width": 1.0, "height": 1.0, "fit": fit}
    if isinstance(screen, torch.Tensor):
        return layer_out("image", {"src": image_ref(screen), **box}, 0.0, 0.0)
    ref = video_ref(screen)
    info = probe_video(resolver().resolve(ref))
    return layer_out("video", {"src": ref, **box}, 0.0, info["duration"])


class DeviceMockup(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_DeviceMockup", display_name="Device Mockup", category=f"{CAT}/Layers",
            description="A generic device frame (phone, tablet, laptop, browser window, monitor, app window) whose "
                        "screen shows a layer (its places and sizes then count on the screen, not the canvas), a picture or a "
                        "video. Tilt it with Transform (perspective, rotation_x, rotation_y). object3d is the same device "
                        "for a 3D Scene.",
            inputs=[param_input("layer", "device", "device"),
                    io.MultiType.Input("screen", types=[Layer, io.Image, io.Video], optional=True,
                                       tooltip="What the screen shows: a layer (a Group for several), a picture or "
                                               "a video."),
                    io.Combo.Input("screen_fit", options=["cover", "contain", "fill"], default="cover", optional=True,
                                   tooltip="How a picture or video fits the screen: cover fills it and cuts the "
                                           "edges off, contain shows all of it, fill stretches it."),
                    *optional("device", DEVICE_OPT, DEVICE_ADV), *timing_inputs(),
                    number("thickness", 0.08, "object3d: how thick the device is, against its width.", "share", 0.0, advanced=True)],
            outputs=[Layer.Output("layer"), Object3D.Output("object3d", tooltip="The same device for a 3D Scene, one unit wide, with "
                                                                             "the screen playing on it. For a real product load "
                                                                             "its file with 3D Model.")])

    @classmethod
    def execute(cls, device, screen=None, screen_fit="cover", start=0.0, duration=0.0, thickness=0.08,
                **kw) -> io.NodeOutput:
        params = convert("device", kw)
        params["device"] = device
        kids = [screen_layer(screen, screen_fit)] if screen is not None else []
        return io.NodeOutput(layer_out("device", params, start, duration, children=kids),
                             device_3d(device, params, screen, thickness, screen_fit))


def device_3d(device: str, params: dict, screen, thickness: float, fit: str = "cover") -> dict:
    a = float(params.get("screen_aspect") or 0) or SCREEN_ASPECT[device]
    bez, rad = SLAB.get(device, SLAB["tablet"])
    sw, depth = 1 - 2 * bez, max(float(thickness), 1e-3)
    sh = sw / a
    body = {"shape": "box", "size": [1.0, sh + 2 * bez, depth], "radius": rad,
            "color": params.get("color") or BODY.get(params.get("theme", "dark"), BODY["dark"]), "metalness": 0.6,
            "roughness": 0.35}
    face = {"shape": "plane", "size": [sw, sh, 1.0], "radius": max(rad - bez, 0.0), "material": "basic",
            "color": "#ffffff", "position": [0.0, 0.0, depth / 2 + 0.002]}
    src, faces = None, [face]
    if isinstance(screen, torch.Tensor):
        face["texture"] = image_ref(screen)
        src = screen.shape[2] / screen.shape[1]
    elif screen is not None and not isinstance(screen, dict):
        face["video"] = video_ref(screen)
        vw, vh = screen.get_dimensions()
        src = vw / vh
    elif screen is not None:
        face.update(layer=screen, layer_background=params.get("screen_color") or "#000000")
    else:
        face["color"] = params.get("screen_color") or "#000000"
    k = (sw / sh) / src if src else 1.0
    if src and fit == "contain":
        w, h = sw * min(1 / k, 1.0), sh * min(k, 1.0)
        back = {**{n: face[n] for n in ("shape", "size", "radius", "material", "position")}, "color": params.get("screen_color") or "#000000"}
        face.update(size=[w, h, 1.0], radius=max(face["radius"] - max(sw - w, sh - h) / 2, 0.0), position=[0.0, 0.0, depth / 2 + 0.004])
        faces = [back, face]
    elif src and fit == "cover":
        face["texture_region"] = [round((1 - k) / 2, 6), 0.0, round((1 + k) / 2, 6), 1.0] if k < 1 else \
            [0.0, round((1 - 1 / k) / 2, 6), 1.0, round((1 + 1 / k) / 2, 6)]
    glass = {**{n: faces[0][n] for n in ("shape", "size", "radius")}, "color": "#ffffff", "roughness": 0.05,
             "transmission": 1.0, "position": [0.0, 0.0, face["position"][2] + 0.002]}
    kids = [{**entry("primitive", p), "chain": []} for p in (body, *faces, glass)]
    return {**entry("group", {"objects": kids}), "chain": []}


NODES = [DeviceMockup]

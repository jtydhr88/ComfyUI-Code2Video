from __future__ import annotations

from math import ceil
from pathlib import Path

import bpy
import numpy as np

from . import apply, build, instances
from .lights import Lamps, Sky
from .models import Model
from .post import Post, pixels
from .sprites import Sprites

ENOUGH = 0.015


def new_scene(device: str, clear: bool):
    sc = bpy.data.scenes.new("c2v")
    r, c, out = sc.render, sc.cycles, sc.render.image_settings
    r.engine, r.resolution_percentage, r.use_persistent_data, r.film_transparent = "CYCLES", 100, True, clear
    out.file_format, out.color_mode, out.color_depth, out.exr_codec = "OPEN_EXR", "RGBA", "16", "NONE"
    r.motion_blur_position, r.motion_blur_shutter = "START", 1.0
    c.device = "CPU" if device == "CPU" else "GPU"
    c.use_adaptive_sampling, c.adaptive_threshold = True, ENOUGH
    c.use_denoising, c.denoiser = True, "OPTIX" if device == "OPTIX" else "OPENIMAGEDENOISE"
    return sc


def render(sc, w: int, h: int, samples: int) -> np.ndarray:
    path = Path(bpy.app.tempdir, "frame.exr")
    r = sc.render
    r.resolution_x, r.resolution_y, r.filepath, sc.cycles.samples = w, h, str(path), samples
    bpy.ops.render.render(write_still=True, scene=sc.name)
    return pixels(path, w, h)


def limit(c, bounces: int, clamp: float, volume_bounces: int, noise_threshold: float) -> None:
    c.max_bounces = c.transmission_bounces = bounces
    c.diffuse_bounces = c.glossy_bounces = ceil(bounces / 3)
    c.transparent_max_bounces, c.sample_clamp_indirect = max(8, ceil(2 * bounces / 3)), clamp
    c.volume_bounces, c.use_adaptive_sampling, c.adaptive_threshold = volume_bounces, noise_threshold > 0, noise_threshold


def shapes(it: dict) -> list:
    return it["model"].shown() if "model" in it else [it[k] for k in ("object", "template") if k in it]


class Stage:
    def __init__(self, desc: dict, studio: dict | None, device: str):
        self.scene = sc = new_scene(device, True)
        self.root = self.link(bpy.data.objects.new("c2v", None))
        self.items = [self.build(o) for o in desc["objects"]]
        self.sprites = Sprites(sc) if any(o["kind"] == "emitter" for o in desc["objects"]) else None
        self.keyed: list = []
        env = next((o["env_maps"] for o in desc["objects"] if o.get("env_maps")), None)
        self.sky, self.lamps, self.post = Sky(sc, env, studio), Lamps(sc), Post(sc)
        sc.camera = self.link(bpy.data.objects.new("c2v", bpy.data.cameras.new("c2v")))
        sc.camera.rotation_mode = "QUATERNION"
        self.behind = None
        if env:
            self.behind = new_scene(device, False)
            self.behind.collection.objects.link(sc.camera)
            self.behind.camera, self.behind.world = sc.camera, sc.world

    def link(self, ob):
        self.scene.collection.objects.link(ob)
        return ob

    def build(self, o: dict) -> dict:
        it = {"kind": o["kind"]}
        if o["kind"] == "primitive":
            it.update(build.primitive(o, self.root))
            self.link(it["object"])
        elif o["kind"] == "instances":
            it.update(instances.instances(o, self.root))
            self.link(it["object"])
        elif o["kind"] == "model":
            it["model"] = Model(o, self.root, self.link)
        return it

    def apply(self, state: dict, w: int, h: int) -> None:
        shadow = 0.0
        for it, st in zip(self.items, state["objects"]):
            if "model" in it:
                it["model"].apply(st)
            if st is None or "object" not in it:
                continue
            it["object"].hide_render = not st["vis"]
            if st["vis"]:
                (instances if it["kind"] == "instances" else apply).apply(it, st)
                if it["object"].is_shadow_catcher:
                    shadow = max(shadow, st["op"])
        air, lights = state.get("air") or {}, state["lights"]
        self.sky.apply(lights)
        self.lamps.apply(lights, air.get("volumes") or [], [shapes(it) for it in self.items])
        limit(self.scene.cycles, **state["paths"])
        self.post.apply(air.get("fog"), state["bloom"], shadow or 1.0, bool(state["haze"]))
        if self.sprites:
            self.sprites.apply(state["particles"], state["camera"])
        apply.camera(self.scene.camera, state["camera"], w, h)

    def movers(self, state: dict) -> dict:
        seen = [it for it, st in zip(self.items, state["objects"]) if st and st["vis"]]
        shown = [ob for it in seen for ob in (it["model"].shown() if "model" in it else [it["object"]])]
        lamps = self.lamps
        return apply.movers([*shown, *lamps.lamps, *lamps.beams, *lamps.shafts, self.scene.camera])

    def expose(self, state: dict, w: int, h: int, opened: dict | None) -> None:
        apply.still(self.keyed)
        self.keyed, models = [], [it["model"] for it in self.items if "model" in it]
        if opened:
            self.apply(opened, w, h)
            before, marks = self.movers(opened), [m.marks() for m in models]
        self.apply(state, w, h)
        if opened:
            self.keyed = apply.moved(before, self.movers(state)) + [k for m, was in zip(models, marks) for k in m.blurred(was)]
        for sc in filter(None, (self.scene, self.behind)):
            sc.render.use_motion_blur = bool(self.keyed) or bool(opened) and any(m.flows() for m in models)

    def frame(self, state: dict, w: int, h: int, samples: int, opened: dict | None) -> np.ndarray:
        self.expose(state, w, h, opened)
        self.scene.cycles.film_transparent_glass = not (state["lights"]["env_map"] or {}).get("background")
        self.scene.render.film_transparent = not state["sky_inside"]
        img = render(self.scene, w, h, samples)
        return np.stack([img, self.post.volume(w, h)]) if state["haze"] else img

    def surroundings(self, state: dict, w: int, h: int, samples: int, opened: dict | None) -> np.ndarray:
        self.expose(state, w, h, opened)
        return render(self.behind, w, h, samples)

    def close(self) -> None:
        for sc in filter(None, (self.behind, self.scene)):
            bpy.data.scenes.remove(sc)
        bpy.data.orphans_purge(do_recursive=True)

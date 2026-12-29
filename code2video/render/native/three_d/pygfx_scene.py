from __future__ import annotations

import numpy as np

from .gpu import pygfx_ns
from .pygfx_build import Building
from .pygfx_draw import Drawing
from .pygfx_looks import Looks
from .pygfx_state import FrameState


def ray_caster(mat) -> bool:
    return float(getattr(mat, "alpha_test", 0) or 0) > 0


class Scene(Building, Looks, FrameState, Drawing):
    def __init__(self, desc: dict):
        self.G = G = pygfx_ns()
        gfx = G.gfx
        self.scene = gfx.Scene()
        self.items: list = []
        self.warnings: list[str] = []
        self.lights_out: list = []
        self.light_sig = None
        self.renderers: dict = {}
        self.env = None
        self.env_key = None
        self.env_pair = (None, None)
        self.env_bg = None
        self.cam = G.ThreeCamera()
        self.post = G.PostPass()
        self.tone = G.TonePass()
        self.bokeh = G.BokehPass()
        self.air = G.AirPass()
        self.ao = G.AoPass()
        self.sparks = G.ParticlePass()
        self.bloom = G.BloomPass()
        self.depth_copy = G.DepthCopy()
        self.mask = G.LensMask()
        self.resample = G.LensResample()
        self.views: dict = {}
        self.turned(None)
        self.desc = desc
        self.skin = None
        self.textures: dict = {}
        self.frame_warnings: list[str] = []
        self.back = None
        self.rays = None
        self.pbr: list = []
        self.matcaps: dict = {}
        self.twin_mats: dict = {}
        self.twin_pairs: list = []
        self.twin_of: dict = {}
        self.twin_meshes: list = []
        for i, o in enumerate(desc["objects"]):
            kind = o["kind"]
            it = {"kind": kind, "index": o.get("top", i), "label": o.get("label", f"objects[{i}]")}
            if kind in ("primitive", "instances"):
                it.update(self.build_primitive(o))
            elif kind == "model":
                it.update(self.build_model(o))
            elif kind == "lights":
                it["env_maps"] = o.get("env_maps")
            if "holder" in it:
                self.scene.add(it["holder"])
            it["rays"] = any(ray_caster(m.material) for m in it.get("meshes", ()))
            self.items.append(it)
        if any(o["kind"] == "emitter" for o in desc["objects"]):
            self.scene.add(gfx.Mesh(gfx.Geometry(positions=np.zeros((3, 3), np.float32),
                                                 indices=np.array([[0, 1, 2]], np.int32)), gfx.MeshBasicMaterial()))
        self.std = [m for it in self.items for m in it.get("mats", ())
                    if isinstance(m, (G.HemiStandardMaterial, G.HemiPhongMaterial))]
        self.pbr = [m for m in self.std if isinstance(m, G.HemiStandardMaterial)]

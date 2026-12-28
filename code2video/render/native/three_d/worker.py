from __future__ import annotations

import gc
import sys
from collections import OrderedDict

import numpy as np

from .. import raycast
from .gpu import SETTINGS, adapter_info, pygfx_ns
from .pygfx_scene import Scene

SCENES_KEPT = 4


def release() -> None:
    from pygfx.renderers.wgpu.engine.utils import gpu_caches
    gpu_caches.bindings.disable()
    gpu_caches.bindings.enable()
    gc.collect()
    if "torch" in sys.modules:
        sys.modules["torch"].cuda.empty_cache()


class Handler:
    def __init__(self):
        self.info = adapter_info()
        pygfx_ns()
        self.scenes: OrderedDict[str, Scene] = OrderedDict()

    def scene(self, key: str) -> Scene | None:
        sc = self.scenes.get(key)
        if sc is not None:
            self.scenes.move_to_end(key)
        return sc

    def handle(self, op: str, args: dict, ctx):
        if op == "info":
            raycast.DEVICE = args["device"]
            return self.info
        if op == "load":
            SETTINGS["shadow_map_size"] = int(args["desc"].get("shadow_map_size") or 2048)
            sc = Scene(args["desc"])
            self.scenes[args["key"]] = sc
            if len(self.scenes) > SCENES_KEPT:
                self.scenes.popitem(last=False)
                release()
            return {"durations": [it.get("duration", 0.0) for it in sc.items],
                    "durations2": [it.get("duration2", 0.0) for it in sc.items], "skinned": [bool(it.get("skinned")) for it in sc.items],
                    "deforms": [bool(it.get("deforms")) for it in sc.items], "warnings": sc.warnings}
        sc = self.scene(args["key"])
        if sc is None:
            return {"missing": True}
        sc.apply(args["state"])
        if op == "frame":
            sc.render(args["state"], args["w"], args["h"], ctx.frame(), args.get("shadows_off"))
            warn, sc.frame_warnings = sc.frame_warnings, []
            return {"warnings": warn}
        if op == "light":
            d = sc.light(args["state"], args["w"], args["h"], int(args["light"]))
            ctx.frame().reshape(-1)[:d.nbytes] = d.view(np.uint8).reshape(-1)
            return {}
        if op == "passes":
            res = sc.passes(args["state"], args["w"], args["h"], args["names"])
            f = ctx.frame().reshape(-1)
            meta, off = {}, 0
            for name, a in res.items():
                b = np.ascontiguousarray(a).view(np.uint8).reshape(-1)
                f[off:off + b.size] = b
                meta[name] = {"offset": off, "dtype": str(a.dtype), "shape": list(a.shape)}
                off += b.size
            return {"passes": meta}
        raise ValueError(f"unknown op {op}")

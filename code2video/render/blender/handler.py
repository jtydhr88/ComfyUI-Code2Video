from __future__ import annotations

import shutil
from collections import OrderedDict

import bpy
import numpy as np

from . import export, seen
from .stage import Stage

STAGES_KEPT = 4
DEVICES = ("OPTIX", "CUDA", "HIP", "ONEAPI", "METAL")


def pick_device() -> tuple[str, list[str]]:
    prefs = bpy.context.preferences.addons["cycles"].preferences
    for kind in DEVICES:
        try:
            prefs.compute_device_type = kind
        except TypeError:
            continue
        prefs.get_devices()
        names = [d.name for d in prefs.devices if d.type == kind]
        if names:
            for d in prefs.devices:
                d.use = d.type == kind
            return kind, names
    prefs.compute_device_type = "NONE"
    return "CPU", []


class Handler:
    def __init__(self):
        kind, names = pick_device()
        self.info = {"version": bpy.app.version_string, "device": kind, "names": names}
        self.stages: OrderedDict[str, Stage] = OrderedDict()

    def handle(self, op: str, args: dict, ctx) -> dict:
        if op == "info":
            return self.info
        if op == "load":
            self.stages[args["key"]] = Stage(args["desc"], args.get("studio"), self.info["device"])
            while len(self.stages) > STAGES_KEPT:
                self.stages.popitem(last=False)[1].close()
            return {}
        if op in ("frame", "surroundings", "index"):
            stage = self.stages.get(args["key"])
            if stage is None:
                return {"missing": True}
            self.stages.move_to_end(args["key"])
            if op == "index":
                img, objects = seen.index(stage, args["state"], args["w"], args["h"], args["around"], args["places"])
            else:
                img, objects = getattr(stage, op)(args["state"], args["w"], args["h"], args["samples"], args.get("opened")), None
            ctx.frame().reshape(-1).view(np.float32)[:] = img.ravel()
            return {"objects": objects}
        if op == "convert":
            self.stages.clear()
            try:
                return {"files": export.convert(**args)}
            finally:
                bpy.ops.wm.read_factory_settings()
                pick_device()
        raise ValueError(f"unknown op {op}")

    def close(self) -> None:
        shutil.rmtree(bpy.app.tempdir, ignore_errors=True)

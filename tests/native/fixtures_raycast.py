from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image

from tests import fixtures_3d as F3


def morph_glb(path: Path) -> Path:
    pos, nrm, idx = F3.box(0.3, 1.6, 0.3)
    pos = pos + np.array([0, 0.8, 0], np.float32)
    dpos = np.zeros_like(pos)
    dpos[:, 0] = pos[:, 1] / 1.6
    g = F3.Glb()
    attrs = {"POSITION": g.acc(pos, "VEC3", 34962, True), "NORMAL": g.acc(nrm, "VEC3", 34962)}
    g.doc["materials"].append({"pbrMetallicRoughness": {"baseColorFactor": [0.2, 0.6, 0.95, 1], "metallicFactor": 0.0,
                                                        "roughnessFactor": 0.5}})
    g.doc["meshes"].append({"primitives": [{"attributes": attrs, "indices": g.acc(idx, "SCALAR", 34963),
                                            "material": 0, "targets": [{"POSITION": g.acc(dpos, "VEC3", None, True)}]}],
                            "weights": [0.0]})
    g.doc["nodes"] = [{"name": "column", "mesh": 0}]
    g.doc["scenes"][0]["nodes"] = [0]
    times = np.array([0, 1, 2], np.float32)
    g.doc["animations"] = [{"name": "lean", "samplers": [{"input": g.acc(times, "SCALAR", None, True),
                                                          "output": g.acc(np.array([0, 1, 0], np.float32), "SCALAR"),
                                                          "interpolation": "LINEAR"}],
                            "channels": [{"sampler": 0, "target": {"node": 0, "path": "weights"}}]}]
    return g.write(path)


def cutout_glb(path: Path) -> Path:
    a = np.zeros((128, 128, 4), np.uint8)
    a[..., :3] = (240, 200, 60)
    cells = (np.indices((128, 128)) // 32).sum(0) % 2
    a[..., 3] = np.where(cells == 0, 255, 0)
    g = F3.Glb()
    pos = np.array([[-1, -1, 0], [1, -1, 0], [1, 1, 0], [-1, 1, 0]], np.float32)
    uv = np.array([[0, 1], [1, 1], [1, 0], [0, 0]], np.float32)
    nrm = np.tile(np.array([[0, 0, 1]], np.float32), (4, 1))
    idx = np.array([0, 1, 2, 0, 2, 3], np.uint32)
    tex = g.image(Image.fromarray(a, "RGBA"))
    g.doc["materials"].append({"pbrMetallicRoughness": {"baseColorTexture": {"index": tex}, "metallicFactor": 0.0},
                               "alphaMode": "MASK", "alphaCutoff": 0.5, "doubleSided": True})
    attrs = {"POSITION": g.acc(pos, "VEC3", 34962, True), "NORMAL": g.acc(nrm, "VEC3", 34962),
             "TEXCOORD_0": g.acc(uv, "VEC2", 34962)}
    g.doc["meshes"].append({"primitives": [{"attributes": attrs, "indices": g.acc(idx, "SCALAR", 34963),
                                            "material": 0}]})
    g.doc["nodes"] = [{"name": "card", "mesh": 0}]
    g.doc["scenes"][0]["nodes"] = [0]
    return g.write(path)

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import TYPE_CHECKING

import numpy as np

from . import lens
from . import parts as P

if TYPE_CHECKING:
    from .client import Scene3DLayer


def project(cam: dict, w: int, h: int, pts: np.ndarray) -> np.ndarray:
    m = np.asarray(cam["matrix"], np.float64).reshape(4, 4)
    v = (np.c_[pts, np.ones(len(pts))] @ np.linalg.inv(m).T)[:, :3]
    aspect = w / max(h, 1)
    if cam.get("circle") is not None:
        return lens.project(cam, w, h, v)
    if cam.get("ortho"):
        nx, ny = v[:, 0] / (cam["ortho"] * aspect), v[:, 1] / cam["ortho"]
    else:
        t = math.tan(cam["fov"] / 2)
        z = np.maximum(-v[:, 2], 1e-9)
        nx, ny = v[:, 0] / z / (t * aspect), v[:, 1] / z / t
    return np.c_[(nx + 1) / 2 * w, (1 - ny) / 2 * h, -v[:, 2]]


def corners(lo, hi, n: int = 2) -> np.ndarray:
    return np.array([[x, y, z] for x in np.linspace(lo[0], hi[0], n) for y in np.linspace(lo[1], hi[1], n)
                     for z in np.linspace(lo[2], hi[2], n)], np.float64)


def transform_many(ms: np.ndarray, pts: np.ndarray) -> np.ndarray:
    return np.einsum("nij,vj->nvi", ms[:, :3, :3], pts).reshape(-1, 3) + np.repeat(ms[:, :3, 3], len(pts), 0)


def transform(m: np.ndarray, pts: np.ndarray) -> np.ndarray:
    return (np.c_[pts, np.ones(len(pts))] @ m.T)[:, :3]


class Anchors(Mapping):
    def __init__(self, layer: "Scene3DLayer", t: float, w: int, h: int):
        self.layer, self.t, self.w, self.h = layer, t, w, h
        self.st = self.cur = None
        self.cache: dict = {}
        self.vis: dict = {}

    def __iter__(self):
        return iter(())

    def __len__(self):
        return 0

    def target(self, name: str):
        if self.st is None:
            self.st = self.layer.state(self.t, self.w, self.h, upload=False)
            self.cur = self.layer.cur
        base, _, at = name.partition("@")
        obj, _, part = base.partition("/")
        idx = next((i for i, p in enumerate(self.cur["params"]) if p and p.get("name") == obj), None)
        return idx, part, at

    def world_points(self, name: str):
        idx, part, at = self.target(name)
        if idx is None:
            return None, None
        lay, W = self.layer, self.cur["worlds"]
        if at:
            xyz = [float(v) for v in at.replace(";", ",").split(",")]
            return idx, transform(W[idx], np.array([xyz[:3]]))
        if part:
            inf = lay.info.get(idx)
            b = P.part_box(inf, part, lay.node_worlds(idx, self.cur), lay.boxes(idx, self.cur)) if inf else None
            return (idx, transform(W[idx] @ lay.fits[idx], corners(*b, lay.lattice))) if b else (idx, None)
        return idx, self.object_points(idx)

    def object_points(self, i: int):
        lay, W, kind = self.layer, self.cur["worlds"], self.layer.objects[i].get("kind")
        if kind == "group":
            kids = [self.object_points(j) for j, p in enumerate(lay.parent) if p == i]
            kids = [k for k in kids if k is not None]
            return np.concatenate(kids) if kids else None
        b = lay.bounds(i, self.cur, self.t)
        if b is None:
            return None
        if kind == "model":
            return transform(W[i] @ lay.fits.get(i, np.eye(4)), corners(*b, lay.lattice))
        if kind == "instances":
            return transform(W[i], b)
        return transform(W[i], corners(*b, lay.lattice))

    def __getitem__(self, name: str):
        if name not in self.cache:
            idx, pts = self.world_points(name)
            out = None
            if pts is not None and len(pts):
                q = project(self.st["camera"], self.w, self.h, pts)
                q = q[q[:, 2] > 0]
                if len(q):
                    lo, hi = q[:, :2].min(0), q[:, :2].max(0)
                    out = {"x": float(lo[0] + hi[0]) / 2, "y": float(lo[1] + hi[1]) / 2,
                           "w": float(hi[0] - lo[0]), "h": float(hi[1] - lo[1])}
            self.cache[name] = out
        if self.cache[name] is None:
            raise KeyError(name)
        return self.cache[name]

    def distance(self, name: str) -> float | None:
        pts = self.world_points(name)[1]
        if pts is None or not len(pts):
            return None
        eye = np.asarray(self.st["camera"]["matrix"], np.float64).reshape(4, 4)[:3, 3]
        return float(np.linalg.norm(pts.mean(0) - eye))

    def visible(self, name: str) -> float:
        idx, pts = self.world_points(name)
        if pts is None or not len(pts):
            return 0.0
        c = project(self.st["camera"], self.w, self.h, pts.mean(0, keepdims=True))[0]
        x, y = int(c[0]), int(c[1])
        if c[2] <= 0 or not (0 <= x < self.w and 0 <= y < self.h) or \
                not lens.lit(self.st["camera"], self.w, self.h, c[0], c[1]):
            return 0.0
        if not self.vis:
            self.vis = self.layer.passes(self.t, self.w, self.h, ("depth", "object_id"))
        d, oid = float(self.vis["depth"][y, x]), int(self.vis["object_id"][y, x])
        own = "@" not in name and oid == self.layer.flat[idx]["top"]
        return 1.0 if own or d >= c[2] * (1 - 1e-3) - 1e-3 else 0.0

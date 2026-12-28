from __future__ import annotations

import math

import numpy as np
import torch

from . import lens
from . import parts as P
from .anchors import project

DIRS = np.array([(x, y, z) for x in (-1, 0, 1) for y in (-1, 0, 1) for z in (-1, 0, 1) if x or y or z], np.float64)
DIRS /= np.linalg.norm(DIRS, axis=1, keepdims=True)
GRID = 64
SAMPLES = 2048
ARC = math.radians(1)
UNSEEN = ("unseen",)
UNCHECKED = ("instances", *UNSEEN)


def _r(v, n=4):
    if isinstance(v, (list, tuple, np.ndarray)):
        return [_r(x, n) for x in v]
    v = float(v)
    return round(v, n) if math.isfinite(v) else None


def unit(v: np.ndarray) -> np.ndarray:
    return v / max(float(np.linalg.norm(v)), 1e-12)


class Framing:
    def basis(self):
        m = np.asarray(self.cam["matrix"], np.float64).reshape(4, 4)
        eye, f, r, u = torch.tensor(np.stack([m[:3, 3], -m[:3, 2], m[:3, 0], m[:3, 1]]), dtype=torch.float32,
                                    device=self.dev)
        return m, eye, f, r, u

    def _off_surface(self, eye: torch.Tensor, dirs: torch.Tensor, pcs: list[dict]) -> torch.Tensor:
        eps = 1e-5 * max(1.0, float(eye.abs().max()))
        t, obj, back = self.cast(eye - eps * dirs, dirs, pcs)
        into = dirs[(obj >= 0) & ~back & (t <= 2 * eps)]
        return eye - eps * torch.nn.functional.normalize(into.sum(0), dim=0, eps=1e-6)

    def camera(self) -> dict:
        m, eye, f, r, u = self.basis()
        W, H = GRID, max(1, round(GRID * self.h / max(self.w, 1)))
        pcs = self.pieces(skip=UNCHECKED)
        dirs = torch.tensor(DIRS, dtype=torch.float32, device=self.dev)
        eye = self._off_surface(eye, dirs, pcs)
        rows, cols = np.divmod(np.arange(W * H), W)
        seen = np.broadcast_to(lens.lit(self.cam, W, H, cols + 0.5, rows + 0.5), W * H)
        pix = torch.arange(W * H, device=self.dev)[torch.from_numpy(seen.copy()).to(self.dev)]
        o, d, cos, unit = lens.rays(self.A, self.cam, (eye, f, r, u), H, W, pix)
        t, obj, _ = self.cast(o, d, pcs)
        depth = t * unit
        near = float(self.cam["near"])
        cut = (obj >= 0) & (t * cos < near)
        tc, oc, bc = self.cast(eye.expand_as(dirs), dirs, pcs)
        inside = None
        if bool((oc >= 0).all()) and bool(bc.all()) and len(set(oc.tolist())) == 1:
            inside = self.name(int(oc[0]))
        k = int(depth.argmin())
        c = int(tc.argmin())
        return {"eye": _r(m[:3, 3]), "forward": _r(-m[:3, 2]), "fov": _r(math.degrees(self.cam["fov"]), 3),
                "near": _r(near), "roll": _r(math.degrees(math.atan2(m[1, 0], m[1, 1])), 3), "inside": inside,
                "nearest": {"depth": _r(float(depth[k])), "on": self.name(int(obj[k]))} if int(obj[k]) >= 0 else None,
                "clipped": _r(float(cut.float().mean())), "clipped_objects": self.names(obj[cut]),
                "clearance": {"distance": _r(float(tc[c])), "on": self.name(int(oc[c]))} if int(oc[c]) >= 0 else None}

    def _screen(self, pts: np.ndarray) -> np.ndarray:
        q = project(self.cam, self.w, self.h, pts)
        return np.c_[q[:, 0] / self.w, q[:, 1] / self.h, q[:, 2]]

    def _pictured(self, q: np.ndarray) -> np.ndarray:
        return (q[:, 0] >= 0) & (q[:, 0] <= 1) & (q[:, 1] >= 0) & (q[:, 1] <= 1) & (q[:, 2] > float(self.cam["near"])) & \
            (q[:, 2] < float(self.cam["far"])) & lens.lit(self.cam, self.w, self.h, q[:, 0] * self.w, q[:, 1] * self.h)

    def _arcs(self, s: dict) -> np.ndarray:
        eye = self.basis()[1]
        c = self.tris(s) - eye
        a, b = c.reshape(-1, 3), c.roll(-1, 1).reshape(-1, 3)
        la, lb = a.norm(dim=-1).clamp_min(1e-12), b.norm(dim=-1).clamp_min(1e-12)
        ua, ub = a / la[:, None], b / lb[:, None]
        th = 2 * torch.atan2((ua - ub).norm(dim=-1), (ua + ub).norm(dim=-1))
        on = th > ARC
        a, b, la, lb, th = a[on], b[on], la[on], lb[on], th[on].clamp(max=math.pi - 1e-3)
        n = torch.ceil(th / ARC).long()
        k = torch.repeat_interleave(torch.arange(len(n), device=self.dev), n)
        f = (torch.arange(len(k), device=self.dev) - (n.cumsum(0) - n)[k]) / n[k]
        u, v = lb[k] * torch.sin((1 - f) * th[k]), la[k] * torch.sin(f * th[k])
        return (eye + (a[k] * u[:, None] + b[k] * v[:, None]) / (u + v)[:, None]).cpu().double().numpy()

    def _drawn(self, s: dict) -> np.ndarray:
        q = self._screen(np.r_[self.verts(s).cpu().double().numpy(), self._arcs(s)])
        at, d = lens.rim(self.cam, self.w, self.h)
        m, eye = self.basis()[:2]
        o = torch.tensor(d @ m[:3, :3].T, dtype=torch.float32, device=self.dev)
        t = self.cast(eye.expand_as(o), o, self.pieces(s, keep=True))[0].cpu().numpy()
        z = t * np.abs(d).max(1)
        return np.r_[q[self._pictured(q), :2], at[(z > float(self.cam["near"])) & (z < float(self.cam["far"]))]]

    def _seen(self, pts: torch.Tensor, own: dict | None) -> tuple[torch.Tensor, torch.Tensor]:
        _, eye, f, _, _ = self.basis()
        o = pts - f * ((pts - eye) @ f)[:, None] if self.cam["ortho"] is not None else eye.expand_as(pts)
        d = pts - o
        dist = d.norm(dim=-1)
        d = d / dist.clamp_min(1e-12)[:, None]
        reach = dist * (1 - 1e-4) - 1e-6
        q = self._screen(pts.cpu().double().numpy())
        frame = torch.tensor(self._pictured(q), device=self.dev)
        if own is None:
            return (self.cast(o, d, self.pieces(skip=UNSEEN))[0] >= reach) & frame, torch.ones_like(frame)
        mine = self.cast(o, d, self.pieces(own, keep=True))[0] >= reach
        return mine & (self.cast(o, d, self.pieces(own, skip=UNSEEN))[0] >= reach) & frame, mine

    def _facing(self, p: torch.Tensor, n: torch.Tensor) -> torch.Tensor:
        _, eye, f, _, _ = self.basis()
        to = -f.expand_as(p) if self.cam["ortho"] is not None else eye - p
        return (n * to).sum(-1) > 0

    def marker(self, s: dict) -> dict:
        i, at = s["index"], s["at"]
        mk = ((self.cur["params"][i] or {}).get("markers") or {}).get(at)
        if mk is None:
            try:
                xyz = [float(v) for v in at.replace(";", ",").split(",")]
            except ValueError:
                have = ", ".join((self.cur["params"][i] or {}).get("markers") or {}) or "none"
                raise ValueError(f"{s['ref']!r}: no marker {at!r} on {self.name(i)!r} (markers: {have}); a point is "
                                 "@x,y,z") from None
            mk = {"point": xyz[:3]}
        m = self.mats.get(i, self.cur["worlds"][i])
        if mk.get("part") and self.rc.items[i].get("gltf") is not None:
            node = min(self._part_nodes(self.rc.items[i], mk["part"]), key=lambda k: (self._depth(i, k), k))
            rest = P.worlds(self.layer.info[i]).get(node, np.eye(4))
            m = m @ self.layer.node_worlds(i, self.cur).get(node, np.eye(4)) @ np.linalg.inv(rest)
        return {"point": (m @ np.r_[np.asarray(mk["point"], np.float64)[:3], 1.0])[:3],
                "facing": unit(m[:3, :3] @ np.asarray(mk["facing"], np.float64)) if mk.get("facing") else None,
                "up": unit(m[:3, :3] @ np.asarray(mk["up"], np.float64)) if mk.get("up") else None,
                "size": float(mk.get("size") or 0) * float(np.cbrt(abs(np.linalg.det(m[:3, :3])))) or None}

    def view(self, ref: str) -> dict:
        s = self.select(ref)
        m = self.basis()[0]
        fov, near = float(self.cam["fov"]), float(self.cam["near"])
        if not s["at"]:
            if self.cam["circle"] is None:
                q = self._screen(self.verts(s).cpu().double().numpy())
                q = q[q[:, 2] > near]
            else:
                q = self._drawn(s)
            out = {"name": ref, "in_front": bool(len(q)), "box": None}
            if len(q):
                lo, hi = q[:, :2].min(0), q[:, :2].max(0)
                out["box"] = {"x": _r((lo[0] + hi[0]) / 2), "y": _r((lo[1] + hi[1]) / 2), "w": _r(hi[0] - lo[0]),
                              "h": _r(hi[1] - lo[1])}
            p, n = self._sample(self.tris(s), SAMPLES)
            front = self._facing(p, n)
            seen, ok = self._seen(p[front], s)
            out["visible"] = _r(float(seen.sum()) / max(int(ok.sum()), 1), 3) if bool(front.any()) else 0.0
            return out
        mk = self.marker(s)
        P0 = mk["point"]
        q = self._screen(P0[None])[0]
        to = -m[:3, 2] if self.cam["ortho"] is not None else m[:3, 3] - P0
        to = unit(to)
        z = float(q[2])
        front = z > near if self.cam["circle"] is None else bool(self._pictured(q[None])[0])
        out = {"name": ref, "x": _r(q[0]), "y": _r(q[1]), "depth": _r(z), "in_front": front,
               "angle": _r(math.degrees(math.acos(max(-1.0, min(1.0, float(mk["facing"] @ to))))), 2)
               if mk["facing"] is not None else None, "size": None, "roll": None}
        if mk["size"]:
            out["size"] = _r(mk["size"] / (2 * self.cam["ortho"]) if self.cam["ortho"] is not None else
                             mk["size"] / (z * fov) if self.cam["circle"] is not None and z > 0 else
                             mk["size"] / (2 * z * math.tan(fov / 2)) if z > 0 else 0.0)
        if mk["up"] is not None and front:
            top = self._screen((P0 + mk["up"] * (mk["size"] or 0.01) * 0.5)[None])[0]
            dx, dy = (top[0] - q[0]) * self.w, (top[1] - q[1]) * self.h
            out["roll"] = _r(math.degrees(math.atan2(dx, -dy)), 2)
        own = {"masks": {j: None for j in s["masks"]}}
        tri = self.tris(own)
        c = torch.tensor(P0, dtype=torch.float32, device=self.dev)
        near_tri = tri[(tri.mean(1) - c).norm(dim=-1) < (mk["size"] or 0) / 2] if mk["size"] else tri[:0]
        if near_tri.shape[0]:
            p, n = self._sample(near_tri, 256)
            p = p[self._facing(p, n)]
        else:
            p = c[None]
        out["visible"] = _r(float(self._seen(p, None)[0].float().mean()), 3) if p.shape[0] else 0.0
        return out

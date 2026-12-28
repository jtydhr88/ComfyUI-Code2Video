from __future__ import annotations

import math

import numpy as np
import torch
import shapely
from scipy.spatial import ConvexHull, QhullError
from shapely.geometry import MultiPoint, Point, Polygon
from shapely.ops import unary_union

from ..raycast import api
from . import parts as P
from .framing import DIRS, SAMPLES, UNCHECKED, Framing, _r
from .rc_scene import RCScene

AXES = DIRS[np.abs(DIRS).sum(1) == 1]


def euler_xyz(m: np.ndarray) -> list[float]:
    r = m[:3, :3] / np.maximum(np.linalg.norm(m[:3, :3], axis=0), 1e-12)
    y = math.asin(max(-1.0, min(1.0, r[0, 2])))
    if abs(r[0, 2]) < 0.9999999:
        x, z = math.atan2(-r[1, 2], r[2, 2]), math.atan2(-r[0, 1], r[0, 0])
    else:
        x, z = math.atan2(r[2, 1], r[1, 1]), 0.0
    return [math.degrees(x), math.degrees(y), math.degrees(z)]


def hull(p: torch.Tensor):
    if p.shape[0] > 64:
        a = torch.arange(64, device=p.device, dtype=p.dtype) * (2 * math.pi / 64)
        ext = p[(p @ torch.stack([a.cos(), a.sin()])).argmax(0)]
        e = ext.roll(-1, 0) - ext
        keep = []
        for c in p.split(1 << 20):
            w = c[:, None] - ext[None]
            keep.append(~((e[None, :, 0] * w[..., 1] - e[None, :, 1] * w[..., 0]) > 1e-9).all(1))
        p = torch.cat([p[torch.cat(keep)], ext])
    q = p.cpu().double().numpy()
    try:
        return Polygon(q[ConvexHull(q).vertices])
    except QhullError:
        return MultiPoint(np.unique(q, axis=0)).convex_hull


def closest(o: torch.Tensor, d: torch.Tensor, inv: torch.Tensor, tri: torch.Tensor, bvh: dict, tmin: float,
            tmax: float) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
    from ..raycast.mesh import _ray_tri_intersect
    lo, hi, left, right, order, leaf = (bvh[k] for k in ("nmin", "nmax", "left", "right", "order", "LEAF"))
    best = torch.full((o.shape[0],), tmax, device=o.device)
    face = torch.full((o.shape[0],), -1, dtype=torch.long, device=o.device)
    ray = torch.arange(o.shape[0], device=o.device)
    node = torch.zeros_like(ray)
    while ray.numel():
        a, b = (lo[node] - o[ray]) * inv[ray], (hi[node] - o[ray]) * inv[ray]
        near, far = torch.minimum(a, b).amax(-1), torch.maximum(a, b).amin(-1)
        k = (far >= near.clamp_min(tmin)) & (near < best[ray])
        ray, node = ray[k], node[k]
        at = node >= leaf
        r, f = ray[at], order[node[at] - leaf].long()
        hit, t = _ray_tri_intersect(o[r], d[r], tri[f], tmin, tmax)
        r, f, t = r[hit], f[hit], t[hit]
        best.scatter_reduce_(0, r, t, "amin")
        first = t == best[r]
        face[r[first]] = f[first]
        ray, node = ray[~at], node[~at]
        ray, node = torch.cat([ray, ray]), torch.cat([left[node], right[node]])
    return best, face, face >= 0


def outside(a, b) -> float:
    pts = list(a.exterior.coords) if a.geom_type == "Polygon" else list(a.coords)
    return max(b.distance(Point(q)) for q in pts)


SLAB = 0.2


class SceneQuery:
    def __init__(self, layer):
        self.A = api()
        self.layer = layer
        objs = [{**d, "parts": True} if "parts" in d else d for d in layer.desc["objects"]]
        self.rc = RCScene({**layer.desc, "objects": objs}, colours=False)
        layer.loaded = {"durations": self.rc.durations, "durations2": self.rc.durations2}
        self.last = None

    def at(self, t: float, w: int, h: int) -> "Snapshot":
        st = self.layer.state(max(float(t), 0.0), int(w), int(h), upload=False)
        self.last = Snapshot(self, st, self.layer.cur, self.last)
        return self.last


class Snapshot(Framing):
    def __init__(self, q: SceneQuery, st: dict, cur: dict, prev: "Snapshot | None"):
        self.A, self.layer, self.rc = q.A, q.layer, q.rc
        self.dev = self.A.device
        self.unseen = [self.layer.params.get("engine") == "blender" and s is not None and not s["seen"] for s in st["objects"]]
        self.cur, self.cam, self.w, self.h = cur, st["camera"], int(cur["w"]), int(cur["h"])
        self.rc.update(st)
        live = []
        for i, (it, s) in enumerate(zip(self.rc.items, st["objects"])):
            if s is not None and it.get("geo") is not None and s["vis"]:
                live.append((i, np.asarray(s["m"], np.float64).reshape(4, 4) @ it["inner"], it))
        self.okeys = {i: (m.tobytes(), id(it["geo"]["pos"]), tuple(x["opacity"] > 0 for x in it["slots"]))
                      for i, m, it in live}
        self.mats = {i: m for i, m, _ in live}
        self.geo, self._bvh, self._verts, self._hulls, self._probes = {}, {}, {}, {}, {}
        for i, m, it in live:
            if prev is not None and prev.okeys.get(i) == self.okeys[i] and i in prev.geo:
                self.geo[i] = prev.geo[i]
                self._bvh.update({k: v for k, v in prev._bvh.items() if k[0] == i})
                self._verts.update({k: v for k, v in prev._verts.items() if k == i})
                self._hulls.update({k: v for k, v in prev._hulls.items() if k == i})
                self._probes.update({k: v for k, v in prev._probes.items() if k == i})
            elif (g := self._geo(m, it)) is not None:
                self.geo[i] = g
        self.turned: frozenset[int] = frozenset()
        box = np.array([g["box"] for g in self.geo.values()]).reshape(-1, 2, 3)
        rooms = {j: faces for j in self.geo if (faces := self._room(j, live, box))}
        self.rooms, self.turned = frozenset(rooms), frozenset(j for j, faces in rooms.items() if faces == "out")
        self.key = tuple((i, self.okeys[i], i in self.rooms) for i in self.geo if self.kind(i) not in UNCHECKED)
        self._known = prev._known if prev is not None else {}

    def _room(self, j: int, live: list, box: np.ndarray) -> str | None:
        eye = np.asarray(self.cam["matrix"], np.float32).reshape(4, 4)[:3, 3]
        lo, hi = self.geo[j]["box"]
        slack = 1e-4 * (hi - lo)
        if not ((eye > lo) & (eye < hi)).all() or ((box[:, 0] >= lo - slack) & (box[:, 1] <= hi + slack)).all(1).sum() < 2:
            return None
        d = torch.tensor(DIRS, dtype=torch.float32, device=self.dev)
        _, hit, back = self.cast(self.basis()[1].expand_as(d), d, [self._piece(j, None, None)])
        if not bool((hit >= 0).all()):
            return None
        if not bool(back.any()):
            return "in"
        return "out" if bool(back.all()) and all(s["double"] for i, _, it in live if i == j for s in it["slots"]) else None

    def holds_room(self, i: int) -> bool:
        return any(j == i or self._under(j, i) for j in self.rooms)

    def once(self, what: str, who: list[int], make):
        key = (what, *who)
        now = tuple((self.okeys[j], j in self.rooms) for j in who)
        if key not in self._known or self._known[key][0] != now:
            self._known[key] = now, make()
        return self._known[key][1]

    def _geo(self, m: np.ndarray, it: dict) -> dict | None:
        g = it["geo"]
        M = torch.as_tensor(m, dtype=torch.float32, device=self.dev)
        pos = g["pos"] @ M[:3, :3].T + M[:3, 3]
        faces = g["faces"] if np.linalg.det(m[:3, :3]) >= 0 else g["faces"][:, [2, 1, 0]]
        keep = torch.tensor([s["opacity"] > 0 for s in it["slots"]], device=self.dev)[g["mat"]]
        if not bool(keep.any()):
            return None
        faces = faces[keep]
        tri = pos[faces]
        return {"pos": pos, "faces": faces, "slot": g["mat"][keep], "tri": tri,
                "box": torch.stack([tri.amin((0, 1)), tri.amax((0, 1))]).cpu().numpy()}

    def footprint(self, j: int):
        if j not in self._hulls:
            self._hulls[j] = hull(self.verts({"masks": {j: None}})[:, [0, 2]])
        return self._hulls[j]

    def name(self, j: int) -> str:
        p = self.cur["params"][j] or {}
        return p.get("name") or self.layer.flat[j]["path"]

    def kind(self, j: int) -> str:
        return "unseen" if self.unseen[j] else self.layer.objects[j].get("kind")

    def _root(self, j: int) -> int:
        while self.layer.parent[j] >= 0:
            j = self.layer.parent[j]
        return j

    def index(self, name: str) -> int:
        return next(j for j in range(len(self.layer.flat)) if self.name(j) == name)

    def joined(self, a: int, b: int) -> bool:
        a, b = self._root(a), self._root(b)
        if a == b:
            return True
        box = [(v.amin(0), v.amax(0)) for v in (self.verts({"masks": {j: None for j in self.geo if j == i or self._under(j, i)}})
                                                for i in (a, b))]
        sizes = [hi - lo for lo, hi in box]
        if any(float(s[1]) <= SLAB * float(torch.minimum(s[0], s[2])) for s in sizes):
            return False
        return any(bool((((lo2 + hi2 - lo - hi) / 2).abs() < 0.48 * s).all())
                   for (lo, hi), (lo2, hi2), s in zip(box, box[::-1], sizes))

    def above(self, j: int) -> list[int]:
        out = []
        while (j := self.layer.parent[j]) >= 0:
            out.append(j)
        return out

    def _under(self, j: int, i: int) -> bool:
        return i in self.above(j)

    def select(self, ref: str) -> dict:
        base, _, at = ref.partition("@")
        obj, _, part = base.partition("/")
        params = self.cur["params"]
        i = next((k for k, p in enumerate(params) if p and p.get("name") == obj), None)
        if i is None:
            have = sorted({p["name"] for p in params if p and p.get("name")})
            raise ValueError(f"no 3D object named {obj!r}; the scene has {', '.join(have) or 'no named objects'}")
        masks = {j: None for j in self.geo if j == i or self._under(j, i)}
        if part:
            it = self.rc.items[i]
            if i not in self.geo or it.get("gltf") is None:
                raise ValueError(f"{obj!r} has no parts: parts are the nodes of a glTF model")
            masks = {i: torch.isin(self.geo[i]["slot"], torch.tensor(self._part_slots(it, part), dtype=torch.long,
                                                                       device=self.dev))}
            if not bool(masks[i].any()):
                shown = ", ".join(n for n in self.parts(i) if self._part_slots(it, n)) or "none with a name"
                raise ValueError(f"{part!r} of the 3D model {obj!r} has no surface to measure: it is a bone or an empty node that moves "
                                 f"others. Ask about {obj!r}, about a point as {obj}@x,y,z, or about a marker whose part is {part!r}; parts "
                                 f"with a surface: {shown}" if self._part_nodes(it, part) else
                                 f"the 3D model {obj!r} has no part {part!r}; parts with a surface: {shown}")
        if not masks:
            raise ValueError(f"{obj!r} has no visible geometry at this time")
        return {"ref": ref, "index": i, "masks": masks, "at": at, "part": part}

    def parts(self, j: int) -> list[str] | None:
        it = self.rc.items[j].get("gltf")
        if it is None:
            return None
        nodes, meshes = it.gltf.get("nodes", []), it.gltf.get("meshes", [])
        names = [n.get("name") or ("mesh" in n and meshes[n["mesh"]].get("name")) for n in nodes]
        return list(dict.fromkeys(n for n in names if n))

    def _part_nodes(self, it: dict, pat: str) -> set:
        g = it["gltf"].gltf
        nodes, meshes = g.get("nodes", []), g.get("meshes", [])
        out, stack = set(), [k for k, n in enumerate(nodes) if P.matches(pat, n.get("name"), (
            meshes[n["mesh"]].get("name") if "mesh" in n else None))]
        while stack:
            k = stack.pop()
            if k not in out:
                out.add(k)
                stack.extend(nodes[k].get("children", []))
        return out

    def _part_slots(self, it: dict, pat: str) -> list[int]:
        nodes = self._part_nodes(it, pat)
        return [k for k, p in enumerate(it["gltf"].prims) if p["node"] in nodes]

    def tris(self, s: dict) -> torch.Tensor:
        return torch.cat([self.geo[j]["tri"] if m is None else self.geo[j]["tri"][m] for j, m in s["masks"].items()])

    def verts(self, s: dict) -> torch.Tensor:
        out = []
        for j, m in s["masks"].items():
            g = self.geo[j]
            if m is None:
                if j not in self._verts:
                    self._verts[j] = g["pos"][torch.unique(g["faces"])]
                out.append(self._verts[j])
            else:
                out.append(g["pos"][torch.unique(g["faces"][m])])
        return torch.cat(out)

    def pieces(self, s: dict | None = None, keep: bool = False, skip=()) -> list[dict]:
        masks = s["masks"] if s else {}
        out = []
        for j in self.geo:
            if self.kind(j) in skip:
                continue
            m = masks.get(j, False)
            if keep:
                if m is not False:
                    out.append(self._piece(j, s["ref"] if m is not None else None, m))
            elif m is not False and m is not None:
                out.append(self._piece(j, "!" + s["ref"], ~m))
            elif m is False:
                out.append(self._piece(j, None, None))
        return [p for p in out if p is not None]

    def _piece(self, j: int, key, m) -> dict | None:
        k = (j, key)
        if k not in self._bvh:
            tri = self.geo[j]["tri"] if m is None else self.geo[j]["tri"][m]
            if not tri.shape[0]:
                self._bvh[k] = None
            else:
                v = tri.reshape(-1, 3)
                lo, hi = v.amin(0), v.amax(0)
                self._bvh[k] = {"j": j, "tri": tri, "bvh": self.A.build_bvh(tri), "lo": lo, "hi": hi,
                                "box": np.stack([lo.cpu().numpy(), hi.cpu().numpy()])}
        return self._bvh[k]

    def cast(self, o: torch.Tensor, d: torch.Tensor, pieces: list[dict], tmin: float = 0.0, tmax: float = 1e30):
        n = o.shape[0]
        t = torch.full((n,), math.inf, device=self.dev)
        obj = torch.full((n,), -1, dtype=torch.long, device=self.dev)
        nrm = torch.zeros((n, 3), device=self.dev)
        inv = 1.0 / torch.where(d.abs() < 1e-20, torch.full_like(d, 1e-20), d)
        if n and bool((d == d[:1]).all()):
            box, ax = torch.stack([o.amin(0), o.amax(0)]).cpu().numpy(), d[0].cpu().numpy()
            lo, hi = np.where(ax < 0, -np.inf, box[0]), np.where(ax > 0, np.inf, box[1])
            pieces = [pc for pc in pieces if (pc["box"][1] >= lo).all() and (pc["box"][0] <= hi).all()]
        for pc in pieces:
            t1, t2 = (pc["lo"] - o) * inv, (pc["hi"] - o) * inv
            tn, tf = torch.minimum(t1, t2).amax(-1), torch.maximum(t1, t2).amin(-1)
            idx = torch.nonzero((tf >= tn.clamp_min(tmin)) & (tn < torch.clamp(t, max=tmax))).reshape(-1)
            if not idx.numel():
                continue
            if "ck" in pc["bvh"]:
                tt, f, hit = self.A.closest_hit(o[idx].contiguous(), d[idx].contiguous(), pc["tri"], pc["bvh"], tmin,
                                                float(tmax), cull_backface=False)
            else:
                tt, f, hit = closest(o[idx], d[idx], inv[idx], pc["tri"], pc["bvh"], tmin, float(tmax))
            better = hit & (tt < t[idx])
            k = idx[better]
            if not k.numel():
                continue
            c = pc["tri"][f[better]]
            t[k], obj[k] = tt[better], pc["j"]
            nrm[k] = torch.cross(c[:, 1] - c[:, 0], c[:, 2] - c[:, 0], dim=-1) * (-1 if pc["j"] in self.turned else 1)
        return t, obj, (nrm * d).sum(-1) > 0

    def names(self, idx: torch.Tensor) -> list[str]:
        return sorted({self.name(int(j)) for j in torch.unique(idx).tolist() if j >= 0})

    def matrix(self, s: dict) -> np.ndarray:
        i = s["index"]
        m = self.mats.get(i, self.cur["worlds"][i])
        if s["part"]:
            nodes = self._part_nodes(self.rc.items[i], s["part"])
            top = min(nodes, key=lambda k: (self._depth(i, k), k))
            m = m @ self.layer.node_worlds(i, self.cur).get(top, np.eye(4))
        return m

    def _depth(self, i: int, k: int) -> int:
        par = {c: n for n, nd in enumerate(self.rc.items[i]["gltf"].gltf.get("nodes", [])) for c in nd.get("children", [])}
        d = 0
        while k in par:
            k, d = par[k], d + 1
        return d

    def centre(self, tri: torch.Tensor) -> np.ndarray:
        a = torch.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0], dim=-1).norm(dim=-1)
        return ((tri.mean(1) * a[:, None]).sum(0) / a.sum().clamp_min(1e-20)).cpu().double().numpy()

    def facts(self, ref: str) -> dict:
        s = self.select(ref)
        V, tri = self.verts(s), self.tris(s)
        lo, hi = V.amin(0).cpu().double().numpy(), V.amax(0).cpu().double().numpy()
        m = self.matrix(s)
        fp = hull(V[:, [0, 2]])
        low = V[V[:, 1].argmin()]
        eps = 1e-5 * max(float(np.linalg.norm(hi - lo)), 1e-3)
        down = torch.tensor([[0.0, -1.0, 0.0]], device=self.dev)
        t, o, _ = self.cast(low[None] + eps * -down, down, self.pieces(s, skip=UNCHECKED))
        under = None
        if int(o[0]) >= 0:
            under = {"y": _r(float(low[1]) - (float(t[0]) - eps)), "on": self.name(int(o[0])),
                     "gap": _r(float(t[0]) - eps)}
        i = s["index"]
        return {"name": ref, "kind": self.kind(i), "path": self.layer.flat[i]["path"], "triangles": int(tri.shape[0]),
                "matrix": _r(m.reshape(-1)), "position": _r(m[:3, 3]), "rotation": _r(euler_xyz(m), 3),
                "scale": _r(np.linalg.norm(m[:3, :3], axis=0)), "bounds": {"min": _r(lo), "max": _r(hi),
                                                                         "size": _r(hi - lo)},
                "footprint": {"points": _r(list(fp.exterior.coords)[:-1] if fp.geom_type == "Polygon" else
                                           list(fp.coords)), "area": _r(fp.area)},
                "lowest": _r(low.cpu().double().numpy()), "under_lowest": under, "centre": _r(self.centre(tri))}

    def _points(self, s: dict) -> tuple[torch.Tensor, torch.Tensor]:
        P, N = [], []
        for j, m in s["masks"].items():
            g = self.geo[j]
            f = g["faces"] if m is None else g["faces"][m]
            c = g["pos"][f]
            fn = torch.cross(c[:, 1] - c[:, 0], c[:, 2] - c[:, 0], dim=-1)
            vn = torch.zeros_like(g["pos"]).index_add_(0, f.reshape(-1), fn.repeat_interleave(3, 0))
            idx = torch.unique(f)
            P.append(g["pos"][idx])
            N.append(vn[idx])
        sp, sn = self._sample(self.tris(s), SAMPLES * 8)
        return torch.cat(P + [sp]), torch.nn.functional.normalize(torch.cat(N + [sn]), dim=-1, eps=1e-20)

    def _vertical(self, V: torch.Tensor, N: torch.Tensor, pieces: list[dict], eps: float):
        y = torch.tensor([0.0, 1.0, 0.0], device=self.dev)
        tu, ou, bu = self.cast(V - eps * y, y.expand_as(V), pieces)
        td, od, bd = self.cast(V + eps * y, (-y).expand_as(V), pieces)
        below = (od >= 0) & ~bd
        g = torch.where(below, td - eps, torch.full_like(td, math.inf))
        on = torch.where(below, od, torch.full_like(od, -1))
        k = torch.nonzero((ou >= 0) & bu & (N[:, 1] < -0.3)).reshape(-1)
        g[k], on[k] = -(self._axis_depth(V[k] - eps * y, pieces) - eps).clamp_min(0), ou[k]
        return g, on

    def _axis_dist(self, V: torch.Tensor, pieces: list[dict]) -> torch.Tensor:
        return torch.stack([self.cast(V, torch.tensor(ax, dtype=torch.float32, device=self.dev).expand_as(V), pieces)[0]
                            for ax in AXES], 1)

    def _axis_depth(self, V: torch.Tensor, pieces: list[dict]) -> torch.Tensor:
        dist = self._axis_dist(V, pieces).amin(1)
        return torch.where(torch.isfinite(dist), dist, torch.zeros_like(dist))

    def support(self, ref: str, tol: float | None = None) -> dict:
        s = self.select(ref)
        V, tri = self.verts(s), self.tris(s)
        size = float((V.amax(0) - V.amin(0)).norm())
        tol = 0.01 * size if tol is None else float(tol)
        pts, nrm = self._points(s)
        g, on = self._vertical(pts, nrm, self.pieces(s, skip=UNCHECKED), 1e-5 * max(size, 1e-3))
        low = int(V[:, 1].argmin())
        out = {"name": ref, "tolerance": _r(tol), "size": _r(size), "height": _r(float(V[:, 1].max() - V[:, 1].min())),
               "lowest": _r(V[low].cpu().double().numpy()), "gap": None, "under_lowest": None}
        if math.isfinite(float(g[low])):
            out["under_lowest"] = {"y": _r(float(V[low, 1]) - float(g[low])), "on": self.name(int(on[low]))}
        if not bool(torch.isfinite(g).any()):
            return out
        k = int(g.argmin())
        touch = g.abs() <= tol
        stands = bool(touch.any()) and float(pts[touch][:, 1].min() - V[low, 1]) <= tol
        if not stands:
            for j in torch.unique(on[touch]).tolist():
                if self._stood_on(self._root(j), s, float(V[low, 1]), tol):
                    touch &= on != j
        out.update(gap=_r(float(g[k])), at=_r(pts[k].cpu().double().numpy()), on=self.name(int(on[k])),
                   contact=int(touch.sum()), resting_on=self.names(on[touch]), centre_outside=None, overhang=None,
                   stands=stands)
        if bool(touch.any()):
            c = self.centre(tri)
            base = hull(pts[touch][:, [0, 2]])
            out["centre_outside"] = _r(base.distance(Point(c[0], c[2])))
            under = torch.unique(on[touch]).tolist()
            sup = unary_union([self.footprint(j) for j in under])
            q = pts[g > tol][:, [0, 2]]
            far = 0.0
            if q.shape[0] and not self.rooms & {*under}:
                pick = torch.randperm(q.shape[0], generator=torch.Generator(device=self.dev).manual_seed(0),
                                      device=self.dev)[:SAMPLES * 16]
                h = hull(q)
                q = np.concatenate([q[pick].cpu().double().numpy(), np.asarray(
                    h.exterior.coords if h.geom_type == "Polygon" else h.coords)])
                far = float(shapely.distance(sup, shapely.points(q)).max())
            out["overhang"] = _r(far)
        return out

    def _stood_on(self, other: int, s: dict, foot: float, tol: float) -> bool:
        if other == self._root(s["index"]):
            return False
        V, N = self._points({"masks": {j: None for j in self.geo if j == other or self._under(j, other)}})
        size, low = float((V.amax(0) - V.amin(0)).norm()), float(V[:, 1].min())
        feet = V[:, 1] <= low + 0.01 * size
        g, _ = self._vertical(V[feet], N[feet], self.pieces(s, keep=True), 1e-5 * max(size, 1e-3))
        return abs(low - foot) <= tol or bool((g <= 0.01 * size).any())

    def touching(self, ref: str, tol: float) -> list[str]:
        s = self.select(ref)
        pts = torch.cat([self.verts(s), self._sample(self.tris(s), SAMPLES * 8)[0]])
        lo, hi = pts.amin(0) - tol, pts.amax(0) + tol
        eps = 1e-5 * max(float((hi - lo).norm()), 1e-3)
        mine, hit = self.pieces(s, keep=True), []

        def near(q, pcs):
            for ax in AXES:
                d = torch.tensor(ax, dtype=torch.float32, device=self.dev).expand_as(q)
                yield self.cast(q - eps * d, d, pcs, tmax=float(tol) + eps)[1]
        for pc in self.pieces(s):
            if bool((pc["lo"] > hi).any() or (pc["hi"] < lo).any()):
                continue
            q = self.verts({"masks": {pc["j"]: None}})
            q = q[((q >= lo) & (q <= hi)).all(1)]
            if q.shape[0] and any(bool((o >= 0).any()) for o in near(q, mine)):
                hit.append(torch.tensor([pc["j"]], device=self.dev))
        hit += [o[o >= 0] for o in near(pts, self.pieces(s))]
        return self.names(torch.cat(hit))

    def gap(self, a: str, b: str) -> dict:
        sa, sb = self.select(a), self.select(b)
        (Va, Na), (Vb, Nb) = self._points(sa), self._points(sb)
        eps = 1e-5 * max(float((torch.cat([Va, Vb]).amax(0) - torch.cat([Va, Vb]).amin(0)).norm()), 1e-3)
        ga, _ = self._vertical(Va, Na, self.pieces(sb, keep=True), eps)
        gb, _ = self._vertical(Vb, Nb, self.pieces(sa, keep=True), eps)
        out = {"a": a, "b": b, "gap": None}
        best = [(float(g.min()), x, V, g) for x, V, g in (("a over b", Va, ga), ("b over a", Vb, gb)) if g.numel()]
        best = [x for x in best if math.isfinite(x[0])]
        if best:
            v, side, V, g = min(best, key=lambda x: x[0])
            out.update(gap=_r(v), depth=_r(max(0.0, -v)), side=side, at=_r(V[int(g.argmin())].cpu().double().numpy()))
        return out

    def inside(self, a: str, b: str) -> dict:
        ha, hb = hull(self.verts(self.select(a))[:, [0, 2]]), hull(self.verts(self.select(b))[:, [0, 2]])
        over = outside(ha, hb)
        return {"a": a, "b": b, "inside": over <= 0, "overhang": _r(over),
                "outside_area": _r(ha.difference(hb).area if ha.area else 0.0), "area": _r(ha.area)}

    def _depth_in(self, a: int, b: int, pb: dict) -> tuple[float, int, np.ndarray | None]:
        if a not in self._probes:
            self._probes[a] = torch.cat([self.verts({"masks": {a: None}}), self._sample(self.geo[a]["tri"], SAMPLES * 8)[0]])
        V = self._probes[a]
        lo, hi = pb["lo"], pb["hi"]
        V = V[((V >= lo) & (V <= hi)).all(1)]
        if not V.shape[0]:
            return 0.0, 0, None
        eps = 1e-5 * max(float((hi - lo).norm()), 1e-3)
        y = torch.tensor([0.0, 1.0, 0.0], device=self.dev)
        for way in (y, -y):
            _, on, back = self.cast(V - eps * way, way.expand_as(V), [pb])
            V = V[(on >= 0) & back]
        if not V.shape[0]:
            return 0.0, 0, None
        dist = self._axis_depth(V, [pb])
        k = int(dist.argmax())
        return float(dist[k]), int(V.shape[0]), V[k].cpu().double().numpy()

    def intersections(self, tol: float | None = None) -> list[dict]:
        leaves = [j for j in self.geo if self.kind(j) not in UNCHECKED and self.kind(j) != "group"]
        par = self.layer.parent
        box = np.array([self.geo[j]["box"] for j in leaves]).reshape(-1, 2, 3)
        out = []
        for x, a in enumerate(leaves):
            meets = ((box[x, 0] <= box[x + 1:, 1]) & (box[x + 1:, 0] <= box[x, 1])).all(1)
            for b in (leaves[x + 1 + k] for k in np.flatnonzero(meets)):
                if par[a] >= 0 and par[a] == par[b]:
                    continue
                pa, pb = self._piece(a, None, None), self._piece(b, None, None)
                (d1, n1, p1), (d2, n2, p2) = self.once("depth", [a, b], lambda: (self._depth_in(a, b, pb), self._depth_in(b, a, pa)))
                lim = 0.01 * min(float((pa["hi"] - pa["lo"]).norm()), float((pb["hi"] - pb["lo"]).norm())) \
                    if tol is None else float(tol)
                d, p = (d1, p1) if d1 >= d2 else (d2, p2)
                if d > lim:
                    out.append({"a": self.name(a), "b": self.name(b), "depth": _r(d), "points_inside": n1 + n2,
                                "at": _r(p), "tolerance": _r(lim), "joined": self.joined(a, b)})
        return out

    def _sample(self, tri: torch.Tensor, n: int) -> tuple[torch.Tensor, torch.Tensor]:
        nrm = torch.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0], dim=-1)
        real = torch.float64 if self.dev.type in ("cpu", "cuda") else torch.float32
        cdf = nrm.norm(dim=-1).to(real).cumsum(0)
        g = torch.Generator(device=self.dev).manual_seed(0)
        k = torch.searchsorted(cdf, torch.rand(n, generator=g, device=self.dev, dtype=real) * cdf[-1])
        k = k.clamp(max=tri.shape[0] - 1)
        uv = torch.rand((n, 2), generator=g, device=self.dev)
        flip = uv.sum(1) > 1
        uv[flip] = 1 - uv[flip]
        c = tri[k]
        return c[:, 0] + uv[:, :1] * (c[:, 1] - c[:, 0]) + uv[:, 1:] * (c[:, 2] - c[:, 0]), nrm[k]

    def objects(self) -> list[dict]:
        out = []
        for j, f in enumerate(self.layer.flat):
            p = self.cur["params"][j] or {}
            k = self.kind(j)
            if k in ("camera", "lights"):
                continue
            n = sum(int(self.geo[x]["tri"].shape[0]) for x in self.geo if x == j or self._under(x, j))
            out.append({"name": p.get("name") or None, "kind": k, "path": f["path"], "triangles": n,
                        "parent": self.name(self.layer.parent[j]) if self.layer.parent[j] >= 0 else None,
                        "markers": sorted((p.get("markers") or {})) if k == "model" else None,
                        **({"parts": parts} if (parts := self.parts(j)) is not None else {})})
        return out

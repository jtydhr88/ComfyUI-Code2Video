"""three.js geometry generators for the 3D primitives (kinds/scene3d.js `geometry`): BoxGeometry, PlaneGeometry,
SphereGeometry, CylinderGeometry / ConeGeometry, TorusGeometry, TextGeometry from the pack's typeface JSON and
ExtrudeGeometry of an SVG path, with ExtrudeGeometry's bevel. Arrays: pos / nrm float32 [N, 3], uv float32 [N, 2]
(v down, as pygfx samples image rows), idx int32 [F, 3], triangles counter-clockwise seen from outside. Pure numpy
and shapely, so it runs in any process."""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np

from .outlines import shapes_of, svg_rings, typeface_data, typeface_rings

BEVEL_SEGMENTS = 3
MITER = 4.0


def _mesh(pos, nrm, uv, idx) -> dict:
    uv = np.asarray(uv, np.float32).reshape(-1, 2).copy()
    uv[:, 1] = 1.0 - uv[:, 1]
    return {"pos": np.asarray(pos, np.float32).reshape(-1, 3), "nrm": np.asarray(nrm, np.float32).reshape(-1, 3),
            "uv": uv, "idx": np.asarray(idx, np.int32).reshape(-1, 3)}


def solid_faces(pos: np.ndarray, idx: np.ndarray) -> np.ndarray:
    e = np.roll(pos[idx], -1, 1) - pos[idx]
    keep = np.linalg.norm(np.cross(e[:, 0], e[:, 1]), axis=1) > 1e-4 * (e * e).sum(-1).max(1)
    return idx[keep] if keep.any() else idx


def hull_normals(pos: np.ndarray, nrm: np.ndarray, idx: np.ndarray, part: np.ndarray) -> np.ndarray:
    nrm = nrm / np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-12)
    lo = pos.min(0)
    k = np.rint((pos - lo) * (1e6 / max(float((pos.max(0) - lo).max()), 1e-12))).astype(np.int64)
    k = np.unique((k[:, 0] << 40) + (k[:, 1] << 20) + k[:, 2], return_inverse=True)[1].reshape(-1)

    def weld(p):
        return np.unique(k * (int(part.max()) + 2) + p, return_inverse=True)[1].reshape(-1)
    at = weld(part + 1)
    edge = np.sort(np.stack([at[idx], at[np.roll(idx, -1, 1)]], -1).reshape(-1, 2), 1)
    edge, uses = np.unique(edge[:, 0] * len(at) + edge[:, 1], return_counts=True)
    rim = np.concatenate([edge[uses == 1] // len(at), edge[uses == 1] % len(at)])
    at = weld(np.where(np.isin(at, rim), 0, part + 1))
    e = np.roll(pos[idx], -1, 1) - pos[idx]
    e /= np.maximum(np.linalg.norm(e, axis=-1, keepdims=True), 1e-12)
    angle = np.arccos(np.clip(-(e * np.roll(e, 1, 1)).sum(-1), -1, 1)).reshape(-1)
    v, n = idx.reshape(-1), int(at.max()) + 1
    total = np.bincount(at[v], angle, n)
    acc = np.stack([np.bincount(at[v], angle * nrm[v, a], n) for a in range(3)], -1)
    size = np.linalg.norm(acc, axis=1)
    out = acc * (np.minimum(total / np.maximum(size, 1e-12), MITER) / np.maximum(size, 1e-12))[:, None]
    return np.where((size > 1e-3 * total)[at, None], out[at], nrm)


def scaled(m: dict, s) -> dict:
    s = np.asarray(s, np.float32)
    m["pos"] = m["pos"] * s
    n = m["nrm"] / s
    m["nrm"] = (n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)).astype(np.float32)
    return m


def box_geo(w: float, h: float, d: float) -> dict:
    pos, nrm, uv, idx = [], [], [], []
    ax = {"x": 0, "y": 1, "z": 2}

    def plane(u, v, wa, udir, vdir, width, height, depth):
        base = len(pos)
        for iy in range(2):
            y = iy * height - height / 2
            for ix in range(2):
                x = ix * width - width / 2
                p, n = [0.0] * 3, [0.0] * 3
                p[ax[u]], p[ax[v]], p[ax[wa]] = x * udir, y * vdir, depth / 2
                n[ax[wa]] = 1 if depth > 0 else -1
                pos.append(p)
                nrm.append(n)
                uv.append([ix, 1 - iy])
        a, b, c, dd = base, base + 2, base + 3, base + 1
        idx.extend([[a, b, dd], [b, c, dd]])
    plane("z", "y", "x", -1, -1, d, h, w)
    plane("z", "y", "x", 1, -1, d, h, -w)
    plane("x", "z", "y", 1, 1, w, d, h)
    plane("x", "z", "y", 1, -1, w, d, -h)
    plane("x", "y", "z", 1, -1, w, h, d)
    plane("x", "y", "z", -1, -1, w, h, -d)
    return _mesh(pos, nrm, uv, idx)


def plane_geo(w: float, h: float) -> dict:
    pos = [[-w / 2, h / 2, 0], [w / 2, h / 2, 0], [-w / 2, -h / 2, 0], [w / 2, -h / 2, 0]]
    return _mesh(pos, [[0, 0, 1]] * 4, [[0, 1], [1, 1], [0, 0], [1, 0]], [[0, 2, 1], [2, 3, 1]])


def rounded_outline(w: float, h: float, r: float, n: int) -> tuple[np.ndarray, np.ndarray]:
    pts, nrm = [], []
    for cx, cy, a0 in ((w / 2 - r, h / 2 - r, 0.0), (-w / 2 + r, h / 2 - r, 90.0), (-w / 2 + r, -h / 2 + r, 180.0),
                       (w / 2 - r, -h / 2 + r, 270.0)):
        for k in range(n + 1):
            a = math.radians(a0 + 90.0 * k / n)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
            nrm.append((math.cos(a), math.sin(a)))
    return np.asarray(pts, np.float64), np.asarray(nrm, np.float64)


def rounded_plane_geo(w: float, h: float, r: float, n: int, z: float = 0.0, back: bool = False) -> dict:
    pts, _ = rounded_outline(w, h, r, n)
    m = len(pts)
    pos = np.concatenate([[[0.0, 0.0]], pts])
    uv = np.column_stack([pos[:, 0] / w + 0.5, pos[:, 1] / h + 0.5])
    if back:
        uv[:, 0] = 1 - uv[:, 0]
    idx = [[0, 1 + k, 1 + (k + 1) % m] for k in range(m)]
    if back:
        idx = [[a, c, b] for a, b, c in idx]
    nz = -1.0 if back else 1.0
    return _mesh(np.column_stack([pos, np.full(len(pos), z)]), [[0, 0, nz]] * len(pos), uv, idx)


def rounded_box_geo(w: float, h: float, d: float, r: float, n: int) -> dict:
    front = rounded_plane_geo(w, h, r, n, d / 2)
    back = rounded_plane_geo(w, h, r, n, -d / 2, back=True)
    pts, nr = rounded_outline(w, h, r, n)
    m = len(pts)
    seg = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(np.vstack([pts, pts[:1]]), axis=0), axis=1))]
    u = seg / seg[-1]
    ring = np.vstack([pts, pts[:1]])
    rn = np.vstack([nr, nr[:1]])
    pos = np.concatenate([np.column_stack([ring, np.full(m + 1, d / 2)]), np.column_stack([ring, np.full(m + 1, -d / 2)])])
    nrm = np.concatenate([np.column_stack([rn, np.zeros(m + 1)])] * 2)
    uv = np.concatenate([np.column_stack([u, np.ones(m + 1)]), np.column_stack([u, np.zeros(m + 1)])])
    idx = []
    for k in range(m):
        a, b, c, e = k, k + 1, m + 1 + k + 1, m + 1 + k
        idx += [[a, e, c], [a, c, b]]
    side = _mesh(pos, nrm, uv, idx)
    parts = [front, back, side]
    out, off = {"pos": [], "nrm": [], "uv": [], "idx": []}, 0
    for g in parts:
        for k in ("pos", "nrm", "uv"):
            out[k].append(g[k])
        out["idx"].append(g["idx"] + off)
        off += len(g["pos"])
    return {k: np.concatenate(v).astype(np.int32 if k == "idx" else np.float32) for k, v in out.items()}


def sphere_geo(ws: int, hs: int, scale) -> dict:
    pos, nrm, uv, grid = [], [], [], []
    for iy in range(hs + 1):
        v = iy / hs
        off = 0.5 / ws if iy == 0 else (-0.5 / ws if iy == hs else 0)
        row = []
        for ix in range(ws + 1):
            u = ix / ws
            p = [-0.5 * math.cos(u * 2 * math.pi) * math.sin(v * math.pi), 0.5 * math.cos(v * math.pi),
                 0.5 * math.sin(u * 2 * math.pi) * math.sin(v * math.pi)]
            row.append(len(pos))
            pos.append(p)
            nrm.append(np.array(p) / max(np.linalg.norm(p), 1e-12))
            uv.append([u + off, 1 - v])
        grid.append(row)
    idx = []
    for iy in range(hs):
        for ix in range(ws):
            a, b, c, d = grid[iy][ix + 1], grid[iy][ix], grid[iy + 1][ix], grid[iy + 1][ix + 1]
            if iy != 0:
                idx.append([a, b, d])
            if iy != hs - 1:
                idx.append([b, c, d])
    return scaled(_mesh(pos, nrm, uv, idx), scale)


def cylinder_geo(rt: float, rb: float, seg: int, scale) -> dict:
    pos, nrm, uv, idx = [], [], [], []
    slope = rb - rt
    grid = []
    for y in range(2):
        rad = y * (rb - rt) + rt
        row = []
        for x in range(seg + 1):
            th = x / seg * 2 * math.pi
            row.append(len(pos))
            pos.append([rad * math.sin(th), -y + 0.5, rad * math.cos(th)])
            n = np.array([math.sin(th), slope, math.cos(th)])
            nrm.append(n / np.linalg.norm(n))
            uv.append([x / seg, 1 - y])
        grid.append(row)
    for x in range(seg):
        a, b, c, d = grid[0][x], grid[1][x], grid[1][x + 1], grid[0][x + 1]
        if rt > 0:
            idx.append([a, b, d])
        if rb > 0:
            idx.append([b, c, d])
    for top, rad in ((True, rt), (False, rb)):
        if rad <= 0:
            continue
        sign = 1 if top else -1
        cs = len(pos)
        for x in range(seg):
            pos.append([0, 0.5 * sign, 0])
            nrm.append([0, sign, 0])
            uv.append([0.5, 0.5])
        ce = len(pos)
        for x in range(seg + 1):
            th = x / seg * 2 * math.pi
            pos.append([rad * math.sin(th), 0.5 * sign, rad * math.cos(th)])
            nrm.append([0, sign, 0])
            uv.append([math.cos(th) * 0.5 + 0.5, math.sin(th) * 0.5 * sign + 0.5])
        for x in range(seg):
            c, i = cs + x, ce + x
            idx.append([i, i + 1, c] if top else [i + 1, i, c])
    return scaled(_mesh(pos, nrm, uv, idx), scale)


def torus_geo(radius: float, tube: float, radial: int, tubular: int) -> dict:
    j, i = np.meshgrid(np.arange(radial + 1), np.arange(tubular + 1), indexing="ij")
    u, v = i / tubular * 2 * np.pi, j / radial * 2 * np.pi
    p = np.stack([(radius + tube * np.cos(v)) * np.cos(u), (radius + tube * np.cos(v)) * np.sin(u),
                  tube * np.sin(v)], -1).reshape(-1, 3)
    c = np.stack([radius * np.cos(u), radius * np.sin(u), np.zeros_like(u)], -1).reshape(-1, 3)
    n = p - c
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    uv = np.stack([i / tubular, j / radial], -1).reshape(-1, 2)
    idx = []
    for jj in range(1, radial + 1):
        for ii in range(1, tubular + 1):
            a, b = (tubular + 1) * jj + ii - 1, (tubular + 1) * (jj - 1) + ii - 1
            cc, d = (tubular + 1) * (jj - 1) + ii, (tubular + 1) * jj + ii
            idx.extend([[a, b, d], [b, cc, d]])
    return _mesh(p, n, uv, idx)


def _offset(ring: np.ndarray, d: float) -> np.ndarray:
    if d == 0:
        return ring
    e_prev = ring - np.roll(ring, 1, 0)
    e_next = np.roll(ring, -1, 0) - ring
    n1 = np.stack([e_prev[:, 1], -e_prev[:, 0]], 1)
    n2 = np.stack([e_next[:, 1], -e_next[:, 0]], 1)
    n1 /= np.maximum(np.linalg.norm(n1, axis=1, keepdims=True), 1e-12)
    n2 /= np.maximum(np.linalg.norm(n2, axis=1, keepdims=True), 1e-12)
    m = n1 + n2
    k = 1 + (n1 * n2).sum(1, keepdims=True)
    m = np.where(k > 0.25, m / np.maximum(k, 1e-6), n2 * math.sqrt(2))
    return ring + m * d


def extrude(shapes: list, depth: float, bevel_thickness: float = 0.0, bevel_size: float = 0.0,
            bevel_segments: int = BEVEL_SEGMENTS) -> dict:
    import shapely
    bevel = bevel_thickness > 0 or bevel_size > 0
    layers = []
    if bevel:
        for b in range(bevel_segments):
            t = b / bevel_segments
            layers.append((-bevel_thickness * math.cos(t * math.pi / 2), bevel_size * math.sin(t * math.pi / 2)))
    layers += [(0.0, bevel_size), (depth, bevel_size)]
    if bevel:
        for b in range(bevel_segments - 1, -1, -1):
            t = b / bevel_segments
            layers.append((depth + bevel_thickness * math.cos(t * math.pi / 2), bevel_size * math.sin(t * math.pi / 2)))
    z0, z1 = layers[0][0], layers[-1][0]
    tris, uvs = [], []
    for shape in shapes:
        for tri in shapely.constrained_delaunay_triangles(shape).geoms:
            (x0, y0), (x1, y1), (x2, y2) = list(tri.exterior.coords)[:3]
            if (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0) < 0:
                (x1, y1), (x2, y2) = (x2, y2), (x1, y1)
            tris.append([(x0, y0, z1), (x1, y1, z1), (x2, y2, z1)])
            tris.append([(x0, y0, z0), (x2, y2, z0), (x1, y1, z0)])
            uvs.append([(x0, y0), (x1, y1), (x2, y2)])
            uvs.append([(x0, y0), (x2, y2), (x1, y1)])
        for ring in [shape.exterior, *shape.interiors]:
            pts = np.asarray(ring.coords[:-1], float)
            if len(pts) < 3:
                continue
            rows = [np.column_stack([_offset(pts, bs), np.full(len(pts), z)]) for z, bs in layers]
            for lo, hi in zip(rows, rows[1:]):
                a0, b0 = lo, np.roll(lo, -1, 0)
                a1, b1 = hi, np.roll(hi, -1, 0)
                tris.extend(np.stack([a0, b0, b1], 1))
                tris.extend(np.stack([a0, b1, a1], 1))
                use_x = (np.abs(a0[:, 1] - b0[:, 1]) < np.abs(a0[:, 0] - b0[:, 0]))[:, None]
                wall = lambda q: np.column_stack([np.where(use_x[:, 0], q[:, 0], q[:, 1]), 1 - q[:, 2]])  # noqa: E731
                uvs.extend(np.stack([wall(a0), wall(b0), wall(b1)], 1))
                uvs.extend(np.stack([wall(a0), wall(b1), wall(a1)], 1))
    if not tris:
        return {"pos": np.zeros((0, 3), np.float32), "nrm": np.zeros((0, 3), np.float32),
                "uv": np.zeros((0, 2), np.float32), "idx": np.zeros((0, 3), np.int32)}
    pos = np.asarray(tris, np.float64).reshape(-1, 3)
    uv = np.asarray(uvs, np.float64).reshape(-1, 2)
    uv[:, 1] = 1 - uv[:, 1]
    return flat_normals({"pos": pos.astype(np.float32), "uv": uv.astype(np.float32),
                         "idx": np.arange(len(pos), dtype=np.int32).reshape(-1, 3)})


def flat_normals(m: dict) -> dict:
    t = m["pos"].reshape(-1, 3, 3).astype(np.float64)
    n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    m["nrm"] = np.repeat(n, 3, 0).astype(np.float32)
    return m


def center(m: dict) -> dict:
    if len(m["pos"]):
        m["pos"] = m["pos"] - (m["pos"].min(0) + m["pos"].max(0)) / 2
    return m


def primitive_geo(p: dict, typeface_path: str | Path | None = None) -> tuple[dict, list[str]]:
    g, warn = shape_geo(p, typeface_path)
    r = p.get("texture_region")
    if isinstance(r, (list, tuple)) and len(r) == 4:
        x0, y0, x1, y1 = (float(v) for v in r)
        g["uv"] = g["uv"] * np.array([x1 - x0, y1 - y0], np.float32) + np.array([x0, y0], np.float32)
    rep, off = p.get("texture_repeat") or [1, 1], p.get("texture_offset") or [0, 0]
    if list(rep) != [1, 1] or list(off) != [0, 0]:
        u = g["uv"][:, 0] * float(rep[0]) + float(off[0])
        v = 1 - ((1 - g["uv"][:, 1]) * float(rep[1]) + float(off[1]))
        g["uv"] = np.column_stack([u, v]).astype(np.float32)
    return g, warn


def shape_geo(p: dict, typeface_path: str | Path | None = None) -> tuple[dict, list[str]]:
    sx, sy, sz = (float(x) for x in p.get("size") or (1, 1, 1))
    seg = max(3, int(p.get("segments") or 48))
    shape = p.get("shape", "box")
    bevel = float(p.get("bevel") or 0)
    curve = max(4, seg >> 2)
    radius = min(float(p.get("radius") or 0), sx / 2, sy / 2)
    if shape == "box":
        return (rounded_box_geo(sx, sy, sz, radius, max(2, seg >> 2)) if radius > 0 else box_geo(sx, sy, sz)), []
    if shape == "plane":
        return (rounded_plane_geo(sx, sy, radius, max(2, seg >> 2)) if radius > 0 else plane_geo(sx, sy)), []
    if shape == "sphere":
        return sphere_geo(seg, max(2, seg >> 1), (sx, sy, sz)), []
    if shape in ("cylinder", "cone"):
        return cylinder_geo(0.5 if shape == "cylinder" else 0.0, 0.5, seg, (sx, sy, sz)), []
    if shape == "torus":
        tube = float(p.get("tube", 0.15))
        return torus_geo(max(sx / 2 - tube, 1e-3), tube, max(3, seg >> 2), seg), []
    if shape == "text":
        font, weight = p.get("font", "Inter"), int(p.get("weight", 400))
        rings, missing = typeface_rings(typeface_data(font, weight, typeface_path), str(p.get("text", "")),
                                        float(p.get("text_size", 0.5)), curve)
        warn = [f"{font} {weight} has no glyph for {' '.join(dict.fromkeys(missing))}"] if missing else []
        return center(extrude(shapes_of(rings), float(p.get("depth", 0.1)), bevel, bevel * 0.5)), warn
    if shape == "svg":
        shapes = shapes_of(svg_rings(str(p.get("path", "")), curve))
        if not shapes:
            raise ValueError("the SVG path draws nothing")
        g = center(extrude(shapes, float(p.get("depth", 0.1)), bevel, bevel * 0.5))
        size = g["pos"].max(0) - g["pos"].min(0)
        k = min(sx / max(size[0], 1e-9), sy / max(size[1], 1e-9))
        g["pos"][:, :2] *= k
        return flat_normals(g), []
    raise ValueError(f"unknown 3D primitive shape {shape}")

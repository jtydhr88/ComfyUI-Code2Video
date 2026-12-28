from __future__ import annotations

import math
from functools import lru_cache

import numpy as np

from .scene import color_lin

DRAWS = 11
GROW = 0.15


@lru_cache(maxsize=16)
def mulberry32(seed: int, n: int) -> np.ndarray:
    out = np.empty(n, np.float64)
    a = seed & 0xFFFFFFFF
    for i in range(n):
        a = (a + 0x6D2B79F5) & 0xFFFFFFFF
        t = a
        t = ((t ^ (t >> 15)) * (t | 1)) & 0xFFFFFFFF
        t ^= (t + (((t ^ (t >> 7)) * (t | 61)) & 0xFFFFFFFF)) & 0xFFFFFFFF
        out[i] = ((t ^ (t >> 14)) & 0xFFFFFFFF) / 4294967296.0
    return out


def _v(v, d) -> list:
    return [float(x) for x in v] if isinstance(v, (list, tuple)) and len(v) == len(d) else list(d)


def count(p: dict) -> int:
    lay = p.get("layout", "grid")
    if lay == "grid":
        g = _v(p.get("grid"), (10, 10, 1))
        return max(int(g[0]), 0) * max(int(g[1]), 0) * max(int(g[2]), 0)
    if lay == "list":
        return len([e for e in p.get("list") or [] if isinstance(e, dict)])
    return max(int(p.get("count", 100)), 0)


def euler_mats(e: np.ndarray) -> np.ndarray:
    a, b, c = (np.radians(e[:, k]) for k in range(3))
    ca, sa, cb, sb, cc, sc = np.cos(a), np.sin(a), np.cos(b), np.sin(b), np.cos(c), np.sin(c)
    m = np.empty((len(e), 3, 3))
    m[:, 0, 0], m[:, 0, 1], m[:, 0, 2] = cb * cc, -cb * sc, sb
    m[:, 1, 0], m[:, 1, 1], m[:, 1, 2] = ca * sc + sa * sb * cc, ca * cc - sa * sb * sc, -sa * cb
    m[:, 2, 0], m[:, 2, 1], m[:, 2, 2] = sa * sc - ca * sb * cc, sa * cc + ca * sb * sc, ca * cb
    return m


def layout(p: dict, t: float, tmpl: np.ndarray) -> tuple[np.ndarray, np.ndarray | None, np.ndarray | None]:
    n = count(p)
    lay = p.get("layout", "grid")
    r = mulberry32(int(p.get("seed", 1)), n * DRAWS).reshape(n, DRAWS) if n else np.zeros((0, DRAWS))
    pos = np.zeros((n, 3))
    rot = np.zeros((n, 3))
    scl = np.ones((n, 3))
    items = [e for e in p.get("list") or [] if isinstance(e, dict)] if lay == "list" else []
    jit = float(p.get("jitter", 0) or 0)
    if lay == "grid":
        g = [max(int(x), 1) for x in _v(p.get("grid"), (10, 10, 1))]
        sp = _v(p.get("spacing"), (1, 1, 1))
        i = np.arange(n)
        ix, iy, iz = i % g[0], (i // g[0]) % g[1], i // (g[0] * g[1])
        pos[:, 0] = (ix - (g[0] - 1) / 2) * sp[0]
        pos[:, 1] = ((g[1] - 1) / 2 - iy) * sp[1]
        pos[:, 2] = ((g[2] - 1) / 2 - iz) * sp[2]
        pos += (r[:, 0:3] - 0.5) * jit * np.array(sp)
    elif lay == "random":
        pos = (r[:, 0:3] - 0.5) * np.array(_v(p.get("size"), (10, 10, 10)))
    elif lay == "ring":
        size = _v(p.get("size"), (10, 10, 10))
        a = 2 * math.pi * np.arange(n) / max(n, 1)
        rad = size[0] / 2 * (1 + (r[:, 0] - 0.5) * jit)
        pos[:, 0], pos[:, 2] = np.cos(a) * rad, np.sin(a) * rad
        pos[:, 1] = (r[:, 1] - 0.5) * jit * size[1]
        rot[:, 1] = 90 - np.degrees(a)
    else:
        for k, e in enumerate(items):
            pos[k] = _v(e.get("position"), (0, 0, 0))
            rot[k] = _v(e.get("rotation"), (0, 0, 0))
            s = e.get("scale", 1)
            scl[k] = _v(s, (1, 1, 1)) if isinstance(s, list) else [float(s)] * 3
    lo, hi = _v(p.get("scale_range"), (1, 1))
    scl *= (lo + (hi - lo) * r[:, 3])[:, None]
    rot += (r[:, 4:7] * 2 - 1) * np.array(_v(p.get("turn"), (0, 0, 0)))
    amp = float(p.get("wave_amplitude", 0) or 0)
    if amp:
        k = 2 * math.pi / max(float(p.get("wave_length", 4) or 4), 1e-3)
        w = k * float(p.get("wave_speed", 1) or 0)
        pos[:, 1] += amp * np.sin(k * pos[:, 0] - w * t) * np.cos(0.8 * k * pos[:, 2] + 0.6 * w * t)
    reveal = float(p.get("reveal", 1.0) if p.get("reveal") is not None else 1.0)
    if reveal < 1:
        order = p.get("reveal_order", "index")
        if order == "random":
            rank = r[:, 8]
        elif order == "center":
            d = np.linalg.norm(pos - pos.mean(0), axis=1) if n else np.zeros(0)
            rank = d / max(float(d.max()) if n else 1.0, 1e-9)
        else:
            rank = np.arange(n) / max(n, 1)
        g = np.clip((reveal - rank * (1 - GROW)) / GROW, 0, 1)
        scl *= (g * g * (3 - 2 * g))[:, None]
    spin = float(p.get("spin", 0) or 0)
    th, z = r[:, 7] * 2 * math.pi, r[:, 9] * 2 - 1
    axes = np.stack([np.sqrt(1 - z * z) * np.cos(th), np.sqrt(1 - z * z) * np.sin(th), z], 1)
    R = euler_mats(rot)
    if spin:
        a = math.radians(spin * t)
        K = np.zeros((n, 3, 3))
        K[:, 0, 1], K[:, 0, 2], K[:, 1, 0] = -axes[:, 2], axes[:, 1], axes[:, 2]
        K[:, 1, 2], K[:, 2, 0], K[:, 2, 1] = -axes[:, 0], -axes[:, 1], axes[:, 0]
        R = R @ (np.eye(3) + math.sin(a) * K + (1 - math.cos(a)) * K @ K)
    m = np.zeros((n, 4, 4))
    m[:, 3, 3] = 1
    m[:, :3, :3] = R * scl[:, None, :]
    m[:, :3, 3] = pos
    m = m @ tmpl
    cols = None
    palette = [c for c in p.get("colors") or [] if isinstance(c, str)]
    if palette or any(e.get("color") for e in items):
        lin = [color_lin(c) for c in palette]
        cols = np.ones((n, 3))
        for k in range(n):
            if k < len(items) and items[k].get("color"):
                cols[k] = color_lin(items[k]["color"])
            elif lin:
                cols[k] = lin[min(int(r[k, 10] * len(lin)), len(lin) - 1)]
    regions = None
    tiles = p.get("tiles")
    if (isinstance(tiles, list) and len(tiles) == 2) or any(e.get("region") for e in items):
        regions = np.tile([0.0, 0.0, 1.0, 1.0], (n, 1))
        if isinstance(tiles, list) and len(tiles) == 2:
            cx, cy = max(int(tiles[0]), 1), max(int(tiles[1]), 1)
            i = np.arange(n)
            c, rr = i % cx, (i // cx) % cy
            regions = np.stack([c / cx, rr / cy, (c + 1) / cx, (rr + 1) / cy], 1)
        for k, e in enumerate(items):
            if isinstance(e.get("region"), list) and len(e["region"]) == 4:
                regions[k] = [float(x) for x in e["region"]]
    return m, cols, regions

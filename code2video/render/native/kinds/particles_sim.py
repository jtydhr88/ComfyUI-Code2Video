from __future__ import annotations

import json
import math
from functools import lru_cache

import numpy as np
import skia
from PIL import Image

from ....schema.presets import presets
from ..evaluate import CURRENT
from ..values import has_anim, parse_color, resolve
from . import refs

TAU, RAD = math.pi * 2, math.pi / 180
SPRITE = {"dot": 0, "square": 1, "glow": 2, "streak": 3, "image": 4}


def _u32(x) -> np.ndarray:
    return np.asarray(x).astype(np.int64).astype(np.uint32)


def hash01(seed: int, i) -> np.ndarray:
    a = np.uint32(((seed ^ 0x9E3779B9) & 0xFFFFFFFF) * 0x85EBCA6B & 0xFFFFFFFF)
    h = _u32(i)
    h += np.uint32(0x7F4A7C15)
    h *= np.uint32(0xC2B2AE35)
    h ^= a
    h ^= h >> np.uint32(15)
    h *= np.uint32(0x2C1B3C6D)
    h ^= h >> np.uint32(12)
    h *= np.uint32(0x297A2D39)
    h ^= h >> np.uint32(15)
    return h * (1 / 4294967296)


def _cell(seed: int, i, j) -> np.ndarray:
    return hash01(seed, (_u32(i) * np.uint32(73856093)) ^ (_u32(j) * np.uint32(19349663)))


def vnoise(seed: int, x: np.ndarray, y: np.ndarray) -> np.ndarray:
    ix, iy = np.floor(x), np.floor(y)
    fx, fy = x - ix, y - iy
    sx, sy = fx * fx * (3 - 2 * fx), fy * fy * (3 - 2 * fy)
    if not len(ix):
        return np.zeros(0)
    x0, y0 = ix.min(), iy.min()
    nx, ny = int(ix.max() - x0) + 2, int(iy.max() - y0) + 2
    if nx * ny <= 4 * len(ix) + 256:
        jj, ii = np.mgrid[0:ny, 0:nx]
        tab = _cell(seed, ii + x0, jj + y0).ravel()
        k = ((iy - y0) * nx + (ix - x0)).astype(np.intp)
        a, b, c, d = tab.take(k), tab.take(k + 1), tab.take(k + nx), tab.take(k + nx + 1)
    else:
        a, b, c, d = _cell(seed, ix, iy), _cell(seed, ix + 1, iy), _cell(seed, ix, iy + 1), _cell(seed, ix + 1, iy + 1)
    return a + (b - a) * sx + (c - a) * sy + (a - b - c + d) * sx * sy


def fbm(seed: int, x: np.ndarray, y: np.ndarray) -> np.ndarray:
    return (vnoise(seed, x, y) * 0.6 + vnoise(seed + 31, x * 2.03, y * 2.03) * 0.3 +
            vnoise(seed + 77, x * 4.1, y * 4.1) * 0.1) * 2 - 1


def effective(p: dict, own) -> dict:
    name = p.get("preset")
    pr = ((presets().get("particles") or {}).get(name) or {}).get("params") if name and name != "none" else None
    if not pr:
        return p
    out = {**p, **pr}
    for k in own:
        out[k] = p[k]
    return out


def own_params(node) -> list:
    at = [(e.get("params") or {}).get("property") or "" for e in node.chain if e.get("kind") == "animate"]
    return [*(node.layer.get("params") or {}), *(k[7:] for k in at if k.startswith("params."))]


def rate_source(node):
    v = (node.layer.get("params") or {}).get("rate")
    for e in node.chain:
        if e.get("kind") == "animate" and (e.get("params") or {}).get("property") == "params.rate":
            v = e["params"].get("value")
    return v if has_anim(v) else None


def rate_table(node, src, p: dict, duration: float, fps: float) -> dict:
    s0 = p["emit_start"] - p["prewarm"]
    dt = 1 / (fps * 4)
    n = math.ceil((duration - s0) / dt) + 2
    key = json.dumps([src, s0, n, fps], sort_keys=True)
    hit = node.cache.get("rate")
    if hit and hit["key"] == key:
        return hit
    values = node.scope.values

    def rate(b):
        try:
            v = float(resolve(src, b, values) or 0)
        except (TypeError, ValueError):
            v = 0.0
        return max(0.0, v if math.isfinite(v) else 0.0)
    cum = np.zeros(n)
    prev = rate(s0)
    for i in range(1, n):
        r = rate(s0 + i * dt)
        cum[i] = cum[i - 1] + (prev + r) / 2 * dt
        prev = r
    hit = node.cache["rate"] = {"key": key, "s0": s0, "dt": dt, "cum": cum}
    return hit


def count_at(tab: dict, t: float) -> float:
    cum = tab["cum"]
    f = (t - tab["s0"]) / tab["dt"]
    i = math.floor(f)
    if i < 0:
        return 0.0
    if i >= len(cum) - 1:
        return float(cum[-1])
    return float(cum[i] + (cum[i + 1] - cum[i]) * (f - i))


def time_of(tab: dict, c: np.ndarray) -> np.ndarray:
    cum = tab["cum"]
    lo = np.clip(np.searchsorted(cum, c, side="left") - 1, 0, len(cum) - 2)
    a, b = cum[lo], cum[lo + 1]
    k = np.where(b > a, (c - a) / np.where(b > a, b - a, 1.0), 0.0)
    return tab["s0"] + (lo + k) * tab["dt"]


@lru_cache(maxsize=32)
def opaque_points(key: tuple) -> np.ndarray:
    img = Image.open(key[0]).convert("RGBA")
    k = min(1.0, 256 / max(img.width, img.height))
    w, h = max(1, math.floor(img.width * k + 0.5)), max(1, math.floor(img.height * k + 0.5))
    a = np.asarray(img.resize((w, h), Image.BILINEAR))[..., 3]
    j, i = np.nonzero(a > 127)
    return np.stack([(i + 0.5) / w, (j + 0.5) / h], 1).ravel()


def outline_points(node, st, p: dict) -> np.ndarray | None:
    cur = CURRENT[0]
    if cur is None:
        return None
    t = refs.target_of(cur[0], node, p.get("emitter_layer") or "")
    if t is None:
        return None
    path = refs.outline(t, t.cache["st"])
    if path is None or path.isEmpty():
        return None
    lengths = []
    m = skia.PathMeasure(path, False)
    while True:
        lengths.append(m.getLength())
        if not m.nextContour():
            break
    total = sum(lengths)
    if not total > 0:
        return None
    pts = []
    m = skia.PathMeasure(path, False)
    seg, start = 0, 0.0
    n = 600
    for i in range(n):
        s = (i + 0.5) / n * total
        while s > start + lengths[seg] and seg < len(lengths) - 1:
            start += lengths[seg]
            m.nextContour()
            seg += 1
        q = m.getPosTan(min(max(s - start, 0.0), lengths[seg]))[0]
        pts.append((q.x(), q.y()))
    mat = np.linalg.inv(refs.box_matrix(node, st)) @ refs.box_matrix(t)
    return refs.apply(mat, pts).ravel()


def colors(cs) -> np.ndarray:
    cs = cs if isinstance(cs, list) and cs else ["#ffffff"]
    return np.array([parse_color(c) or (255, 255, 255, 1) for c in cs], np.float64)


def _statics(p: dict, W: float, H: float, ids: np.ndarray, b: np.ndarray, values: dict, src: dict) -> dict | None:
    seed = int(p["seed"]) * 7919

    def r(n):
        return hash01(seed + n, ids)
    life = max(p["lifetime"], 0.01)
    n = len(ids)
    u, v = r(2), r(3)
    ew, eh = p["emitter_width"] * W, p["emitter_height"] * H
    ea = p["emitter_angle"] * RAD
    ec, es = math.cos(ea), math.sin(ea)
    ox = oy = np.zeros(n)
    em = p.get("emitter")
    if em == "line":
        ox = (u - 0.5) * ew
    elif em == "box":
        ox, oy = (u - 0.5) * ew, (v - 0.5) * eh
    elif em in ("circle", "ring"):
        rr = 1.0 if em == "ring" else np.sqrt(v)
        th = u * TAU
        ox, oy = np.cos(th) * ew / 2 * rr, np.sin(th) * eh / 2 * rr
    elif em == "image" and src.get("pts") is not None and len(src["pts"]):
        pts = src["pts"]
        m = np.minimum(np.floor(u * len(pts) / 2), len(pts) // 2 - 1).astype(np.int64) * 2
        bw, bh = ew or W, eh or H
        ox = (pts[m] - 0.5) * bw + (v - 0.5) * bw / 256
        oy = (pts[m + 1] - 0.5) * bh + (r(4) - 0.5) * bh / 256
    cx, cy = _at(p["x"], b, values) * W, _at(p["y"], b, values) * H
    px0, py0 = cx + ox * ec - oy * es, cy + ox * es + oy * ec
    if em == "layer":
        o = src.get("outline")
        if o is None or not len(o):
            return None
        m = np.minimum(np.floor(u * len(o) / 2), len(o) // 2 - 1).astype(np.int64) * 2
        px0, py0 = o[m], o[m + 1]
    d = np.full(n, p["direction"] * RAD)
    if p.get("radial"):
        dx, dy = px0 - cx, py0 - cy
        d = np.where(dx * dx + dy * dy > 1e-6, np.arctan2(dy, dx), d)
    d = d + (r(5) - 0.5) * p["spread"] * RAD
    sp = p["speed"] * H * (1 + p["speed_var"] * (2 * r(6) - 1))
    sv = 1 + p["size_var"] * (2 * r(7) - 1)
    cols = colors(p.get("colors"))
    nc = len(cols)
    return {"b": b, "L": life * (1 + p["lifetime_var"] * (2 * r(1) - 1)), "px0": px0, "py0": py0,
            "vx0": np.cos(d) * sp, "vy0": np.sin(d) * sp, "sv": sv,
            "pick": np.minimum(np.floor(r(8) * nc), nc - 1).astype(np.int64),
            "rot0": p["rotation"] + p["rotation_var"] * (2 * r(9) - 1),
            "spin": p["spin"] + p["spin_var"] * (2 * r(10) - 1), "ph": r(11), "tw": r(13),
            "soft": np.clip(p["softness"] + p["softness_var"] * (2 * r(12) - 1), 0, 1)}


def _cat(parts: list[dict]) -> dict:
    return parts[0] if len(parts) == 1 else {k: np.concatenate([q[k] for q in parts]) for k in parts[0]}


def simulate(p: dict, W: float, H: float, t: float, duration: float, values: dict, src: dict | None = None,
             cache: dict | None = None) -> np.ndarray:
    src = src or {}
    life = max(p["lifetime"], 0.01)
    lmax = life * (1 + p["lifetime_var"])
    end = duration if p["emit_end"] < 0 else p["emit_end"]
    parts = []
    tab = src.get("rate")
    if tab is not None:
        i0 = max(1, math.ceil(count_at(tab, t - lmax) - 1e-9))
        i1 = math.floor(count_at(tab, min(t, end)) + 1e-9)
    elif p["rate"] > 0:
        s0 = p["emit_start"] - p["prewarm"]
        i0 = max(0, math.ceil((t - lmax - s0) * p["rate"] - 1e-9))
        i1 = math.floor((min(t, end) - s0) * p["rate"] + 1e-9)
    else:
        i0, i1 = 0, -1
    if i1 >= i0:
        def births(lo, hi):
            k = np.arange(lo, hi)
            return k, (time_of(tab, k.astype(np.float64)) if tab is not None else s0 + k / p["rate"])
        if cache is None or p.get("emitter") == "layer":
            S = _statics(p, W, H, *births(i0, i1 + 1), values, src)
        else:
            key = json.dumps([{k: v for k, v in p.items() if k not in ("size", "opacity_scale")}, W, H, tab and tab["key"],
                              id(src.get("pts"))], sort_keys=True, default=str)
            c = cache.get("statics")
            if not (c and c["key"] == key and c["lo"] <= i0 and i1 < c["hi"]):
                hi = i1 + 1 + (i1 - i0 + 1) // 2 + 64
                c = cache["statics"] = {"key": key, "lo": i0, "hi": hi,
                                        "S": _statics(p, W, H, *births(i0, hi), values, src)}
            S = c["S"] and {k: v[i0 - c["lo"]:i1 - c["lo"] + 1] for k, v in c["S"].items()}
        if S is None:
            return np.zeros((0, 11), np.float32)
        parts.append(S)
    for k, bu in enumerate(p.get("bursts") if isinstance(p.get("bursts"), list) else []):
        tb, n = (bu[0], bu[1]) if isinstance(bu, list) else (bu.get("t"), bu.get("count"))
        if not (t >= tb and t < tb + lmax) or not n or n <= 0:
            continue
        j = np.arange(math.ceil(n))
        S = _statics(p, W, H, 10_000_000 * (k + 1) + j, np.full(len(j), float(tb)), values, src)
        if S is None:
            return np.zeros((0, 11), np.float32)
        parts.append(S)
    if not parts:
        return np.zeros((0, 11), np.float32)
    S = _cat(parts)
    a = t - S["b"]
    keep = (a >= 0) & (a < S["L"])
    if not keep.all():
        S = {k: v[keep] for k, v in S.items()}
        a = a[keep]
    f = a / S["L"]
    px0, py0, vx0, vy0 = S["px0"], S["py0"], S["vx0"], S["vy0"]
    grav = p.get("gravity") or [0, 0]
    g0, g1 = grav[0] * H, grav[1] * H
    k = p["drag"]
    if abs(k) < 1e-6:
        x, y = px0 + vx0 * a + 0.5 * g0 * a * a, py0 + vy0 * a + 0.5 * g1 * a * a
        vx, vy = vx0 + g0 * a, vy0 + g1 * a
    else:
        e = np.exp(-k * a)
        m = (1 - e) / k
        x, y = px0 + (vx0 - g0 / k) * m + g0 / k * a, py0 + (vy0 - g1 / k) * m + g1 / k * a
        vx, vy = vx0 * e + g0 / k * (1 - e), vy0 * e + g1 / k * (1 - e)
    s0, s1 = p["size"] * S["sv"], (p["size"] if p["size_end"] < 0 else p["size_end"]) * S["sv"]
    size = (s0 + (s1 - s0) * f) * H
    o1 = p["opacity"] if p["opacity_end"] < 0 else p["opacity_end"]
    fade = np.minimum(np.minimum(f / p["fade_in"] if p["fade_in"] > 0 else 1.0,
                                 (1 - f) / p["fade_out"] if p["fade_out"] > 0 else 1.0), 1.0)
    alpha = (p["opacity"] + (o1 - p["opacity"]) * f) * np.maximum(fade, 0) * p["opacity_scale"]
    if p["twinkle"] > 0:
        alpha = alpha * (1 - p["twinkle"] * (0.5 - 0.5 * np.cos((p["twinkle_speed"] * a + S["tw"]) * 2 * np.pi)))
    cols = colors(p.get("colors"))
    nc = len(cols)
    if p.get("color_mode") == "life" and nc > 1:
        pos = f * (nc - 1)
        i = np.minimum(np.floor(pos), nc - 2).astype(np.int64)
        col = cols[i] + (cols[i + 1] - cols[i]) * (pos - i)[:, None]
    else:
        col = cols[S["pick"]]
    rot = (S["rot0"] + S["spin"] * a) * RAD
    kind = SPRITE.get(p.get("sprite"), 0)
    asp = math.sqrt(p["aspect"]) if kind in (1, 4) else 1
    w, h = size * asp, size / asp
    if p["flip"] > 0:
        h = h * np.cos((p["flip"] * a + S["ph"]) * TAU)
    if kind == 3:
        rot = np.arctan2(vy, vx)
        w = np.maximum(size, np.hypot(vx, vy) * p["streak_length"])
        h = size
        x = x - np.cos(rot) * (w / 2 - size / 2)
        y = y - np.sin(rot) * (w / 2 - size / 2)
    extra = (a,) if p["turbulence"] > 0 else ()
    out = np.empty((len(a), 11 + len(extra)), np.float64)
    for c, val in enumerate((x, y, w, h, col[:, 0] / 255, col[:, 1] / 255, col[:, 2] / 255, alpha * col[:, 3], rot,
                             S["soft"], float(kind), *extra)):
        out[:, c] = val
    out = out[(alpha > 0) & (size > 0)]
    mx = max(1, int(p["max_particles"]))
    return out[-mx:] if len(out) > mx else out


def _at(v, b: np.ndarray, values: dict):
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v)
    ub, inv = np.unique(b, return_inverse=True)
    vals = np.array([float(resolve(v, float(x), values)) for x in ub])
    return vals[inv]

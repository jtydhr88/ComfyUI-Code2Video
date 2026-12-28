from __future__ import annotations

import math

import numpy as np

from ..kinds.particles_sim import fbm, hash01
from . import lens
from .scene import color_lin, vec

TAU = math.pi * 2
ROW = 12


def simulate(p: dict, t: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    t = t + float(p["time_offset"])
    rate = max(float(p["rate"]), 0.0)
    life = max(float(p["lifetime"]), 0.01)
    lv = float(p["lifetime_var"])
    s0 = -float(p["prewarm"])
    none = (np.zeros((0, 3)), np.zeros(0), np.zeros((0, 3)))
    if rate <= 0:
        return none
    i0 = max(0, math.ceil((t - life * (1 + lv) - s0) * rate - 1e-9))
    i1 = math.floor((t - s0) * rate + 1e-9)
    if i1 < i0:
        return none
    k = np.arange(i0, i1 + 1)
    seed = int(p["seed"]) * 7919
    age = t - (s0 + k / rate)
    L = life * (1 + lv * (2 * hash01(seed + 1, k) - 1))
    keep = (age >= 0) & (age < L)
    k, age, L = k[keep], age[keep], L[keep]
    r = lambda n: hash01(seed + n, k)  # noqa: E731
    ext = vec(p.get("extent"), (1, 1, 1))
    shape = p.get("shape", "box")
    pos = np.zeros((len(k), 3))
    if shape == "box":
        pos = np.stack([(r(2) - 0.5) * ext[0], (r(3) - 0.5) * ext[1], (r(4) - 0.5) * ext[2]], 1)
    elif shape == "sphere":
        y, th, rr = 2 * r(2) - 1, r(3) * TAU, np.cbrt(r(4))
        q = np.sqrt(np.maximum(1 - y * y, 0))
        pos = np.stack([q * np.cos(th) * rr * ext[0] / 2, y * rr * ext[1] / 2, q * np.sin(th) * rr * ext[2] / 2], 1)
    elif shape == "disc":
        th, rr = r(2) * TAU, np.sqrt(r(3))
        pos = np.stack([np.cos(th) * rr * ext[0] / 2, np.zeros(len(k)), np.sin(th) * rr * ext[2] / 2], 1)
    v = np.array(vec(p.get("velocity"), (0, 1, 0)))
    sp = float(np.linalg.norm(v))
    d = v / sp if sp > 0 else np.array([0.0, 1.0, 0.0])
    e1 = np.cross(d, [1.0, 0.0, 0.0] if abs(d[0]) < 0.9 else [0.0, 1.0, 0.0])
    e1 = e1 / np.linalg.norm(e1)
    e2 = np.cross(d, e1)
    ca = 1 - r(5) * (1 - math.cos(math.radians(float(p["spread"])) / 2))
    sa = np.sqrt(np.maximum(1 - ca * ca, 0))
    ph = r(6) * TAU
    dirs = d * ca[:, None] + (np.cos(ph)[:, None] * e1 + np.sin(ph)[:, None] * e2) * sa[:, None]
    v0 = dirs * (sp * (1 + float(p["speed_var"]) * (2 * r(7) - 1)))[:, None]
    g = np.array(vec(p.get("gravity"), (0, 0, 0)))
    dr = float(p["drag"])
    a = age[:, None]
    if abs(dr) < 1e-6:
        x = pos + v0 * a + 0.5 * g * a * a
    else:
        m = (1 - np.exp(-dr * a)) / dr
        x = pos + (v0 - g / dr) * m + g / dr * a
    turb = float(p["turbulence"])
    if turb > 0 and len(k):
        tsc = 1 / max(float(p["turbulence_scale"]), 1e-6)
        z = t * float(p["turbulence_speed"])
        ramp = turb * (1 - np.exp(-3 * age))
        px, py, pz = x[:, 0] * tsc, x[:, 1] * tsc, x[:, 2] * tsc
        x = x + np.stack([fbm(seed + 101, py + z, pz), fbm(seed + 202, pz + z, px), fbm(seed + 303, px + z, py)],
                         1) * ramp[:, None]
    f = age / L
    sv = 1 + float(p["size_var"]) * (2 * r(8) - 1)
    size = float(p["size"])
    end = size if float(p["size_end"]) < 0 else float(p["size_end"])
    diam = (size + (end - size) * f) * sv
    c0 = np.array(color_lin(p.get("color")))
    c1 = np.array(color_lin(p["color_end"])) if p.get("color_end") else c0
    col = c0 + (c1 - c0) * f[:, None]
    fi, fo = float(p["fade_in"]), float(p["fade_out"])
    fade = np.clip(np.minimum(f / fi if fi > 0 else 1.0, (1 - f) / fo if fo > 0 else 1.0) * np.ones(len(k)), 0, 1)
    fl = float(p["flicker"])
    if fl > 0:
        fs = float(p["flicker_speed"])
        fade = fade * (1 - fl * (0.5 + 0.25 * np.sin(TAU * (fs * age + r(9))) +
                                 0.25 * np.sin(TAU * (fs * 1.618 * age + r(10)))))
    return x, diam, col * (float(p["intensity"]) * fade)[:, None]


def edge(r, soft: float, scale: float):
    return 1 - 2 * scale / np.maximum(2 * r, scale) - soft


def cover(e0):
    w = 1 - e0
    lo = np.maximum(-e0 / np.maximum(w, 1e-9), 0)
    F = lambda x: e0 * (x - x ** 3 + x ** 4 / 2) + w * (x * x / 2 - 3 * x ** 4 / 4 + 2 * x ** 5 / 5)  # noqa: E731
    return np.maximum(e0, 0) ** 2 + 2 * w * (F(1.0) - F(lo))


def seen(pos: np.ndarray, diam: np.ndarray, m: np.ndarray, cam: dict, W: int, H: int) -> tuple:
    wp = pos @ m[:3, :3].T + m[:3, 3]
    rw = diam / 2 * abs(np.linalg.det(m[:3, :3])) ** (1 / 3)
    cm = np.asarray(cam["matrix"], np.float64).reshape(4, 4)
    v = (wp - cm[:3, 3]) @ cm[:3, :3]
    dist = -v[:, 2]
    if cam.get("circle") is not None:
        cx, cy, dist = lens.project(cam, W, H, v).T
        ppu = lens.scale(cam, H) / np.maximum(dist, 1e-9)
    elif cam.get("ortho"):
        ppu = np.full(len(v), H / (2 * cam["ortho"]))
    else:
        ppu = H / (2 * math.tan(cam["fov"] / 2)) / np.maximum(dist, 1e-9)
    if cam.get("circle") is None:
        cx, cy = W / 2 + v[:, 0] * ppu, H / 2 - v[:, 1] * ppu
    return wp, rw, cx, cy, dist, ppu


def clear_of(fog: dict | None, dist: np.ndarray) -> np.ndarray:
    return 1 - np.clip((dist - fog["near"]) / max(fog["far"] - fog["near"], 1e-5), 0, 1) if fog else np.ones(len(dist))


def discs(p: dict, t: float, m: np.ndarray, op: float, cam: dict, W: int, H: int, scale: float, fog: dict | None) -> np.ndarray:
    pos, diam, col = simulate(p, t)
    wp, rw, _, _, dist, ppu = seen(pos, diam, m, cam, W, H)
    col = col * (op * clear_of(fog, dist))[:, None]
    rows = np.c_[wp, np.maximum(rw, float(p["min_size"]) * H / 2 / ppu), col, np.full(len(wp), float(p["softness"]))]
    return np.pad(rows[col.max(1, initial=0) > 0], ((0, 0), (0, ROW - rows.shape[1]))).astype(np.float32)


def sprites(p: dict, t: float, m: np.ndarray, op: float, cam: dict, W: int, H: int, scale: float,
            fog: dict | None) -> np.ndarray:
    pos, diam, col = simulate(p, t)
    if not len(pos) or op <= 0:
        return np.zeros((0, ROW), np.float32)
    _, rw, cx, cy, dist, ppu = seen(pos, diam, m, cam, W, H)
    rad = np.maximum(rw * ppu, float(p["min_size"]) * H / 2)
    dof = cam.get("dof")
    coc = np.zeros(len(pos)) if not dof else \
        0.4 * W * np.abs(np.clip((dof["focus"] - dist) * dof["aperture"], -dof["maxblur"], dof["maxblur"]))
    reff = np.maximum(np.sqrt(rad * rad + coc * coc), 0.75 * scale)
    soft = float(p["softness"])
    col = col * (op * (rad / reff) ** 2 * cover(1 - soft) / cover(edge(reff, soft, scale)) * clear_of(fog, dist))[:, None]
    ok = (dist > cam["near"]) & (dist < cam["far"]) & (cx + reff > 0) & (cx - reff < W) & (cy + reff > 0) & \
        (cy - reff < H) & (col.max(1) > 0)
    out = np.zeros((int(ok.sum()), ROW), np.float32)
    for j, c in enumerate((cx, cy, reff, dist, rw)):
        out[:, j] = c[ok]
    out[:, 5] = soft
    out[:, 6] = 2 * scale / np.maximum(2 * reff[ok], scale)
    out[:, 8:11] = col[ok]
    return out

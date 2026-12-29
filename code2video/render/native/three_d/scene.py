from __future__ import annotations

import math

import numpy as np

from ....kinds.core_3d import FINISH
from ..values import easing_fn, has_anim, is_none, kind_defaults, lerp, parse_color, resolve, resolve_params, set_path
from .studio import STUDIO

TR3 = {"x", "y", "z", "rotation", "rotation_x", "rotation_y", "scale", "opacity"}
KEY_FIELDS = ("position", "target", "up", "roll", "fov", "near", "far", "ortho_height", "image_circle")
DEFAULT_ENV = {"color": "#ffffff", "ground_color": "#444444", "intensity": 1.5}
DEFAULT_SUN = {"type": "directional", "color": "#ffffff", "intensity": 2.5, "position": {"x": 3, "y": 5, "z": 4},
               "cast_shadow": False}
DEFAULT_LIGHTS = {"lights": [DEFAULT_SUN], "environment": DEFAULT_ENV}


def flatten(objects: list) -> list[dict]:
    out: list[dict] = []

    def add(lst, parent, path, top):
        for i, o in enumerate(lst if isinstance(lst, list) else []):
            if not isinstance(o, dict):
                continue
            here = f"{path}[{i}]"
            k = len(out)
            raw = o.get("params") or {}
            own = {**o, "params": {a: b for a, b in raw.items() if a not in ("objects", "template")}} \
                if o.get("kind") in ("group", "instances") else o
            tmpl = raw.get("template") if o.get("kind") == "instances" else None
            out.append({"o": own, "parent": parent, "path": here, "top": i if top is None else top,
                        "template": tmpl[0] if isinstance(tmpl, list) and tmpl and isinstance(tmpl[0], dict) else
                        {"kind": "primitive", "params": {}}})
            if o.get("kind") == "group":
                add((o.get("params") or {}).get("objects"), k, f"{here}.params.objects", out[k]["top"])
    add(objects, -1, "objects", None)
    return out


def eval_object(o: dict, t: float, values: dict) -> tuple[dict, dict]:
    params = resolve_params(o.get("params"), kind_defaults("object3d", o["kind"]), t, values)
    tr: dict = {}
    for e in o.get("chain") or []:
        ep = e.get("params") or {}
        if e.get("kind") == "transform":
            tr.update({k: resolve(v, t, values) for k, v in ep.items() if k in TR3})
        elif e.get("kind") == "animate":
            prop, v = str(ep.get("property")), resolve(ep.get("value"), t, values)
            if prop.startswith("params."):
                set_path(params, prop[7:], v)
            elif prop.startswith("transform."):
                tr[prop[10:]] = v
            elif prop in TR3:
                tr[prop] = v
            else:
                set_path(params, prop, v)
    return params, tr


def srgb_lin(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def linear(c: np.ndarray) -> np.ndarray:
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def color_lin(css, fallback: str = "#ffffff") -> list[float]:
    c = parse_color(fallback if is_none(css) else css or fallback) or parse_color(fallback) or (255, 255, 255, 1)
    return [srgb_lin(c[i] / 255) for i in range(3)]


def finish(p: dict, whole: bool = True) -> dict:
    given = {k: p.get(k) if p.get(k) is not None else v for k, v in FINISH.items() if whole or p.get(k) is not None}
    return {k: color_lin(v, FINISH[k]) if isinstance(FINISH[k], str) else float(v) for k, v in given.items()}


def q_euler(x: float, y: float, z: float) -> np.ndarray:
    c1, c2, c3 = (math.cos(math.radians(a) / 2) for a in (x, y, z))
    s1, s2, s3 = (math.sin(math.radians(a) / 2) for a in (x, y, z))
    return np.array([s1 * c2 * c3 + c1 * s2 * s3, c1 * s2 * c3 - s1 * c2 * s3, c1 * c2 * s3 + s1 * s2 * c3,
                     c1 * c2 * c3 - s1 * s2 * s3])


def q_mul(a, b) -> np.ndarray:
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return np.array([ax * bw + aw * bx + ay * bz - az * by, ay * bw + aw * by + az * bx - ax * bz,
                     az * bw + aw * bz + ax * by - ay * bx, aw * bw - ax * bx - ay * by - az * bz])


def q_mat(q) -> np.ndarray:
    x, y, z, w = np.asarray(q, float) / max(float(np.linalg.norm(q)), 1e-12)
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def q_slerp(a, b, k: float) -> np.ndarray:
    a, b = np.asarray(a, float) / np.linalg.norm(a), np.asarray(b, float) / np.linalg.norm(b)
    d = float(a @ b)
    if d < 0:
        b, d = -b, -d
    if d > 0.9995:
        o = a + (b - a) * k
        return o / np.linalg.norm(o)
    th = math.acos(min(d, 1.0))
    return (math.sin((1 - k) * th) * a + math.sin(k * th) * b) / math.sin(th)


def vec(v, d) -> list[float]:
    return [float(x) for x in v] if isinstance(v, (list, tuple)) and len(v) == 3 else [float(x) for x in d]


def place(p: dict, tr: dict) -> np.ndarray:
    pos = vec(p.get("position"), (0, 0, 0))
    q = np.array([0.0, 0.0, 0.0, 1.0])
    if isinstance(p.get("quaternion"), list) and len(p["quaternion"]) == 4:
        q = np.array([float(x) for x in p["quaternion"]])
        q /= max(float(np.linalg.norm(q)), 1e-12)
    q = q_mul(q, q_euler(*vec(p.get("rotation"), (0, 0, 0))))
    if tr.get("rotation_x") or tr.get("rotation_y") or tr.get("rotation"):
        q = q_mul(q, q_euler(tr.get("rotation_x") or 0, tr.get("rotation_y") or 0, tr.get("rotation") or 0))
    s, sx = p.get("scale", 1), vec(p.get("scale_xyz"), (1, 1, 1))
    s = 1.0 if s is None else float(s)
    ts = tr.get("scale")
    ts = [1, 1, 1] if ts is None else [ts[0], ts[1], 1] if isinstance(ts, list) else [ts, ts, ts]
    m = np.eye(4)
    m[:3, :3] = q_mat(q) @ np.diag([s * sx[0] * ts[0], s * sx[1] * ts[1], s * sx[2] * ts[2]])
    pv = np.array(vec(p.get("pivot"), (0, 0, 0)))
    m[:3, 3] = np.array([pos[0] + (tr.get("x") or 0), pos[1] + (tr.get("y") or 0), pos[2] + (tr.get("z") or 0)]) + \
        pv - m[:3, :3] @ pv
    return m


def rot_about(v, axis, deg: float) -> np.ndarray:
    a = math.radians(deg)
    axis = axis / np.linalg.norm(axis)
    return v * math.cos(a) + np.cross(axis, v) * math.sin(a) + axis * (axis @ v) * (1 - math.cos(a))


def opacity(p: dict, tr: dict) -> float:
    o = p.get("opacity", 1)
    return float(1 if o is None else o) * float(tr["opacity"] if tr.get("opacity") is not None else 1)


def clip_time(p: dict, t: float, duration: float, second: bool = False) -> float:
    at = p.get("animation_time")
    speed = p.get("animation_speed", 1) if p.get("animation_speed") is not None else 1
    if second:
        ct = (p.get("animation2_offset") or 0) + t * speed
    elif at is not None and at >= 0:
        ct = at
    else:
        ct = (p.get("animation_offset") or 0) + t * speed
    if duration > 0:
        ct = ct % duration if p.get("animation_loop", True) else min(max(ct, 0), duration - 1e-5)
        ct = 0.0 if duration - ct < 1e-6 else ct
    return float(ct)


def video_index(p: dict, t: float, vf: dict) -> int:
    idx = math.floor(max(t, 0) * float(p.get("video_speed", 1) or 0) * vf["fps"] + 1e-6)
    if p.get("video_loop", True) and vf["count"] > 0:
        idx %= vf["count"]
    return min(max(idx, 0), vf["count"] - 1)


def between(keys: list, t: float) -> tuple[int, int, float]:
    i = 0
    while i < len(keys) - 1 and keys[i + 1]["t"] <= t:
        i += 1
    j = min(i + 1, len(keys) - 1)
    a, b = keys[i], keys[j]
    return i, j, 0.0 if j == i or t <= a["t"] else easing_fn(a.get("easing") or "linear")(
        min(max((t - a["t"]) / max(b["t"] - a["t"], 1e-9), 0.0), 1.0))


def cam_state(p: dict, t: float) -> dict:
    s = {f: p.get(f) for f in KEY_FIELDS}
    s["quaternion"] = p.get("quaternion")
    keys = [k for k in (p.get("keys") or []) if isinstance(k, dict) and isinstance(k.get("t"), (int, float))]
    if not keys:
        return s
    i, j, k = between(keys, t)
    a, b = keys[i], keys[j]
    for f in KEY_FIELDS:
        if a.get(f) is not None and b.get(f) is not None:
            s[f] = lerp(a[f], b[f], k)
        elif a.get(f) is not None:
            s[f] = a[f]
    if "quaternion" in a or "quaternion" in b:
        qa, qb = a.get("quaternion"), b.get("quaternion")
        s["quaternion"] = list(q_slerp(qa, qb, k)) if qa and qb else None
    return s


def cuts(layer: dict) -> bool:
    return has_anim((layer.get("params") or {}).get("camera")) or any(
        e["kind"] == "animate" and e["params"]["property"] == "params.camera" for e in layer.get("chain") or [])


def camera_index(p: dict, count: int) -> int:
    return min(max(int(round(float(p.get("camera", 0) or 0))), 0), count - 1)


def camera(p: dict, tr: dict, t: float, aspect: float) -> dict:
    s = cam_state(p, t)
    pos = vec(s.get("position"), (0, 0, 5))
    eye = np.array(pos) + [tr.get("x") or 0, tr.get("y") or 0, tr.get("z") or 0]
    tgt = np.array(vec(s.get("target"), (0, 0, 0)))
    q = s.get("quaternion")
    if isinstance(q, list) and len(q) == 4:
        R = q_mat(np.array(q, float))
        r, u, f = R[:, 0], R[:, 1], -R[:, 2]
    else:
        f = tgt - eye
        f = f / max(np.linalg.norm(f), 1e-12)
        up = np.array(vec(s.get("up"), (0, 1, 0)))
        r = np.cross(f, up)
        if np.linalg.norm(r) < 1e-9:
            r = np.cross(f, [0, 0, 1]) if abs(f[2]) < 0.99 else np.cross(f, [1, 0, 0])
        r = r / np.linalg.norm(r)
        u = np.cross(r, f)
    if tr.get("rotation_y"):
        r, f = rot_about(r, u, tr["rotation_y"]), rot_about(f, u, tr["rotation_y"])
    if tr.get("rotation_x"):
        u, f = rot_about(u, r, tr["rotation_x"]), rot_about(f, r, tr["rotation_x"])
    roll = float(s.get("roll") or 0) + float(tr.get("rotation") or 0)
    if roll:
        r, u = rot_about(r, -f, roll), rot_about(u, -f, roll)
    fov = float(s.get("fov") or 50)
    dist = float(np.linalg.norm(tgt - eye))
    ortho = None
    if p.get("projection") == "orthographic":
        hh = float(s["ortho_height"]) / 2 if (s.get("ortho_height") or 0) > 0 else dist * math.tan(math.radians(fov) / 2)
        ortho = hh
    circle = None
    if p.get("projection") == "fisheye":
        circle = math.radians(min(float(s.get("image_circle") or 0) or fov, 360)) / 2
    m = np.eye(4)
    m[:3, 0], m[:3, 1], m[:3, 2], m[:3, 3] = r, u, -f, eye
    near = float(s.get("near") if s.get("near") is not None else 0.1)
    far = float(s.get("far") if s.get("far") is not None else 1000)
    dof = None
    if p.get("dof"):
        dof = {"focus": float(p["focus"]) if (p.get("focus") or 0) > 0 else dist,
               "aperture": float(p.get("aperture", 0.02)), "maxblur": float(p.get("max_blur", 0.01))}
    return {"matrix": m.reshape(-1).tolist(), "fov": math.radians(fov),
            "ortho": ortho, "circle": circle, "near": max(near, 1e-6), "far": max(far, near + 1e-6), "aspect": aspect, "dof": dof}


def _xyz(d, default) -> np.ndarray:
    if isinstance(d, (list, tuple)) and len(d) == 3:
        return np.array([float(x or 0) for x in d])
    if not isinstance(d, dict):
        return np.array(default, float)
    return np.array([float(d.get(k) or 0) for k in "xyz"])


def maps(p: dict) -> list[str]:
    one = p.get("env_map") or (STUDIO if p.get("env_preset") == STUDIO else None)
    return [k["src"] for k in p.get("env_maps") or []] or ([one] if one else [])


def shown_maps(p: dict, t: float) -> dict:
    i, j, k = between(p["env_maps"], t) if p.get("env_maps") else (0, 0, 0.0)
    k = min(max(float(k), 0.0), 1.0)
    return {"maps": [j if k == 1 else i, i if k == 0 else j], "blend": k % 1}


def lights(objs: list[tuple[dict, dict]], shadows: bool, t: float) -> dict:
    out, rects, a, M = [], [], np.zeros(3), np.zeros((3, 3))
    env_map = None

    def hemi(sky, ground, intensity, direction):
        nonlocal a, M
        s, g = np.array(color_lin(sky)) * intensity, np.array(color_lin(ground, "#444444")) * intensity
        n = np.linalg.norm(direction)
        d = direction / n if n > 1e-9 else np.array([0.0, 1.0, 0.0])
        a = a + (s + g) / 2
        M = M + np.outer((s - g) / 2, d)

    for p, tr in objs or [(DEFAULT_LIGHTS, {})]:
        m = place(p, tr)
        xf = lambda v: m[:3, :3] @ v + m[:3, 3]  # noqa: E731
        for L in p.get("lights") or []:
            if not isinstance(L, dict):
                continue
            kind = L.get("type") or "directional"
            pos = xf(_xyz(L.get("position"), (0, 1, 0) if kind == "hemisphere" else (0, 1.8, 1.8)))
            tgt = xf(_xyz(L.get("target"), (0, 0, 0)))
            inten = float(L["intensity"]) if L.get("intensity") is not None else 1.0
            col = L.get("color") or "#ffffff"
            path = {"caustics": bool(L.get("caustics")), "only": L.get("only")}
            if kind == "ambient":
                a = a + np.array(color_lin(col)) * inten
            elif kind == "hemisphere":
                hemi(col, L.get("ground_color") or "#444444", inten, pos)
            elif kind == "rectArea":
                rects.append({**rect(L, pos, tgt, col, inten), **path,
                              "cast_shadow": shadows and L.get("cast_shadow") is not False})
            elif kind in ("directional", "point", "spot"):
                outer = min(max(float(L.get("outer_cone_angle", 45) if L.get("outer_cone_angle") is not None else 45), 1),
                            90)
                inner = min(max(float(L.get("inner_cone_angle", 30) if L.get("inner_cone_angle") is not None else 30), 0),
                            outer)
                out.append({**path, "type": kind, "color": color_lin(col), "intensity": inten, "position": pos.tolist(),
                            "target": tgt.tolist(), "range": float(L.get("range") or 0),
                            "angle": math.radians(outer), "penumbra": 1 - inner / outer,
                            "cast_shadow": shadows and L.get("cast_shadow") is not False,
                            "shadow_area": float(L.get("shadow_area") or 10), "volume": float(L.get("volume") or 0),
                            "radius": max(float(L.get("radius") or 0), 0.0)})
        E = p.get("environment")
        if isinstance(E, dict):
            inten = float(E["intensity"]) if E.get("intensity") is not None else 1.0
            if E.get("ground_color"):
                hemi(E.get("color"), E["ground_color"], inten, xf(np.array([0.0, 1.0, 0.0])))
            else:
                a = a + np.array(color_lin(E.get("color"))) * inten
        if env_map is None and maps(p):
            env_map = {**shown_maps(p, t), "intensity": float(p.get("env_intensity", 1)),
                       "rotation": float(p.get("env_rotation", 0) or 0), "background": bool(p.get("env_background"))}
    return {"lights": out, "rects": rects, "ambient": a.tolist(), "hemi": M.reshape(-1).tolist(), "env_map": env_map}


def rect(L: dict, pos: np.ndarray, tgt: np.ndarray, col, inten: float) -> dict:
    f = tgt - pos
    f = f / max(np.linalg.norm(f), 1e-9)
    r = np.cross(f, [0, 1, 0])
    if np.linalg.norm(r) < 1e-6:
        r = np.cross(f, [0, 0, 1])
    r = r / np.linalg.norm(r)
    u = np.cross(r, f)
    w, h = float(L.get("width") or 1), float(L.get("height") or 1)
    return {"center": pos.tolist(), "ex": (r * w / 2).tolist(), "ey": (-u * h / 2).tolist(),
            "radiance": (np.array(color_lin(col)) * inten).tolist()}


def ao(p: dict) -> dict | None:
    s = min(max(float(p.get("ambient_occlusion") or 0), 0.0), 1.0)
    r = float(p.get("ao_radius", 0.25) or 0)
    return {"strength": s, "radius": r} if s > 0 and r > 0 else None


def bloom(p: dict) -> dict | None:
    s = float(p.get("bloom") or 0)
    r = float(p.get("bloom_radius", 0.04) or 0)
    return {"strength": s, "threshold": float(p.get("bloom_threshold", 1.0)), "radius": r} if s > 0 and r > 0 else None


def air(p: dict, lights_out: list) -> dict | None:
    out = {}
    if p.get("fog") and (parse_color(p["fog"]) or (1,))[-1] > 0:
        out["fog"] = {"color": color_lin(p["fog"]), "near": float(p.get("fog_near", 5)), "far": float(p.get("fog_far", 30))}
    vols = []
    for x in lights_out:
        if x["type"] != "spot" or x.get("volume", 0) <= 0:
            continue
        pos, tgt = np.array(x["position"]), np.array(x["target"])
        d = tgt - pos
        d = d / max(np.linalg.norm(d), 1e-9)
        outer = x["angle"]
        reach = x["range"] if x["range"] > 0 else 25.0
        vols.append({"position": pos.tolist(), "direction": d.tolist(), "cos_outer": math.cos(outer),
                     "cos_inner": math.cos(outer * (1 - x["penumbra"])),
                     "color": (np.array(x["color"]) * x["intensity"]).tolist(), "density": x["volume"],
                     "reach": reach, "cutoff": x["range"],
                     "radius": math.hypot(reach / 2, reach * math.tan(min(outer, 1.5)))})
    if vols:
        out["volumes"] = vols
    return out or None

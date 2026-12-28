from __future__ import annotations

import fnmatch
import json
import math
import struct
from functools import lru_cache
from pathlib import Path

import numpy as np

from ..raycast import gltf_read as R
from ..raycast.gltf_pose import sample_channel
from .scene import color_lin, finish, q_euler, q_mat, q_slerp


def _doc(path: str) -> dict:
    raw = Path(path).read_bytes()
    if raw[:4] == b"glTF":
        n = struct.unpack_from("<I", raw, 12)[0]
        return json.loads(raw[20:20 + n].decode("utf-8"))
    return json.loads(raw.decode("utf-8"))


def _mat_q(r: np.ndarray) -> np.ndarray:
    w = math.sqrt(max(0.0, 1 + r[0, 0] + r[1, 1] + r[2, 2])) / 2
    x = math.copysign(math.sqrt(max(0.0, 1 + r[0, 0] - r[1, 1] - r[2, 2])) / 2, r[2, 1] - r[1, 2])
    y = math.copysign(math.sqrt(max(0.0, 1 - r[0, 0] + r[1, 1] - r[2, 2])) / 2, r[0, 2] - r[2, 0])
    z = math.copysign(math.sqrt(max(0.0, 1 - r[0, 0] - r[1, 1] + r[2, 2])) / 2, r[1, 0] - r[0, 1])
    return np.array([x, y, z, w])


def _trs(node: dict) -> dict:
    if node.get("matrix"):
        m = np.asarray(node["matrix"], np.float64).reshape(4, 4).T
        s = np.linalg.norm(m[:3, :3], axis=0)
        return {"translation": m[:3, 3], "rotation": _mat_q(m[:3, :3] / np.maximum(s, 1e-12)), "scale": s}
    return {"translation": np.asarray(node.get("translation") or [0, 0, 0], np.float64),
            "rotation": np.asarray(node.get("rotation") or [0, 0, 0, 1], np.float64),
            "scale": np.asarray(node.get("scale") or [1, 1, 1], np.float64)}


def _local(node: dict, anim: dict | None = None) -> np.ndarray:
    if node.get("matrix") and not anim:
        return np.asarray(node["matrix"], np.float64).reshape(4, 4).T
    t = {**_trs(node), **(anim or {})}
    m = np.eye(4)
    m[:3, :3] = q_mat(t["rotation"]) @ np.diag(t["scale"])
    m[:3, 3] = t["translation"]
    return m


def _box(m: np.ndarray, lo, hi):
    c = np.array([[x, y, z, 1] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]) @ m.T
    return c[:, :3].min(0), c[:, :3].max(0)


@lru_cache(maxsize=32)
def _info(path: str, mtime: int) -> dict:
    d = _doc(path)
    nodes, meshes = d.get("nodes") or [], d.get("meshes") or []
    acc = d.get("accessors") or []
    mats = [m.get("name") or "" for m in d.get("materials") or []]
    scene = (d.get("scenes") or [{}])[d.get("scene", 0)] if d.get("scenes") else {"nodes": list(range(len(nodes)))}
    parent, world, order = {}, {}, []

    def walk(i, pw, p):
        if i in world:
            return
        world[i] = pw @ _local(nodes[i])
        parent[i] = p
        order.append(i)
        for c in nodes[i].get("children") or []:
            walk(c, world[i], i)
    for r in scene.get("nodes") or []:
        walk(r, np.eye(4), -1)
    buffers = None
    if any("mesh" in nodes[i] and "skin" in nodes[i] for i in order):
        buffers = R.load_buffers(d, R.parse_container(Path(path).read_bytes())[1], str(Path(path).parent))
    own, prims = {}, {}
    for i in order:
        if "mesh" not in nodes[i]:
            continue
        ms = R._skin_matrices(d, buffers, d["skins"][nodes[i]["skin"]], world) if "skin" in nodes[i] else [world[i]]
        lo, hi, ps = np.full(3, np.inf), np.full(3, -np.inf), []
        for p in meshes[nodes[i]["mesh"]].get("primitives") or []:
            a = acc[p["attributes"]["POSITION"]] if "POSITION" in (p.get("attributes") or {}) else {}
            ps.append(p.get("material"))
            if "min" in a and "max" in a:
                for m in ms:
                    blo, bhi = _box(m, a["min"][:3], a["max"][:3])
                    lo, hi = np.minimum(lo, blo), np.maximum(hi, bhi)
        prims[i] = ps
        if np.isfinite(lo).all():
            own[i] = (lo, hi)
    sub = {}
    for i in reversed(order):
        lo, hi = own.get(i, (np.full(3, np.inf), np.full(3, -np.inf)))
        for c in nodes[i].get("children") or []:
            if c in sub:
                lo, hi = np.minimum(lo, sub[c][0]), np.maximum(hi, sub[c][1])
        if np.isfinite(lo).all():
            sub[i] = (lo, hi)
    boxes = list(own.values())
    lo = np.min([b[0] for b in boxes], 0) if boxes else np.zeros(3)
    hi = np.max([b[1] for b in boxes], 0) if boxes else np.zeros(3)
    return {"names": [n.get("name") or "" for n in nodes], "nodes": nodes,
            "mesh_names": {i: meshes[nodes[i]["mesh"]].get("name") or "" for i in prims},
            "materials": mats, "matdefs": d.get("materials") or [], "prims": prims, "parent": parent, "order": order,
            "children": {i: list(nodes[i].get("children") or []) for i in order}, "own": own, "sub": sub,
            "world": world, "origin": {i: world[i][:3, 3] for i in order}, "bounds": (lo, hi)}


def info(path: str) -> dict:
    return _info(str(path), Path(path).stat().st_mtime_ns)


def fit_matrix(inf: dict, fit: float) -> np.ndarray:
    m = np.eye(4)
    if fit > 0:
        lo, hi = inf["bounds"]
        c, r = (lo + hi) / 2, float(np.linalg.norm(hi - lo)) / 2
        s = fit / max(2 * r, 1e-9)
        m[:3, :3] *= s
        m[:3, 3] = -c * s
    return m


def _t(v) -> np.ndarray:
    m = np.eye(4)
    m[:3, 3] = v
    return m


def _vec(v, d):
    return np.array([float(x) for x in v], np.float64) if isinstance(v, (list, tuple)) and len(v) == 3 else np.array(d)


def matches(pat: str, *names) -> bool:
    return any(n and fnmatch.fnmatchcase(n, pat) for n in names)


def _entries(parts: list) -> list:
    return [e for e in parts or [] if isinstance(e, dict) and isinstance(e.get("name"), str) and e["name"]]


def prim_entries(inf: dict, parts: list) -> dict:
    entries, names, chain = _entries(parts), inf["names"], {}
    for i in inf["order"]:
        p = inf["parent"][i]
        chain[i] = (chain[p] if p != -1 else []) + [names[i]]
    out = {}
    for i, ps in inf["prims"].items():
        for j, m in enumerate(ps):
            mname = inf["materials"][m] if m is not None and m < len(inf["materials"]) else ""
            e = {}
            for en in entries:
                if matches(en["name"], *chain[i], inf["mesh_names"].get(i, ""), mname):
                    e.update(en)
            out[f"{i}:{j}"] = (m, e)
    return out


def state(inf: dict, parts: list, explode: float, fit: np.ndarray) -> dict:
    entries = _entries(parts)
    if not entries and not explode:
        return {"rel": {}, "mat": {}}
    s = float(fit[0, 0]) or 1.0
    names, meshn = inf["names"], inf["mesh_names"]
    lo, hi = inf["bounds"]
    mid = (lo + hi) / 2

    def node_entry(i):
        out = {}
        for e in entries:
            if matches(e["name"], names[i], meshn.get(i, "")):
                out.update(e)
        return out
    rel = {}

    def visit(i, d_anc):
        e = node_entry(i)
        ex = float(explode) * float(e.get("explode", 1.0)) if explode and i in inf["own"] else 0.0
        move = any(k in e for k in ("position", "rotation", "scale"))
        d = d_anc
        if move or ex:
            c0 = sum(inf["sub"][i]) / 2 if i in inf["sub"] else inf["origin"][i]
            c = (d_anc @ np.append(inf["origin"][i] if e.get("pivot") == "origin" else c0, 1.0))[:3]
            off = _vec(e.get("position"), (0, 0, 0)) / s + (c0 - mid) * ex
            r = _vec(e.get("rotation"), (0, 0, 0))
            sc = e.get("scale", 1.0)
            a = np.eye(4)
            a[:3, :3] = q_mat(q_euler(*r)) * float(1.0 if sc is None else sc)
            d = _t(c + off) @ a @ _t(-c) @ d_anc
            w = inf["world"][i]
            rel[i] = np.linalg.inv(w) @ d @ np.linalg.inv(d_anc) @ w
        for ch in inf["children"].get(i, ()):
            visit(ch, d)
    for r in [i for i in inf["order"] if inf["parent"][i] == -1]:
        visit(r, np.eye(4))
    mat = {}
    for key, (_, e) in prim_entries(inf, entries).items():
        v = {}
        if e.get("visible") is False:
            v["vis"] = False
        if e.get("opacity") is not None:
            v["op"] = float(e["opacity"])
        for k in ("color", "tint", "emissive"):
            if e.get(k):
                v[k] = color_lin(e[k])
        for k in ("metalness", "roughness"):
            if e.get(k) is not None:
                v[k] = float(e[k])
        v.update(finish(e, False))
        for k in ("surface_strength", "surface_repeat"):
            if e.get(k) is not None:
                v[k] = float(e[k])
        if v:
            mat[key] = v
    return {"rel": {k: v.reshape(-1).tolist() for k, v in rel.items()}, "mat": mat}


@lru_cache(maxsize=8)
def _clips(path: str, mtime: int) -> list:
    d, bin_chunk = R.parse_container(Path(path).read_bytes())
    buffers = R.load_buffers(d, bin_chunk, str(Path(path).parent)) if d.get("animations") else []
    out = []
    for anim in d.get("animations") or []:
        chans, dur = [], 0.0
        for ch in anim.get("channels") or []:
            tgt = ch.get("target") or {}
            if "node" not in tgt or tgt.get("path") not in ("translation", "rotation", "scale", "weights"):
                continue
            smp = anim["samplers"][ch["sampler"]]
            times = R.to_float(*R.read_accessor(d, buffers, smp["input"])).reshape(-1).astype(np.float64)
            vals = R.to_float(*R.read_accessor(d, buffers, smp["output"])).astype(np.float64)
            if times.size:
                chans.append((tgt["node"], tgt["path"], times, vals, smp.get("interpolation", "LINEAR")))
                dur = max(dur, float(times.max()))
        out.append({"name": anim.get("name", ""), "channels": chans, "duration": dur})
    return out


def clips(path: str) -> list:
    return _clips(str(path), Path(path).stat().st_mtime_ns)


def clip_index(cl: list, name) -> int | None:
    name = str(name or "").strip()
    if not name:
        return None
    if name.isdigit() and int(name) < len(cl):
        return int(name)
    return next((i for i, c in enumerate(cl) if c["name"] == name), None)


def _mix(path: str, a, b, k: float):
    return q_slerp(a, b, k) if path == "rotation" else a + (b - a) * k


def blend(cl: list, nodes: list, picks) -> dict:
    acc: dict = {}
    for c, t, w in picks:
        if c is None or w <= 0:
            continue
        for node, path, times, vals, interp in cl[c]["channels"]:
            v = np.asarray(sample_channel(times, vals, interp, path, float(t)), np.float64)
            slot = acc.setdefault(node, {})
            if path in slot:
                v0, w0 = slot[path]
                slot[path] = (_mix(path, v0, v, w / (w0 + w)), w0 + w)
            else:
                slot[path] = (v, w)
    out = {}
    for node, slot in acc.items():
        rest = None
        for path, (v, w) in slot.items():
            if w < 1 - 1e-6 and path != "weights":
                rest = rest or _trs(nodes[node])
                v = _mix(path, v, rest[path], 1 - w)
            out.setdefault(node, {})[path] = v
    return out


def worlds(inf: dict, trs: dict | None = None, rel: dict | None = None) -> dict:
    out = {}
    for i in inf["order"]:
        p = inf["parent"][i]
        m = (out[p] if p != -1 else np.eye(4)) @ _local(inf["nodes"][i], (trs or {}).get(i))
        if rel and i in rel:
            m = m @ rel[i]
        out[i] = m
    return out


def with_boxes(inf: dict, boxes: dict) -> dict:
    found = {n: _box(inf["world"][n], *b) for n, b in boxes.items() if b}
    if not found:
        return inf
    own = {**inf["own"], **found}
    return {**inf, "own": own, "bounds": (np.min([b[0] for b in own.values()], 0), np.max([b[1] for b in own.values()], 0))}


def box_now(inf: dict, cur: dict, boxes: dict, nodes=None):
    found = [_box(cur[n], *boxes[n]) if n in boxes else _box(cur[n] @ np.linalg.inv(inf["world"][n]), *b) for n, b in inf["own"].items()
             if (nodes is None or n in nodes) and (n not in boxes or boxes[n])]
    return (np.min([b[0] for b in found], 0), np.max([b[1] for b in found], 0)) if found else None


def under(inf: dict, i: int) -> set:
    return {i}.union(*(under(inf, c) for c in inf["children"].get(i, ())))


def part_box(inf: dict, name: str, cur: dict, boxes: dict | None = None):
    for i in inf["order"]:
        if matches(name, inf["names"][i], inf["mesh_names"].get(i, "")):
            if boxes and boxes.keys() & (own := under(inf, i)):
                return box_now(inf, cur, boxes, own)
            m = cur[i] @ np.linalg.inv(inf["world"][i])
            if i in inf["sub"]:
                return _box(m, *inf["sub"][i])
            o = cur[i][:3, 3]
            return o, o
    return None


from __future__ import annotations

import hashlib
import io
import json
import math
import struct
from pathlib import Path

import numpy as np
from PIL import Image

from . import modelcache
from .render.native.raycast import api

SIZE = 512
VERSION = 3
GRAIN = 90


def _field(rng, size: int, power: float, aspect: float = 1.0) -> np.ndarray:
    f = np.fft.fftfreq(size)
    fy, fx = np.meshgrid(f, f / aspect, indexing="ij")
    r = np.sqrt(fx * fx + fy * fy)
    r[0, 0] = 1.0
    spec = np.fft.fft2(rng.standard_normal((size, size))) / r ** power
    spec[0, 0] = 0
    h = np.real(np.fft.ifft2(spec))
    return (h - h.min()) / max(float(h.max() - h.min()), 1e-12)


def _scratches(rng, size: int, n: int) -> np.ndarray:
    out = np.zeros((size, size), np.float32)
    for _ in range(n):
        x, y = rng.uniform(0, size, 2)
        a = rng.uniform(-0.5, 0.5) + (0 if rng.random() < 0.7 else math.pi / 2)
        length = rng.uniform(0.05, 0.4) * size
        depth = rng.uniform(0.3, 1.0)
        for s in np.arange(0, length, 0.5):
            px, py = int(x + s * math.cos(a)) % size, int(y + s * math.sin(a)) % size
            out[py, px] = max(out[py, px], depth)
    return out


def heights(kind: str, size: int = SIZE) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng({"brushed": 11, "scratched": 12, "concrete": 13, "noise": 14}[kind])
    if kind == "brushed":
        h = _field(rng, size, 1.2, aspect=40.0)
        return h, (h - 0.5) * 2
    if kind == "scratched":
        base = _field(rng, size, 1.6)
        s = _scratches(rng, size, 220)
        return np.clip(base * 0.25 - s * 0.75 + 0.75, 0, 1), np.clip((base - 0.5) * 1.2 - s * 1.5, -1, 1)
    if kind == "concrete":
        coarse = _field(rng, size, 1.8)
        fine = _field(rng, size, 0.6)
        pits = (_field(rng, size, 0.9) > 0.8).astype(np.float32)
        h = np.clip(coarse * 0.5 + fine * 0.5 - pits * 0.35, 0, 1)
        return h, np.clip((fine - 0.5) * 1.5 + pits, -1, 1)
    h = _field(rng, size, 1.4)
    return h, (h - 0.5) * 2


def maps(kind: str, strength: float, size: int = SIZE) -> tuple[np.ndarray, np.ndarray]:
    h, rv = heights(kind, size)
    k = 6.0 * strength
    dx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * 0.5 * k
    dy = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * 0.5 * k
    n = np.stack([-dx, dy, np.ones_like(h)], -1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    normal = np.clip((n * 0.5 + 0.5) * 255 + 0.5, 0, 255).astype(np.uint8)
    r = np.clip(0.75 + rv * 0.25 * min(strength, 2.0), 0.05, 1.0)
    rough = np.zeros((size, size, 3), np.uint8)
    rough[..., 1] = np.clip(r * 255 + 0.5, 0, 255).astype(np.uint8)
    rough[..., 2] = 255
    return rough, normal


def _noise3(p: np.ndarray, seed: int) -> np.ndarray:
    table = np.random.default_rng(seed).random(4096).astype(np.float32)
    i = np.floor(p).astype(np.int64)
    f = (p - i).astype(np.float32)
    u = f * f * (3 - 2 * f)
    out = np.zeros(len(p), np.float32)
    for dx in (0, 1):
        for dy in (0, 1):
            for dz in (0, 1):
                v = table[((i[:, 0] + dx) * 1619 + (i[:, 1] + dy) * 31337 + (i[:, 2] + dz) * 6971) & 4095]
                w = (u[:, 0] if dx else 1 - u[:, 0]) * (u[:, 1] if dy else 1 - u[:, 1]) * (u[:, 2] if dz else 1 - u[:, 2])
                out += v * w
    return out


def _fbm(p: np.ndarray, octaves: int, seed: int) -> np.ndarray:
    out, amp, total = np.zeros(len(p), np.float32), 1.0, 0.0
    for o in range(octaves):
        out += amp * _noise3(p * 2.0 ** o, seed + o)
        total += amp
        amp *= 0.5
    return out / total


def stone_colour(kind: str, q: np.ndarray, strength: float) -> np.ndarray:
    warp = _fbm(q * 3.0, 5, 21)
    vein = (1 - np.abs(np.sin(math.pi * (q @ np.array([0.62, 0.35, 0.7], np.float32) * 6.0 + warp * 5.0)))) ** 3
    fine = (1 - np.abs(np.sin(math.pi * (q @ np.array([-0.3, 0.8, 0.5], np.float32) * 15.0 + warp * 8.0)))) ** 8
    mottle = _fbm(q * 12.0, 4, 37) - 0.5
    s = min(strength, 2.0)
    if kind == "marble":
        c = 1 - s * (0.5 * vein + 0.3 * fine) + 0.25 * s * mottle
        rgb = np.stack([c - 0.04 * s * vein, c - 0.02 * s * vein, c], -1)
    else:
        c = 0.62 + 0.5 * s * mottle + s * (0.35 * vein + 0.12 * fine)
        rgb = np.stack([c, c, c], -1)
    return np.clip(rgb, 0, 1).astype(np.float32)


def split(att: dict[str, np.ndarray], idx: np.ndarray, longest: float) -> tuple[dict[str, np.ndarray], np.ndarray]:
    while True:
        p = att["POSITION"]
        cut = np.linalg.norm(p[idx] - p[np.roll(idx, -1, 1)], axis=-1) > longest
        if not cut.any():
            return att, idx
        n = len(p)
        edge = np.sort(np.stack([idx, np.roll(idx, -1, 1)], -1), -1)[cut]
        edge, at = np.unique(edge[:, 0] * n + edge[:, 1], return_inverse=True)
        mid = np.full(idx.shape, -1, np.int64)
        mid[cut] = n + at.reshape(-1)
        att = {k: np.concatenate([a, (a[edge // n] + a[edge % n]) / 2]) for k, a in att.items()}
        count = cut.sum(1)
        turn = np.where(count == 1, cut.argmax(1), np.where(count == 2, (cut.argmin(1) + 1) % 3, 0))
        order = (np.arange(3) + turn[:, None]) % 3
        (a, b, c), (ab, bc, ca) = np.take_along_axis(idx, order, 1).T, np.take_along_axis(mid, order, 1).T
        parts = [idx[count == 0]]
        for k, tris in ((1, ((a, ab, c), (ab, b, c))), (2, ((ab, b, bc), (a, ab, bc), (a, bc, c))),
                        (3, ((a, ab, ca), (ab, b, bc), (ca, bc, c), (ab, bc, ca)))):
            parts += [np.stack(t, 1)[count == k] for t in tris]
        idx = np.concatenate(parts)


def model(src: Path, kind: str, strength: float, folder: Path, owner=None) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    tag = hashlib.sha1(f"{src.resolve()}|{src.stat().st_mtime_ns}".encode()).hexdigest()[:12]
    out = folder / f"c2v-model-{src.stem}-{tag}-{kind}-{round(strength, 3)}-v{VERSION}.glb"
    if modelcache.hold((out,), owner):
        return out
    if src.suffix.lower() != ".glb":
        raise ValueError(f"surface {kind!r} needs a GLB model; {src.name} is {src.suffix} (convert it with "
                         "tools/blender_to_glb.py)")
    A = api()
    gltf, bin_chunk = A.parse_container(src.read_bytes())
    if len(gltf.get("buffers", [])) != 1 or "uri" in gltf["buffers"][0]:
        raise ValueError(f"surface {kind!r}: {src.name} must keep its data in the GLB")
    buffers = A.load_buffers(gltf, bin_chunk, str(src.parent))
    data = bytearray(buffers[0])
    prims = [pr for m in gltf.get("meshes", []) for pr in m.get("primitives", [])]
    pos = {pr["attributes"]["POSITION"] for pr in prims}
    arrays = {i: A.to_float(*A.read_accessor(gltf, buffers, i))[:, :3] for i in pos}
    lo = np.min([a.min(0) for a in arrays.values()], 0)
    hi = np.max([a.max(0) for a in arrays.values()], 0)
    size = float(np.max(hi - lo)) or 1.0

    def add(arr: np.ndarray, kind_: str, comp: int, target=None) -> int:
        data.extend(b"\0" * (-len(data) % 4))
        view = {"buffer": 0, "byteOffset": len(data), "byteLength": arr.nbytes}
        if target:
            view["target"] = target
        data.extend(arr.tobytes())
        gltf.setdefault("bufferViews", []).append(view)
        acc = {"bufferView": len(gltf["bufferViews"]) - 1, "componentType": comp, "count": len(arr), "type": kind_}
        gltf.setdefault("accessors", []).append(acc)
        return len(gltf["accessors"]) - 1

    rough, _ = maps("noise", strength)
    png = io.BytesIO()
    Image.fromarray(rough).save(png, "PNG")
    data.extend(b"\0" * (-len(data) % 4))
    gltf.setdefault("bufferViews", []).append({"buffer": 0, "byteOffset": len(data), "byteLength": len(png.getvalue())})
    data.extend(png.getvalue())
    gltf.setdefault("images", []).append({"bufferView": len(gltf["bufferViews"]) - 1, "mimeType": "image/png"})
    gltf.setdefault("samplers", []).append({"wrapS": 10497, "wrapT": 10497})
    gltf.setdefault("textures", []).append({"source": len(gltf["images"]) - 1, "sampler": len(gltf["samplers"]) - 1})
    tex = len(gltf["textures"]) - 1
    made = {}
    for pr in prims:
        a = pr["attributes"]
        if pr.get("mode", 4) == 4 and "JOINTS_0" not in a and not pr.get("targets"):
            att = {k: A.to_float(*A.read_accessor(gltf, buffers, i)).astype(np.float32) for k, i in a.items()}
            idx = A.read_accessor(gltf, buffers, pr["indices"])[0] if "indices" in pr else np.arange(len(att["POSITION"]))
            used, idx = np.unique(np.asarray(idx, np.int64), return_inverse=True)
            idx = idx.reshape(-1, 3)
            att, fine = split({k: v[used] for k, v in att.items()}, idx, size / GRAIN)
            if len(fine) > len(idx):
                if "NORMAL" in att:
                    att["NORMAL"] /= np.maximum(np.linalg.norm(att["NORMAL"], axis=1, keepdims=True), 1e-12)
                a.update({k: add(np.ascontiguousarray(v), "SCALAR" if v.shape[1] == 1 else f"VEC{v.shape[1]}", 5126, 34962) for k, v in att.items()})
                gltf["accessors"][a["POSITION"]].update(min=att["POSITION"].min(0).tolist(), max=att["POSITION"].max(0).tolist())
                pr["indices"] = add(fine.astype(np.uint32).reshape(-1), "SCALAR", 5125, 34963)
                arrays[a["POSITION"]] = att["POSITION"]
                buffers = [bytes(data)]
        i = a["POSITION"]
        if i not in made:
            q = (arrays[i] - (lo + hi) / 2) / size
            rgb = stone_colour(kind, q, strength)
            if "COLOR_0" in a:
                rgb *= A.to_float(*A.read_accessor(gltf, buffers, a["COLOR_0"]))[:, :3]
            ax = np.argmax(np.abs(A.to_float(*A.read_accessor(gltf, buffers, a["NORMAL"]))), 1) if "NORMAL" in a else \
                np.full(len(q), 1)
            uv = np.where(ax[:, None] == 0, q[:, [2, 1]], np.where(ax[:, None] == 1, q[:, [0, 2]], q[:, [0, 1]])) * 3.0
            made[i] = (add(np.ascontiguousarray(rgb), "VEC3", 5126, 34962),
                       add(np.ascontiguousarray(uv.astype(np.float32)), "VEC2", 5126, 34962))
        a["COLOR_0"], a["TEXCOORD_0"] = made[i]
        if pr.get("material") is None:
            gltf.setdefault("materials", []).append({"pbrMetallicRoughness": {}})
            pr["material"] = len(gltf["materials"]) - 1
    for m in {pr["material"] for pr in prims}:
        pbr = gltf["materials"][m].setdefault("pbrMetallicRoughness", {})
        pbr.setdefault("metallicRoughnessTexture", {"index": tex})
    gltf["buffers"][0]["byteLength"] = len(data)
    data.extend(b"\0" * (-len(data) % 4))
    js = json.dumps(gltf, separators=(",", ":")).encode()
    js += b" " * (-len(js) % 4)
    blob = struct.pack("<4sII", b"glTF", 2, 28 + len(js) + len(data)) + struct.pack("<I4s", len(js), b"JSON") + js + \
        struct.pack("<I4s", len(data), b"BIN\0") + bytes(data)
    tmp = out.with_suffix(".tmp")
    tmp.write_bytes(blob)
    tmp.replace(out)
    modelcache.trim(folder)
    return out


def ensure(kind: str, strength: float, folder: Path) -> dict[str, Path]:
    folder.mkdir(parents=True, exist_ok=True)
    stem = f"c2v-surface-{kind}-{round(strength, 3)}-v{VERSION}"
    out = {"roughness_map": folder / f"{stem}-rough.png", "normal_map": folder / f"{stem}-normal.png"}
    if not all(p.is_file() for p in out.values()):
        rough, normal = maps(kind, strength)
        Image.fromarray(rough).save(out["roughness_map"])
        Image.fromarray(normal).save(out["normal_map"])
    return out

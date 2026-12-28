from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image

from tests.fixtures_3d import Glb

ASSETS = Path(__file__).resolve().parents[1] / "examples" / "media"


def studio_env(path: Path, w: int = 2048, h: int = 1024) -> Path:
    v, u = np.mgrid[0:h, 0:w] / np.array([h, w], float)[:, None, None]
    lon, lat = (u - 0.5) * 2 * np.pi, (0.5 - v) * np.pi
    img = np.zeros((h, w, 3))
    sky = np.where(lat > 0, 1.6 - 0.9 * np.clip(lat / 1.2, 0, 1), 0.02 + 0.03 * np.exp(lat * 3))
    img += sky[..., None] * np.array([0.92, 0.96, 1.0])
    img += np.exp(-((lat - 0.04) / 0.02) ** 2)[..., None] * np.array([5.0, 5.0, 5.0])
    img += np.exp(-((lat - 1.15) / 0.22) ** 2)[..., None] * np.array([4.0, 4.0, 4.0])
    img *= (0.35 + 0.65 * (0.5 + 0.5 * np.cos(3 * lon)) ** 4)[..., None] * (lat > 0)[..., None] + (lat <= 0)[..., None]
    for c, col in ((-1.4, (3.2, 3.0, 2.8)), (1.5, (2.6, 2.9, 3.4))):
        strip = np.exp(-((lon - c) / 0.08) ** 2) * np.exp(-((lat - 0.25) / 0.45) ** 2)
        img += strip[..., None] * np.array(col)
    img += np.exp(-((lon - 0.2) / 0.6) ** 2 - ((lat - 0.05) / 0.12) ** 2)[..., None] * np.array([0.9, 0.55, 0.3])
    img += np.exp(-((lon + 2.6) / 0.5) ** 2 - ((lat - 0.1) / 0.15) ** 2)[..., None] * np.array([0.3, 0.5, 0.9])
    img = img / (1 + img)
    Image.fromarray((np.clip(img, 0, 1) ** (1 / 2.2) * 255).astype(np.uint8)).save(path)
    return path


def tube(points: np.ndarray, r: float, sides: int = 16, closed: bool = False):
    n = len(points)
    tang = np.gradient(points, axis=0) if not closed else np.roll(points, -1, 0) - np.roll(points, 1, 0)
    tang /= np.linalg.norm(tang, axis=1, keepdims=True)
    ref = np.array([0.0, 0.0, 1.0])
    pos, nrm = [], []
    for i in range(n):
        t = tang[i]
        a = ref if abs(t @ ref) < 0.9 else np.array([0.0, 1.0, 0.0])
        nn = np.cross(t, a)
        nn /= np.linalg.norm(nn)
        b = np.cross(t, nn)
        for k in range(sides):
            th = 2 * np.pi * k / sides
            d = np.cos(th) * nn + np.sin(th) * b
            pos.append(points[i] + r * d)
            nrm.append(d)
    idx = []
    rings = n if closed else n - 1
    for i in range(rings):
        j = (i + 1) % n
        for k in range(sides):
            k2 = (k + 1) % sides
            a, b2, c, d = i * sides + k, j * sides + k, j * sides + k2, i * sides + k2
            idx += [a, b2, c, a, c, d]
    return np.array(pos, np.float32), np.array(nrm, np.float32), np.array(idx, np.uint32)


def rim(cx: float, w: float, h: float, z: float = 0.0, n: int = 96) -> np.ndarray:
    th = np.linspace(0, 2 * np.pi, n, endpoint=False)
    c, s = np.cos(th), np.sin(th)
    x = cx + w / 2 * np.sign(c) * np.abs(c) ** 0.55
    y = h / 2 * np.sign(s) * np.abs(s) ** 0.75
    return np.stack([x, y, np.full(n, z) - 0.04 * np.abs(cx) * (x - cx) * np.sign(cx)], -1)


def lens(cx: float, w: float, h: float, z: float = 0.0, n: int = 96):
    pts = rim(cx, w * 0.97, h * 0.95, z, n)
    pos = np.vstack([[[cx, 0.0, z]], pts]).astype(np.float32)
    idx = []
    for i in range(n):
        idx += [0, 1 + i, 1 + (i + 1) % n]
    front = np.array(idx, np.uint32).reshape(-1, 3)
    both = np.vstack([front, front[:, ::-1]]).reshape(-1)
    nrm = np.tile([0.0, 0.0, 1.0], (len(pos), 1)).astype(np.float32)
    return pos, nrm, both.astype(np.uint32)


def sunglasses_glb(path: Path) -> Path:
    g = Glb()
    meshes = []
    for cx in (-0.36, 0.36):
        meshes.append((tube(rim(cx, 0.6, 0.42), 0.032, closed=True), 0))
        meshes.append((lens(cx, 0.6, 0.42, -0.004), 1))
    bridge = np.array([[-0.08 + 0.16 * t, 0.12 + 0.04 * np.sin(np.pi * t), 0.0] for t in np.linspace(0, 1, 24)])
    meshes.append((tube(bridge, 0.022), 0))
    for s in (-1, 1):
        temple = [[s * 0.66, 0.1, -0.02]]
        temple += [[s * (0.67 + 0.02 * t), 0.1 - 0.02 * t, -0.08 - 1.05 * t] for t in np.linspace(0.05, 1, 30)]
        temple += [[s * 0.69, 0.08 - 0.25 * t ** 1.4, -1.13 - 0.18 * t] for t in np.linspace(0.05, 1, 12)]
        meshes.append((tube(np.array(temple), 0.024), 0))
    mats = [{"pbrMetallicRoughness": {"baseColorFactor": [0.8, 0.8, 0.8, 1], "metallicFactor": 0.0,
                                      "roughnessFactor": 0.18}},
            {"pbrMetallicRoughness": {"baseColorFactor": [0.75, 0.62, 0.66, 0.62], "metallicFactor": 0.1,
                                      "roughnessFactor": 0.05}, "doubleSided": True, "alphaMode": "BLEND"}]
    g.doc["materials"] = mats
    nodes = []
    for k, ((pos, nrm, idx), m) in enumerate(meshes):
        attrs = {"POSITION": g.acc(pos, "VEC3", 34962, True), "NORMAL": g.acc(nrm, "VEC3", 34962)}
        g.doc["meshes"].append({"primitives": [{"attributes": attrs, "indices": g.acc(idx, "SCALAR", 34963),
                                                "material": m}]})
        g.doc["nodes"].append({"mesh": k})
        nodes.append(k)
    g.doc["scenes"][0]["nodes"] = nodes
    return g.write(path)


def wing(path: Path, inner: tuple, outer: tuple, edge: tuple, size: int = 768) -> Path:
    from PIL import ImageDraw, ImageFilter
    s = size
    shape = Image.new("L", (s, s), 0)
    d = ImageDraw.Draw(shape)
    fore = [(0.0, 0.47), (0.08, 0.3), (0.3, 0.1), (0.62, 0.02), (0.9, 0.04), (0.97, 0.13), (0.9, 0.3), (0.72, 0.42),
            (0.42, 0.5), (0.05, 0.52)]
    hind = [(0.0, 0.53), (0.25, 0.5), (0.55, 0.55), (0.72, 0.68), (0.7, 0.85), (0.55, 0.97), (0.32, 0.95),
            (0.12, 0.8), (0.02, 0.62)]
    for poly in (fore, hind):
        p = np.array(poly)
        for _ in range(4):
            q = np.roll(p, -1, 0)
            p = np.stack([0.75 * p + 0.25 * q, 0.25 * p + 0.75 * q], 1).reshape(-1, 2)
        d.polygon([(x * s, y * s) for x, y in p], fill=255)
    shape = shape.filter(ImageFilter.GaussianBlur(s / 300))
    y, x = np.mgrid[0:s, 0:s] / s
    r = np.clip(np.hypot(x, (y - 0.5) * 1.1) / 0.85, 0, 1)[..., None]
    col = np.array(inner) * (1 - r) + np.array(outer) * r
    mask = np.asarray(shape, float) / 255
    border = np.asarray(Image.fromarray((mask * 255).astype(np.uint8)).filter(ImageFilter.MinFilter(int(s / 40) | 1)),
                        float) / 255
    rim_ = np.clip(mask - border, 0, 1)[..., None]
    col = col * (1 - rim_) + np.array(edge) * rim_
    rng = np.random.default_rng(3)
    img = Image.fromarray(np.clip(col * 255, 0, 255).astype(np.uint8))
    dd = ImageDraw.Draw(img)
    for _ in range(14):
        a = rng.uniform(-1.4, 1.2)
        px, py = 0.02 + 0.8 * np.cos(a) * rng.uniform(0.9, 1.0), 0.5 + 0.48 * np.sin(a) * rng.uniform(0.85, 1.0)
        if mask[min(int(py * s), s - 1), min(int(px * s), s - 1)] > 0.5:
            rr = rng.uniform(0.006, 0.013) * s
            dd.ellipse((px * s - rr, py * s - rr, px * s + rr, py * s + rr), fill=(255, 255, 255))
    for k in range(6):
        a = -1.2 + 0.45 * k
        dd.line([(0, s * 0.5), (s * 0.9 * np.cos(a), s * (0.5 + 0.45 * np.sin(a)))], fill=tuple(int(c * 255 * 0.7)
                for c in edge), width=max(1, s // 300))
    rgba = np.dstack([np.asarray(img), (mask * 255).astype(np.uint8)])
    Image.fromarray(rgba, "RGBA").save(path)
    return path


def write_bench_media_e(folder: Path = ASSETS) -> list[Path]:
    folder.mkdir(parents=True, exist_ok=True)
    return [studio_env(folder / "c2v_studio.png"), sunglasses_glb(folder / "c2v_glasses.glb"),
            wing(folder / "c2v_wing_blue.png", (0.25, 0.65, 1.0), (0.03, 0.2, 0.75), (0.02, 0.03, 0.08)),
            wing(folder / "c2v_wing_pale.png", (0.97, 0.97, 1.0), (0.78, 0.82, 0.95), (0.45, 0.47, 0.55))]


if __name__ == "__main__":
    for p in write_bench_media_e():
        print(p, p.stat().st_size)

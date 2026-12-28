from __future__ import annotations

import json
import math
import struct
from pathlib import Path

import numpy as np

FLOAT, UINT = 5126, 5125


def box(w=1.0, h=1.0, d=1.0):
    pos, nrm, idx = [], [], []
    for axis in range(3):
        for sign in (1, -1):
            n = [0, 0, 0]
            n[axis] = sign
            u, v = [(1, 2), (2, 0), (0, 1)][axis]
            base = len(pos)
            for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                p = [0.0, 0.0, 0.0]
                p[axis] = sign * 0.5
                p[u], p[v] = a * 0.5 * sign, b * 0.5
                pos.append(p)
                nrm.append(n)
            idx += [base, base + 1, base + 2, base, base + 2, base + 3]
    pos = np.array(pos, np.float32) * np.array([w, h, d], np.float32)
    return pos, np.array(nrm, np.float32), np.array(idx, np.uint32)


def sphere(segments=32, rings=16, radius=0.5):
    th = np.linspace(0, np.pi, rings + 1)
    ph = np.linspace(0, 2 * np.pi, segments + 1)
    t, p = np.meshgrid(th, ph, indexing="ij")
    n = np.stack([np.sin(t) * np.sin(p), np.cos(t), np.sin(t) * np.cos(p)], -1).reshape(-1, 3).astype(np.float32)
    i = np.arange((rings + 1) * (segments + 1)).reshape(rings + 1, segments + 1)
    a, b, c, d = i[:-1, :-1], i[1:, :-1], i[1:, 1:], i[:-1, 1:]
    idx = np.concatenate([np.stack([a, b, c], -1).reshape(-1, 3), np.stack([a, c, d], -1).reshape(-1, 3)]).ravel()
    return n * radius, n, idx.astype(np.uint32)


def gltf_doc(meshes: list[dict], clips: list[dict] | None = None) -> tuple[dict, bytes]:
    blob = bytearray()
    views, accs = [], []

    def add(arr: np.ndarray, kind: str, target: int | None = None, minmax: bool = False) -> int:
        while len(blob) % 4:
            blob.append(0)
        data = np.ascontiguousarray(arr).tobytes()
        views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": len(data), **({"target": target} if target else {})})
        blob.extend(data)
        acc = {"bufferView": len(views) - 1, "componentType": UINT if arr.dtype == np.uint32 else FLOAT,
               "count": int(arr.shape[0]), "type": kind}
        if minmax:
            acc["min"] = [float(x) for x in np.atleast_1d(arr.min(0))]
            acc["max"] = [float(x) for x in np.atleast_1d(arr.max(0))]
        accs.append(acc)
        return len(accs) - 1

    nodes, gmeshes, mats = [], [], []
    for i, m in enumerate(meshes):
        p = add(m["pos"].astype(np.float32), "VEC3", 34962, True)
        n = add(m["nrm"].astype(np.float32), "VEC3", 34962)
        x = add(m["idx"].astype(np.uint32), "SCALAR", 34963)
        mats.append({"pbrMetallicRoughness": {"baseColorFactor": list(m.get("color", (0.8, 0.8, 0.8, 1))),
                                              "metallicFactor": m.get("metallic", 0.0),
                                              "roughnessFactor": m.get("roughness", 0.6)},
                     **({"alphaMode": m["alphaMode"]} if "alphaMode" in m else {})})
        gmeshes.append({"primitives": [{"attributes": {"POSITION": p, "NORMAL": n}, "indices": x, "material": i}]})
        node = {"mesh": i, "name": m.get("name", f"mesh{i}")}
        if "translation" in m:
            node["translation"] = list(m["translation"])
        nodes.append(node)
    anims = []
    for c in clips or []:
        ti = add(np.asarray(c["times"], np.float32), "SCALAR", None, True)
        vals = np.asarray(c["values"], np.float32)
        vi = add(vals, "VEC4" if vals.shape[1] == 4 else "VEC3")
        anims.append({"name": c["name"], "samplers": [{"input": ti, "output": vi, "interpolation": "LINEAR"}],
                      "channels": [{"sampler": 0, "target": {"node": c["node"], "path": c["path"]}}]})
    doc = {"asset": {"version": "2.0", "generator": "code2video tests"}, "scene": 0,
           "scenes": [{"nodes": list(range(len(nodes)))}], "nodes": nodes, "meshes": gmeshes, "materials": mats,
           "accessors": accs, "bufferViews": views, "buffers": [{"byteLength": len(blob)}]}
    if anims:
        doc["animations"] = anims
    while len(blob) % 4:
        blob.append(0)
    doc["buffers"][0]["byteLength"] = len(blob)
    return doc, bytes(blob)


def write_glb(path: Path, meshes: list[dict], clips: list[dict] | None = None) -> Path:
    doc, blob = gltf_doc(meshes, clips)
    js = json.dumps(doc, separators=(",", ":")).encode()
    js += b" " * (-len(js) % 4)
    out = struct.pack("<III", 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(blob))
    out += struct.pack("<II", len(js), 0x4E4F534A) + js + struct.pack("<II", len(blob), 0x004E4942) + blob
    Path(path).write_bytes(out)
    return Path(path)


def write_gltf(path: Path, meshes: list[dict], clips: list[dict] | None = None) -> Path:
    path = Path(path)
    doc, blob = gltf_doc(meshes, clips)
    doc["buffers"][0]["uri"] = path.stem + ".bin"
    path.with_suffix(".bin").write_bytes(blob)
    path.write_text(json.dumps(doc), encoding="utf-8")
    return path


def quat_y(deg: float) -> list[float]:
    a = math.radians(deg) / 2
    return [0.0, math.sin(a), 0.0, math.cos(a)]


def spin_clip(name="spin", node=0, seconds=2.0, steps=8):
    times = [seconds * i / steps for i in range(steps + 1)]
    return {"name": name, "node": node, "path": "rotation", "times": times,
            "values": [quat_y(360 * i / steps) for i in range(steps + 1)]}


def pointer(color=(0.9, 0.2, 0.2, 1)):
    bp, bn, bi = box(1.6, 0.25, 0.25)
    cp, cn, ci = box(0.5, 0.5, 0.5)
    cp = cp + np.array([0.8, 0, 0], np.float32)
    return {"pos": np.concatenate([bp, cp]), "nrm": np.concatenate([bn, cn]),
            "idx": np.concatenate([bi, ci + len(bp)]), "color": color, "roughness": 0.5}


def animated_glb(path: Path) -> Path:
    lift = {"name": "lift", "node": 0, "path": "translation", "times": [0.0, 1.0], "values": [[0, 0, 0], [0, 1, 0]]}
    return write_glb(path, [{**pointer(), "name": "arm"}], [spin_clip(), lift])


def cylinder(segments=48, radius=0.5, height=1.0):
    a = np.linspace(0, 2 * np.pi, segments + 1)
    ring = np.stack([np.sin(a), np.zeros_like(a), np.cos(a)], -1).astype(np.float32)
    pos = np.concatenate([ring * radius + [0, -height / 2, 0], ring * radius + [0, height / 2, 0]]).astype(np.float32)
    nrm = np.concatenate([ring, ring])
    n = segments + 1
    i = np.arange(segments)
    side = np.stack([i, i + 1, i + n + 1, i, i + n + 1, i + n], -1).ravel()
    cap_c = len(pos)
    pos = np.concatenate([pos, [[0, height / 2, 0]], ring * radius + [0, height / 2, 0]]).astype(np.float32)
    nrm = np.concatenate([nrm, [[0, 1, 0]], np.tile([[0, 1, 0]], (n, 1))]).astype(np.float32)
    cap = np.stack([np.full(segments, cap_c), cap_c + 1 + i, cap_c + 2 + i], -1).ravel()
    return pos, nrm, np.concatenate([side, cap]).astype(np.uint32)


def product_glb(path: Path) -> Path:
    body = cylinder(64, 0.5, 1.4)
    shoulder = sphere(64, 32, 0.5)
    neck = cylinder(48, 0.16, 0.5)
    cap = cylinder(48, 0.19, 0.22)
    shift = lambda m, y: (m[0] + np.array([0, y, 0], np.float32), m[1], m[2])  # noqa: E731
    parts = [(body, 0.0, (0.05, 0.35, 0.55, 1), 0.1, 0.25), (shoulder, 0.7, (0.05, 0.35, 0.55, 1), 0.1, 0.25),
             (shift(neck, 0), 1.3, (0.9, 0.9, 0.92, 1), 0.0, 0.4), (cap, 1.6, (0.95, 0.75, 0.3, 1), 1.0, 0.25)]
    meshes = [{"pos": shift(m, y)[0], "nrm": m[1], "idx": m[2], "color": c, "metallic": me, "roughness": ro}
              for m, y, c, me, ro in parts]
    return write_glb(path, meshes)


def dense_glb(path: Path, triangles: int = 1_000_000) -> Path:
    seg = int(math.sqrt(triangles / 2) * 1.414)
    rings = max(2, triangles // (2 * seg))
    pos, nrm, idx = sphere(seg, rings, 1.0)
    bump = 1 + 0.03 * np.sin(pos[:, 0:1] * 40) * np.sin(pos[:, 1:2] * 40)
    return write_glb(path, [{"pos": pos * bump, "nrm": nrm, "idx": idx, "color": (0.7, 0.75, 0.8, 1),
                             "metallic": 0.6, "roughness": 0.35}])


def write_obj(path: Path) -> Path:
    pos, _, idx = box(1, 1, 1)
    lines = [f"v {x:.4f} {y:.4f} {z:.4f}" for x, y, z in pos]
    lines += [f"f {a + 1} {b + 1} {c + 1}" for a, b, c in idx.reshape(-1, 3)]
    Path(path).write_text("\n".join(lines) + "\n", encoding="ascii")
    return Path(path)


def write_fbx(path: Path) -> Path:
    v = [(x, y, z) for x in (-0.5, 0.5) for y in (-0.5, 0.5) for z in (-0.5, 0.5)]
    quads = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    verts = ",".join(f"{c}" for p in v for c in p)
    idx = ",".join(f"{a},{b},{c},{-d - 1}" for a, b, c, d in quads)
    text = f"""; FBX 7.3.0 project file
FBXHeaderExtension:  {{
\tFBXHeaderVersion: 1003
\tFBXVersion: 7300
}}
Objects:  {{
\tGeometry: 100, "Geometry::cube", "Mesh" {{
\t\tVertices: *{len(v) * 3} {{
\t\t\ta: {verts}
\t\t}}
\t\tPolygonVertexIndex: *{len(quads) * 4} {{
\t\t\ta: {idx}
\t\t}}
\t\tGeometryVersion: 124
\t}}
\tModel: 200, "Model::cube", "Mesh" {{
\t\tVersion: 232
\t\tProperties70:  {{
\t\t}}
\t}}
}}
Connections:  {{
\tC: "OO",100,200
\tC: "OO",200,0
}}
"""
    Path(path).write_text(text, encoding="ascii")
    return Path(path)


def write_stl(path: Path) -> Path:
    pos, nrm, idx = box(1, 1, 1)
    out = ["solid box"]
    for tri in idx.reshape(-1, 3):
        n = nrm[tri[0]]
        out.append(f" facet normal {n[0]} {n[1]} {n[2]}\n  outer loop")
        out += [f"   vertex {pos[i][0]} {pos[i][1]} {pos[i][2]}" for i in tri]
        out.append("  endloop\n endfacet")
    out.append("endsolid box")
    Path(path).write_text("\n".join(out) + "\n", encoding="ascii")
    return Path(path)


def write_ply(path: Path, rgb=(30, 200, 90)) -> Path:
    pos, nrm, idx = box(1, 1, 1)
    head = ["ply", "format ascii 1.0", f"element vertex {len(pos)}", "property float x", "property float y",
            "property float z", "property float nx", "property float ny", "property float nz", "property uchar red",
            "property uchar green", "property uchar blue", f"element face {len(idx) // 3}",
            "property list uchar int vertex_indices", "end_header"]
    body = [f"{p[0]} {p[1]} {p[2]} {n[0]} {n[1]} {n[2]} {rgb[0]} {rgb[1]} {rgb[2]}" for p, n in zip(pos, nrm)]
    body += [f"3 {a} {b} {c}" for a, b, c in idx.reshape(-1, 3)]
    Path(path).write_text("\n".join(head + body) + "\n", encoding="ascii")
    return Path(path)


def card(path: Path, rgb=(40, 120, 220), letter="B", w=320, h=200) -> Path:
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (w, h), rgb)
    d = ImageDraw.Draw(im)
    d.rectangle([6, 6, w - 7, h - 7], outline=(255, 255, 255), width=6)
    d.rectangle([w // 2 - 30, h // 2 - 50, w // 2 + 30, h // 2 + 50], fill=(255, 255, 255))
    d.rectangle([w // 2 - 12, h // 2 - 30, w // 2 + 12, h // 2 + 30], fill=rgb)
    im.save(path)
    return Path(path)


def equirect(path: Path, w=256, h=128) -> Path:
    from PIL import Image
    y = np.linspace(0, 1, h)[:, None, None]
    img = np.where(y < 0.5, np.array([255, 190, 120]) * (1 - y) + np.array([120, 160, 255]) * y,
                   np.array([20, 30, 60])) * np.ones((1, w, 1))
    img[int(h * 0.2):int(h * 0.3), int(w * 0.45):int(w * 0.55)] = 255
    Image.fromarray(img.astype(np.uint8)).save(path)
    return Path(path)


import io  # noqa: E402

from PIL import Image  # noqa: E402

USHORT = 5123


class Glb:
    def __init__(self):
        self.blob = bytearray()
        self.doc = {"asset": {"version": "2.0", "generator": "code2video tests"}, "scene": 0,
                    "scenes": [{"nodes": []}], "nodes": [], "meshes": [], "materials": [], "accessors": [],
                    "bufferViews": [], "buffers": [{"byteLength": 0}]}

    def view(self, data: bytes, target=None) -> int:
        while len(self.blob) % 4:
            self.blob.append(0)
        self.doc["bufferViews"].append({"buffer": 0, "byteOffset": len(self.blob), "byteLength": len(data),
                                        **({"target": target} if target else {})})
        self.blob.extend(data)
        return len(self.doc["bufferViews"]) - 1

    def acc(self, arr: np.ndarray, kind: str, target=None, minmax=False) -> int:
        arr = np.ascontiguousarray(arr)
        ct = {np.dtype(np.float32): FLOAT, np.dtype(np.uint32): UINT, np.dtype(np.uint16): USHORT}[arr.dtype]
        a = {"bufferView": self.view(arr.tobytes(), target), "componentType": ct, "count": int(arr.shape[0]), "type": kind}
        if minmax:
            a["min"] = [float(x) for x in np.atleast_1d(arr.min(0))]
            a["max"] = [float(x) for x in np.atleast_1d(arr.max(0))]
        self.doc["accessors"].append(a)
        return len(self.doc["accessors"]) - 1

    def image(self, img: Image.Image) -> int:
        buf = io.BytesIO()
        img.save(buf, "PNG")
        self.doc.setdefault("images", []).append({"bufferView": self.view(buf.getvalue()), "mimeType": "image/png"})
        self.doc.setdefault("samplers", [{"magFilter": 9729, "minFilter": 9987, "wrapS": 10497, "wrapT": 10497}])
        self.doc.setdefault("textures", []).append({"sampler": 0, "source": len(self.doc["images"]) - 1})
        return len(self.doc["textures"]) - 1

    def write(self, path: Path) -> Path:
        while len(self.blob) % 4:
            self.blob.append(0)
        self.doc["buffers"][0]["byteLength"] = len(self.blob)
        js = json.dumps(self.doc, separators=(",", ":")).encode()
        js += b" " * (-len(js) % 4)
        out = struct.pack("<III", 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(self.blob))
        out += struct.pack("<II", len(js), 0x4E4F534A) + js + struct.pack("<II", len(self.blob), 0x004E4942) + self.blob
        Path(path).write_bytes(out)
        return Path(path)


def uv_sphere(seg: int, rings: int):
    th = np.linspace(0, np.pi, rings + 1)
    ph = np.linspace(0, 2 * np.pi, seg + 1)
    t, p = np.meshgrid(th, ph, indexing="ij")
    n = np.stack([np.sin(t) * np.sin(p), np.cos(t), np.sin(t) * np.cos(p)], -1).reshape(-1, 3).astype(np.float32)
    uv = np.stack([p / (2 * np.pi), t / np.pi], -1).reshape(-1, 2).astype(np.float32)
    i = np.arange((rings + 1) * (seg + 1)).reshape(rings + 1, seg + 1)
    a, b, c, d = i[:-1, :-1], i[1:, :-1], i[1:, 1:], i[:-1, 1:]
    idx = np.concatenate([np.stack([a, b, c], -1).reshape(-1, 3), np.stack([a, c, d], -1).reshape(-1, 3)])
    return n, n.copy(), uv, idx.astype(np.uint32)


def checker(size=1024, squares=16) -> Image.Image:
    y, x = np.mgrid[0:size, 0:size] / size
    cell = ((np.floor(x * squares) + np.floor(y * squares)) % 2)[..., None]
    hue = np.stack([0.5 + 0.5 * np.cos(2 * np.pi * (x + 0)), 0.5 + 0.5 * np.cos(2 * np.pi * (x + 1 / 3)),
                    0.5 + 0.5 * np.cos(2 * np.pi * (x + 2 / 3))], -1)
    img = cell * hue + (1 - cell) * 0.92
    lines = ((x * squares * 4) % 1 < 0.06) | ((y * squares * 4) % 1 < 0.06)
    img[lines] *= 0.35
    return Image.fromarray((img * 255).astype(np.uint8))


def textured_glb(path: Path, triangles: int = 100_000, maps: bool = True) -> Path:
    seg = int(math.sqrt(triangles))
    rings = max(2, triangles // (2 * seg))
    pos, nrm, uv, idx = uv_sphere(seg, rings)
    g = Glb()
    attrs = {"POSITION": g.acc(pos, "VEC3", 34962, True), "NORMAL": g.acc(nrm, "VEC3", 34962),
             "TEXCOORD_0": g.acc(uv, "VEC2", 34962)}
    ind = g.acc(idx.reshape(-1), "SCALAR", 34963)
    mat = {"pbrMetallicRoughness": {"baseColorTexture": {"index": g.image(checker())}, "metallicFactor": 1.0,
                                    "roughnessFactor": 1.0}}
    if maps:
        y, x = np.mgrid[0:512, 0:512] / 512
        mr = np.zeros((512, 512, 3))
        mr[..., 1] = 0.15 + 0.8 * ((y * 8) % 1)
        mr[..., 2] = ((x * 6) % 1 < 0.5).astype(float)
        mat["pbrMetallicRoughness"]["metallicRoughnessTexture"] = {"index": g.image(Image.fromarray((mr * 255).astype(np.uint8)))}
        h = np.sin(x * 2 * np.pi * 24) * np.sin(y * 2 * np.pi * 24)
        dx, dy = np.gradient(h)
        nm = np.stack([-dx * 6, -dy * 6, np.ones_like(h)], -1)
        nm /= np.linalg.norm(nm, axis=-1, keepdims=True)
        mat["normalTexture"] = {"index": g.image(Image.fromarray(((nm * 0.5 + 0.5) * 255).astype(np.uint8)))}
    else:
        mat["pbrMetallicRoughness"]["metallicFactor"] = 0.0
        mat["pbrMetallicRoughness"]["roughnessFactor"] = 0.5
    g.doc["materials"].append(mat)
    g.doc["meshes"].append({"primitives": [{"attributes": attrs, "indices": ind, "material": 0}]})
    g.doc["nodes"].append({"mesh": 0, "name": "ball"})
    g.doc["scenes"][0]["nodes"] = [0]
    steps = 16
    times = np.array([4 * i / steps for i in range(steps + 1)], np.float32)
    rot = np.array([[0, math.sin(math.pi * i / steps), 0, math.cos(math.pi * i / steps)] for i in range(steps + 1)], np.float32)
    bt = np.array([0, 1, 2], np.float32)
    bv = np.array([[0, 0, 0], [0, 0.3, 0], [0, 0, 0]], np.float32)
    g.doc["animations"] = [
        {"name": "spin", "samplers": [{"input": g.acc(times, "SCALAR", None, True), "output": g.acc(rot, "VEC4"),
                                       "interpolation": "LINEAR"}],
         "channels": [{"sampler": 0, "target": {"node": 0, "path": "rotation"}}]},
        {"name": "bob", "samplers": [{"input": g.acc(bt, "SCALAR", None, True), "output": g.acc(bv, "VEC3"),
                                      "interpolation": "LINEAR"}],
         "channels": [{"sampler": 0, "target": {"node": 0, "path": "translation"}}]},
    ]
    return g.write(path)


def skinned_glb(path: Path, rig: float = 0.0) -> Path:
    seg, rows = 32, 40
    a = np.linspace(0, 2 * np.pi, seg + 1)[:-1]
    ys = np.linspace(0, 2, rows + 1)
    pos = np.array([[0.25 * math.sin(t), y, 0.25 * math.cos(t)] for y in ys for t in a], np.float32)
    nrm = np.array([[math.sin(t), 0, math.cos(t)] for y in ys for t in a], np.float32)
    idx = []
    for r in range(rows):
        for s in range(seg):
            i0, i1 = r * seg + s, r * seg + (s + 1) % seg
            j0, j1 = i0 + seg, i1 + seg
            idx += [[i0, i1, j1], [i0, j1, j0]]
    w1 = np.clip((pos[:, 1] - 0.7) / 0.6, 0, 1)
    joints = np.zeros((len(pos), 4), np.uint16)
    joints[:, 1] = 1
    weights = np.zeros((len(pos), 4), np.float32)
    weights[:, 0], weights[:, 1] = 1 - w1, w1
    g = Glb()
    attrs = {"POSITION": g.acc(pos, "VEC3", 34962, True), "NORMAL": g.acc(nrm, "VEC3", 34962),
             "JOINTS_0": g.acc(joints, "VEC4", 34962), "WEIGHTS_0": g.acc(weights, "VEC4", 34962)}
    g.doc["materials"].append({"pbrMetallicRoughness": {"baseColorFactor": [0.9, 0.45, 0.1, 1], "metallicFactor": 0.0,
                                                        "roughnessFactor": 0.45}})
    g.doc["meshes"].append({"primitives": [{"attributes": attrs, "indices": g.acc(np.array(idx, np.uint32).reshape(-1), "SCALAR", 34963), "material": 0}]})
    ibm = np.stack([np.eye(4), np.eye(4)]).astype(np.float32)
    ibm[1][1, 3] = -1.0
    g.doc["nodes"] = [{"name": "tube", "mesh": 0, "skin": 0}, {"name": "root", "children": [2]},
                      {"name": "elbow", "translation": [0, 1, 0], "children": [3]},
                      {"name": "tip", "translation": [0, 1, 0]}]
    if rig:
        ibm[:, :3, :3] /= rig
        g.doc["nodes"].append({"name": "rig", "scale": [rig] * 3, "children": [0, 1]})
    g.doc["skins"] = [{"joints": [1, 2], "inverseBindMatrices": g.acc(ibm.transpose(0, 2, 1).reshape(2, 16), "MAT4")}]
    g.doc["scenes"][0]["nodes"] = [4] if rig else [0, 1]
    times = g.acc(np.array([0, 1, 2], np.float32), "SCALAR", None, True)

    def clip(name, ang):
        rot = np.array([[0, 0, math.sin(math.radians(x) / 2), math.cos(math.radians(x) / 2)] for x in ang], np.float32)
        return {"name": name, "samplers": [{"input": times, "output": g.acc(rot, "VEC4"), "interpolation": "LINEAR"}],
                "channels": [{"sampler": 0, "target": {"node": 2, "path": "rotation"}}]}
    g.doc["animations"] = [clip("bend", [0, 70, 0]), clip("lean", [0, -70, 0])]
    return g.write(path)


def strands(premultiplied: bool, size: int = 256) -> Image.Image:
    v, u = (np.mgrid[0:size, 0:size] + 0.5) / size
    d = np.abs((u * 16) % 1 - 0.5)
    a = np.clip((0.45 - d) / 0.25, 0, 1) * np.clip(v * 8, 0, 1) * np.clip((1 - v) * 8, 0, 1)
    rgb = np.where((u < 0.5)[..., None], np.array([200, 70, 40]), np.array([40, 90, 220])).astype(np.float64)
    if premultiplied:
        rgb = rgb * a[..., None]
    return Image.fromarray(np.dstack([rgb, a * 255]).round().astype(np.uint8), "RGBA")


def hair_cards_glb(path: Path, premultiplied: bool) -> Path:
    pos, uv, idx = [], [], []
    for k, (x, z) in enumerate(((0.0, 0.3), (0.15, 0.1), (-0.15, -0.1), (0.05, -0.3))):
        u0, u1 = (0.0, 0.5) if k == 0 else (0.5, 1.0)
        b = len(pos)
        pos += [[x - 0.5, -0.8, z], [x + 0.5, -0.8, z], [x + 0.5, 0.8, z], [x - 0.5, 0.8, z]]
        uv += [[u0, 1], [u1, 1], [u1, 0], [u0, 0]]
        idx += [b, b + 1, b + 2, b, b + 2, b + 3]
    pos, uv = np.array(pos, np.float32), np.array(uv, np.float32)
    g = Glb()
    attrs = {"POSITION": g.acc(pos, "VEC3", 34962, True), "NORMAL": g.acc(np.tile([0, 0, 1], (len(pos), 1)).astype(np.float32), "VEC3", 34962),
             "TEXCOORD_0": g.acc(uv, "VEC2", 34962)}
    g.doc["materials"].append({"name": "hair", "alphaMode": "BLEND", "doubleSided": True,
                               "pbrMetallicRoughness": {"baseColorTexture": {"index": g.image(strands(premultiplied))},
                                                        "metallicFactor": 0.0, "roughnessFactor": 0.8}})
    g.doc["meshes"].append({"primitives": [{"attributes": attrs, "indices": g.acc(np.array(idx, np.uint32), "SCALAR", 34963), "material": 0}]})
    g.doc["nodes"].append({"mesh": 0, "name": "cards"})
    g.doc["scenes"][0]["nodes"] = [0]
    return g.write(path)


def toon_glb(path: Path) -> Path:
    pos, nrm, uv, idx = uv_sphere(64, 32)
    pos = pos * 0.5
    g = Glb()
    for k, (name, mat, x) in enumerate((
            ("toon_ball", {"name": "skin", "pbrMetallicRoughness": {"baseColorFactor": [0.9, 0.6, 0.5, 1], "metallicFactor": 0.0},
                           "extensions": {"KHR_materials_specular": {"specularFactor": 0.5}, "VRMC_materials_mtoon": {
                               "specVersion": "1.0", "shadeColorFactor": [0.45, 0.2, 0.25], "shadingToonyFactor": 0.95,
                               "shadingShiftFactor": 0.0, "parametricRimColorFactor": [0.3, 0.3, 0.6],
                               "parametricRimFresnelPowerFactor": 4.0, "outlineWidthMode": "screenCoordinates",
                               "outlineWidthFactor": 0.006, "outlineColorFactor": [0.15, 0.05, 0.05]}}}, -0.6),
            ("flat_ball", {"name": "flat", "pbrMetallicRoughness": {"baseColorFactor": [0.2, 0.7, 0.3, 1]},
                           "extensions": {"KHR_materials_unlit": {}}}, 0.6))):
        attrs = {"POSITION": g.acc(pos, "VEC3", 34962, True), "NORMAL": g.acc(nrm, "VEC3", 34962),
                 "TEXCOORD_0": g.acc(uv, "VEC2", 34962)}
        g.doc["materials"].append(mat)
        g.doc["meshes"].append({"primitives": [{"attributes": attrs, "indices": g.acc(idx.reshape(-1), "SCALAR", 34963), "material": k}]})
        g.doc["nodes"].append({"mesh": k, "name": name, "translation": [x, 0, 0]})
    g.doc["scenes"][0]["nodes"] = [0, 1]
    g.doc["extensionsUsed"] = ["VRMC_materials_mtoon", "KHR_materials_unlit", "KHR_materials_specular"]
    return g.write(path)

from __future__ import annotations

import copy
import json
import math
import struct
from pathlib import Path
from urllib.parse import quote, unquote

import numpy as np

BARE = {"pbrMetallicRoughness": {"metallicFactor": 0.0, "roughnessFactor": 0.5}}


def read(path: str) -> tuple[dict, bytes | None]:
    raw = Path(path).read_bytes()
    if raw[:4] != b"glTF":
        return json.loads(raw), None
    n = struct.unpack_from("<I", raw, 12)[0]
    return json.loads(raw[20:20 + n]), raw[20 + n:]


def data_of(chunks: bytes | None) -> bytes:
    return chunks[8:8 + struct.unpack_from("<I", chunks)[0]] if chunks else b""


def chunk(data: bytes) -> bytes:
    return struct.pack("<I4s", len(data) + -len(data) % 4, b"BIN\0") + bytes(data) + b"\0" * (-len(data) % 4)


def floats(doc: dict, data: bytes, index: int) -> np.ndarray:
    a = doc["accessors"][index]
    width = {"SCALAR": 1, "VEC3": 3, "VEC4": 4}[a["type"]]
    start = doc["bufferViews"][a["bufferView"]].get("byteOffset", 0) + a.get("byteOffset", 0)
    return np.frombuffer(data, np.float32, math.prod((a["count"], width)), start).reshape(-1, width)


def factors(m: dict) -> dict | None:
    if "KHR_materials_pbrSpecularGlossiness" in (m.get("extensions") or {}):
        return None
    pbr = m.get("pbrMetallicRoughness") or {}
    return {"Base Color": (pbr.get("baseColorFactor") or [1, 1, 1])[:3], "Metallic": pbr.get("metallicFactor", 1.0),
            "Roughness": pbr.get("roughnessFactor", 1.0), "Emission Color": m.get("emissiveFactor") or [0, 0, 0]}


def targets(m: dict) -> int:
    return max((len(p.get("targets") or ()) for p in m["primitives"]), default=0)


def neutral(doc: dict, folder: Path) -> dict:
    doc = copy.deepcopy(doc)
    doc.pop("animations", None)
    meshes, mats = doc.get("meshes") or [], doc.setdefault("materials", [])
    for m in meshes:
        m["name"], m["extras"] = "mesh", {"targetNames": [f"c2v_{k}" for k in range(targets(m))]}
        for p in m["primitives"]:
            p.setdefault("material", len(mats))
    for i, m in enumerate(mats):
        pbr = m.setdefault("pbrMetallicRoughness", {})
        pbr.update(baseColorFactor=[1, 1, 1, (pbr.get("baseColorFactor") or [1] * 4)[3]], metallicFactor=1, roughnessFactor=1)
        m.update(name=f"c2v_{i}", emissiveFactor=[1, 1, 1])
        (m.get("extensions") or {}).pop("KHR_materials_unlit", None)
    mats.append({**copy.deepcopy(BARE), "name": f"c2v_{len(mats)}"})
    for i, n in enumerate(doc.get("nodes") or []):
        n["name"], ext = f"c2v_{i}", n.get("extensions") or {}
        n.pop("camera", None)
        ext.pop("KHR_lights_punctual", None)
        if "mesh" in n and "EXT_mesh_gpu_instancing" not in ext and ("skin" in n or n.get("children") or targets(meshes[n["mesh"]])):
            meshes.append({**meshes[n["mesh"]], "name": n["name"]})
            n["mesh"] = len(meshes) - 1
    if doc.get("scenes"):
        doc["scenes"], doc["scene"] = [doc["scenes"][doc.get("scene", 0)]], 0
    for x in [*(doc.get("buffers") or []), *(doc.get("images") or [])]:
        if x.get("uri") and not x["uri"].startswith("data:"):
            x["uri"] = quote((folder / unquote(x["uri"])).resolve().as_posix(), safe="/:")
    return doc


def write(doc: dict, chunks: bytes | None, stem: Path) -> Path:
    js = json.dumps(doc).encode()
    if chunks is None:
        path = stem.with_suffix(".gltf")
        path.write_bytes(js)
        return path
    js += b" " * (-len(js) % 4)
    path = stem.with_suffix(".glb")
    path.write_bytes(struct.pack("<4sIII4s", b"glTF", 2, 20 + len(js) + len(chunks), len(js), b"JSON") + js + chunks)
    return path

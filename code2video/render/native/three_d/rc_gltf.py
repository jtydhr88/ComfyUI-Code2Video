from __future__ import annotations

from functools import partial
from io import BytesIO
from pathlib import Path
from weakref import WeakValueDictionary

import numpy as np

from ..raycast import api
from . import parts as P
from .pictures import digest, shared
from .textures import Texture

SUPPORTED_REQUIRED = {"EXT_mesh_gpu_instancing", "EXT_texture_webp", "KHR_materials_emissive_strength",
                      "KHR_materials_unlit"}


def _attr(A, gltf, buffers, index, n):
    arr = A.to_float(*A.read_accessor(gltf, buffers, index))
    return arr[:n] if arr.shape[0] >= n else None


def image_bytes(A, gltf: dict, buffers: list, base: str, src: int) -> bytes:
    img = gltf["images"][src]
    return A.view_data(gltf, buffers, img["bufferView"]) if "bufferView" in img else A.resolve_uri(img["uri"], base)


def decode_image(A, gltf: dict, buffers: list, base: str, src: int, mode: str) -> np.ndarray | None:
    from PIL import Image
    with Image.open(BytesIO(image_bytes(A, gltf, buffers, base, src))) as im:
        if mode == "RGB":
            return np.array(im.convert("RGB"))
        if "A" not in im.getbands() and im.mode != "P":
            return None
        return np.array(im.convert("RGBA"))[..., 3:].copy()


MODELS: WeakValueDictionary = WeakValueDictionary()


def gltf_model(path: str, dev) -> "GltfModel":
    s = Path(path).stat()
    key = (path, s.st_size, s.st_mtime_ns, str(dev))
    g = MODELS.get(key)
    if g is None:
        g = MODELS[key] = GltfModel(path, dev)
    return g


class GltfModel:
    def __init__(self, path: str, dev):
        import torch
        A = self.A = api()
        self.dev = dev
        self.path = path
        self.notes: dict = {}
        self.warn = self.notes.setdefault
        base = str(Path(path).parent)
        self.gltf, bin_chunk = A.parse_container(Path(path).read_bytes())
        gltf = self.gltf
        required = set(gltf.get("extensionsRequired", [])) - SUPPORTED_REQUIRED
        if required:
            raise ValueError(f"glTF requires extensions the ray caster does not support: {sorted(required)}")
        self.buffers = A.load_buffers(gltf, bin_chunk, base)
        self.base = base
        self.info = P.info(path)
        nodes = gltf.get("nodes", [])
        self.images: dict = {}
        self.prims: list[dict] = []
        if not gltf.get("scenes") and not nodes:
            for i in range(len(gltf.get("meshes", []))):
                self._mesh(None, {"mesh": i}, np.eye(4, dtype=np.float32))
        else:
            seen, stack = set(), list(A.scene_roots(gltf))
            while stack:
                i = stack.pop()
                if i in seen:
                    continue
                seen.add(i)
                node = nodes[i]
                if "mesh" in node:
                    inst = A.instance_matrices(gltf, self.buffers, node, self.warn)
                    for m in inst if inst is not None else [np.eye(4, dtype=np.float32)]:
                        self._mesh(i, node, np.asarray(m, np.float32))
                stack.extend(node.get("children", []))
        self.skins = []
        for skin in gltf.get("skins", []):
            joints = skin["joints"]
            if "inverseBindMatrices" in skin:
                ibm = A.to_float(*A.read_accessor(gltf, self.buffers, skin["inverseBindMatrices"])).astype(np.float64)
                ibm = ibm.reshape(-1, 4, 4).transpose(0, 2, 1)[:len(joints)]
            else:
                ibm = np.tile(np.eye(4), (len(joints), 1, 1))
            self.skins.append((joints, ibm))
        self.clips = []
        for anim in gltf.get("animations", []):
            chans, dur = [], 0.0
            for ch in anim.get("channels", []):
                tgt = ch.get("target", {})
                if "node" not in tgt or tgt.get("path") not in ("translation", "rotation", "scale", "weights"):
                    continue
                smp = anim["samplers"][ch["sampler"]]
                times = A.to_float(*A.read_accessor(gltf, self.buffers, smp["input"])).reshape(-1).astype(np.float64)
                vals = A.to_float(*A.read_accessor(gltf, self.buffers, smp["output"])).astype(np.float64)
                if times.size:
                    chans.append((tgt["node"], tgt["path"], times, vals, smp.get("interpolation", "LINEAR")))
                    dur = max(dur, float(times.max()))
            self.clips.append({"name": anim.get("name", ""), "channels": chans, "duration": dur})
        self.materials = sorted({p["material"] for p in self.prims}, key=lambda m: -1 if m is None else m)
        self.torch = torch

    def _mesh(self, node_index, node, inst) -> None:
        import torch
        A, gltf, buffers = self.A, self.gltf, self.buffers
        mesh = gltf["meshes"][node["mesh"]]
        for j, prim in enumerate(mesh.get("primitives", [])):
            mode = prim.get("mode", 4)
            if mode not in (4, 5, 6):
                self.warn(f"mode{mode}", f"skipping non-triangle primitive (mode {mode})")
                continue
            attrs = prim.get("attributes", {})
            if "POSITION" not in attrs:
                continue
            pos = A.to_float(*A.read_accessor(gltf, buffers, attrs["POSITION"]))[:, :3]
            n = pos.shape[0]
            if n == 0:
                continue
            idx = A.read_accessor(gltf, buffers, prim["indices"])[0].reshape(-1).astype(np.int64) \
                if "indices" in prim else np.arange(n, dtype=np.int64)
            faces = A.to_triangles(idx, mode)
            if faces.shape[0] == 0:
                continue
            if faces.min() < 0 or faces.max() >= n:
                raise ValueError("primitive contains a face index outside its POSITION accessor")
            nrm = _attr(A, gltf, buffers, attrs["NORMAL"], n) if "NORMAL" in attrs else None
            uv = _attr(A, gltf, buffers, attrs["TEXCOORD_0"], n) if "TEXCOORD_0" in attrs else None
            col = None
            if "COLOR_0" in attrs:
                arr, norm = A.read_accessor(gltf, buffers, attrs["COLOR_0"])
                arr = A.to_float(arr, norm or arr.dtype != np.float32)
                col = np.clip(arr[:n, :3], 0, 1) if arr.shape[0] >= n else None
            skin = None
            if "skin" in node and "JOINTS_0" in attrs and "WEIGHTS_0" in attrs:
                joints = A.read_accessor(gltf, buffers, attrs["JOINTS_0"])[0][:n].astype(np.int64)
                arr, norm = A.read_accessor(gltf, buffers, attrs["WEIGHTS_0"])
                w = A.to_float(arr, norm or arr.dtype != np.float32)[:n].astype(np.float32)
                w = w / np.maximum(w.sum(1, keepdims=True), 1e-8)
                skin = (node["skin"], torch.from_numpy(joints).to(self.dev), torch.from_numpy(w).to(self.dev))
            targets = []
            for tg in prim.get("targets") or []:
                dp = _attr(A, gltf, buffers, tg["POSITION"], n) if "POSITION" in tg else None
                dn = _attr(A, gltf, buffers, tg["NORMAL"], n) if "NORMAL" in tg else None
                targets.append((dp, dn))
            T = lambda a: None if a is None else torch.from_numpy(np.ascontiguousarray(a, np.float32)).to(self.dev)  # noqa: E731
            morph = None
            if targets:
                zero = np.zeros((n, 3), np.float32)
                morph = (T(np.stack([t[0][:, :3] if t[0] is not None else zero for t in targets])),
                         T(np.stack([t[1][:, :3] if t[1] is not None else zero for t in targets]))
                         if nrm is not None else None,
                         np.asarray(mesh.get("weights") or [0.0] * len(targets), np.float64))
            self.prims.append({"node": node_index, "prim": j, "inst": inst, "pos": T(pos), "nrm": T(nrm[:, :3]) if nrm is not None else None,
                               "uv": T(uv[:, :2]) if uv is not None else None, "col": T(col),
                               "faces": torch.from_numpy(np.ascontiguousarray(faces)).to(self.dev),
                               "material": prim.get("material"), "skin": skin, "morph": morph, "n": n,
                               "node_weights": node.get("weights")})

    def material(self, index) -> dict:
        import torch
        A = self.A
        images = self.gltf.get("images", [])
        m = A.surface_material({**self.gltf, "images": [{}] * len(images)}, self.buffers, self.base, index, self.warn)
        m["factor"] = torch.as_tensor(np.asarray(m["factor"], np.float32))
        m["emissive_factor"] = torch.as_tensor(np.asarray(m["emissive_factor"], np.float32))
        mat = (self.gltf.get("materials") or [])[index] if index is not None else {}
        pbr = mat.get("pbrMetallicRoughness", {})
        m["alpha_mode"] = mat.get("alphaMode", "OPAQUE")
        m["cutoff"] = float(mat.get("alphaCutoff", 0.5))
        m["alpha"] = float((pbr.get("baseColorFactor") or [1, 1, 1, 1])[3])
        m["double"] = bool(mat.get("doubleSided", False))
        ext = mat.get("extensions") or {}
        m["trans"] = float((ext.get("KHR_materials_transmission") or {}).get("transmissionFactor", 0.0))
        thick = float((ext.get("KHR_materials_volume") or {}).get("thicknessFactor", 0.0))
        m["ior"] = float((ext.get("KHR_materials_ior") or {}).get("ior", 1.5)) if m["trans"] > 0 and thick > 0 else 0.0
        colour = pbr.get("baseColorTexture")
        for k, info in (("texture", colour), ("emissive", mat.get("emissiveTexture")),
                        ("metallic_roughness", pbr.get("metallicRoughnessTexture")),
                        ("normal_map", mat.get("normalTexture")), ("occlusion", mat.get("occlusionTexture"))):
            m[k] = self.texture(info)
        m["alpha_tex"] = self.texture(colour, alpha=True) if m["alpha_mode"] != "OPAQUE" else None
        maps = ("texture", "emissive", "metallic_roughness", "normal_map", "occlusion", "alpha_tex")
        bare = [p for p in self.prims if p["material"] == index and p["uv"] is None]
        if bare and any(m[k] is not None for k in maps):
            for k in maps:
                m[k] = None
            mi = self.gltf["nodes"][bare[0]["node"]]["mesh"] if bare[0]["node"] is not None else None
            name = (self.gltf["meshes"][mi].get("name") or f"meshes[{mi}]") if mi is not None else "a mesh"
            self.warn(f"nouv{index}", f"{Path(self.path).name}: mesh {name!r} has textures but no UVs (TEXCOORD_0); "
                                      "drawn with its material colours, without the textures")
        return m

    def texture(self, info: dict | None, alpha: bool = False):
        if info is None:
            return None
        gltf = self.gltf
        tex = gltf["textures"][info["index"]]
        src = tex.get("source")
        if src is None:
            src = (tex.get("extensions", {}).get("EXT_texture_webp") or {}).get("source")
        if src is None or not {"bufferView", "uri"} & gltf["images"][src].keys():
            return None
        if (src, alpha) not in self.images:
            of = self.A, gltf, self.buffers, self.base, src
            self.images[src, alpha] = decode_image(*of, "A") if alpha else \
                shared(("glb", digest(image_bytes(*of)), str(self.dev)), lambda: Texture(partial(decode_image, *of, "RGB")))
        return self.images[src, alpha]

    def clip_index(self, name: str) -> int | None:
        name = str(name or "").strip()
        if not name:
            return None
        if name.isdigit() and int(name) < len(self.clips):
            return int(name)
        return next((i for i, c in enumerate(self.clips) if c["name"] == name), None)

    def pose(self, picks=(), rel: dict | None = None, per_prim: bool = False, last: dict | None = None, own: tuple | None = None) -> dict:
        picks = tuple((c, float(t), float(w)) for c, t, w in picks if c is not None and w > 0)
        key = (picks, per_prim, None if not rel else tuple((k, v.tobytes()) for k, v in sorted(rel.items())), own and own[1])
        if last is not None and last["key"] == key:
            return last
        torch, A = self.torch, self.A
        trs = P.blend(self.clips, self.gltf.get("nodes", []), picks)
        weights = {n: np.asarray(v.pop("weights"), np.float64).reshape(-1) for n, v in trs.items() if "weights" in v}
        worlds = P.worlds(self.info, trs, rel) if self.gltf.get("nodes") else {}
        parts, off = {"pos": [], "nrm": [], "uv": [], "col": [], "faces": [], "mat": []}, 0
        any_col = any(p["col"] is not None for p in self.prims)
        deformed, bones = False, {}
        for k, p in enumerate(self.prims):
            if own and p["node"] in own[0].nodes:
                p, deformed = self.reshaped(p, own[0].shape(p["node"], own[1]).get(p["material"])), True
                if p is None:
                    continue
            pos, nrm = p["pos"], p["nrm"]
            if p["morph"] is not None:
                dp, dn, w0 = p["morph"]
                w = weights.get(p["node"], np.asarray(p["node_weights"] or w0, np.float64))
                wt = torch.as_tensor(w[:dp.shape[0]], dtype=torch.float32, device=self.dev)
                if bool((wt != 0).any()):
                    deformed = True
                    pos = pos + torch.einsum("k,knc->nc", wt, dp)
                    if nrm is not None and dn is not None:
                        nrm = nrm + torch.einsum("k,knc->nc", wt, dn)
            faces = p["faces"]
            if p["skin"] is not None:
                deformed = True
                si, j, w = p["skin"]
                if si not in bones:
                    joints, ibm = self.skins[si]
                    mats = np.stack([worlds.get(jj, np.eye(4)) for jj in joints]).astype(np.float64) @ ibm
                    bones[si] = torch.as_tensor(mats, dtype=torch.float32, device=self.dev)
                blended = (w[:, :, None, None] * bones[si][j]).sum(1)
                pos = torch.einsum("nij,nj->ni", blended[:, :3, :3], pos) + blended[:, :3, 3]
                if nrm is not None:
                    nrm = torch.einsum("nij,nj->ni", blended[:, :3, :3], nrm)
            else:
                world = (worlds.get(p["node"], np.eye(4)) if p["node"] is not None else np.eye(4)) @ p["inst"]
                W = torch.as_tensor(world, dtype=torch.float32, device=self.dev)
                lin = W[:3, :3]
                pos = pos @ lin.T + W[:3, 3]
                det = float(np.linalg.det(world[:3, :3]))
                if nrm is not None:
                    nm = torch.as_tensor(np.linalg.inv(world[:3, :3]).T if abs(det) > 1e-12 else world[:3, :3],
                                         dtype=torch.float32, device=self.dev)
                    nrm = nrm @ nm.T
                if det < 0:
                    faces = faces[:, [2, 1, 0]]
            if nrm is None:
                nrm = A.compute_vertex_normals(pos, faces, weld=False)
            parts["pos"].append(pos)
            parts["nrm"].append(torch.nn.functional.normalize(nrm, dim=-1, eps=1e-12))
            parts["uv"].append(p["uv"] if p["uv"] is not None else torch.zeros((p["n"], 2), device=self.dev))
            if any_col:
                parts["col"].append(p["col"] if p["col"] is not None else torch.ones((p["n"], 3), device=self.dev))
            parts["faces"].append(faces + off)
            parts["mat"].append(torch.full((faces.shape[0],), k if per_prim else self.materials.index(p["material"]),
                                           dtype=torch.long, device=self.dev))
            off += p["n"]
        if not parts["pos"]:
            none = torch.zeros((0, 3), device=self.dev)
            parts = {"pos": [none], "nrm": [none], "uv": [none[:, :2]], "col": [none], "faces": [none.long()], "mat": [none[:, 0].long()]}
        cat = lambda k: torch.cat(parts[k])  # noqa: E731
        return {"pos": cat("pos"), "nrm": cat("nrm"), "uv": cat("uv"), "col": cat("col") if any_col else None,
                "faces": cat("faces"), "mat": cat("mat"), "deformed": deformed, "key": key}

    def reshaped(self, p: dict, g: dict | None) -> dict | None:
        if g is None:
            return None
        T = lambda a: self.torch.from_numpy(np.array(a)).to(self.dev)  # noqa: E731
        n = len(g["pos"])
        col = None if p["col"] is None else T(np.clip(g["col"], 0, 1)) if "col" in g else self.torch.ones((n, 3), device=self.dev)
        return {**p, "n": n, "pos": T(g["pos"]), "nrm": T(g["nrm"]), "uv": T(g["uv"]), "col": col, "faces": T(g["idx"]).long(),
                "skin": None, "morph": None}

    def deforms(self) -> bool:
        return any(p["skin"] is not None for p in self.prims) or any(
            p["morph"] is not None for p in self.prims)

from __future__ import annotations

import base64
import json
from pathlib import Path
from weakref import WeakValueDictionary

import numpy as np

from ...blender.timed_file import opened
from .environment import load_rgba
from .instances import layout as instance_layout
from .pygfx_looks import WIRE
from .rig import Rig

FILES: WeakValueDictionary = WeakValueDictionary()


def decode(a: dict) -> np.ndarray:
    return np.frombuffer(base64.b64decode(a["b64"]), a["dtype"]).reshape(a["shape"])


class ModelFile:
    def __init__(self):
        self.doc = None


def model_file(path: str) -> ModelFile:
    s = Path(path).stat()
    return FILES.setdefault((path, s.st_size, s.st_mtime_ns), ModelFile())


class Building:
    def texture(self, path: str, colorspace: str = "srgb"):
        return self.G.file_texture(Path(path).read_bytes(), colorspace)

    def geometry(self, g: dict, cols=None):
        kw = dict(positions=g["pos"].astype(np.float32), normals=g["nrm"].astype(np.float32),
                  texcoords=g["uv"].astype(np.float32), indices=g["idx"].astype(np.int32))
        if cols is not None:
            kw["colors"] = cols.astype(np.float32)
        return self.G.gfx.Geometry(**kw)

    def build_primitive(self, o: dict) -> dict:
        gfx, G = self.G.gfx, self.G
        g = {k: decode(v) for k, v in o["geo"].items()}
        kw = {"side": "both" if o.get("side") == "double" else "front", "flat_shading": bool(o.get("flat")),
              "wireframe_thickness": WIRE}
        mode = o.get("material")
        look = o.get("look")
        if mode == "basic" and not look:
            mat = gfx.MeshBasicMaterial(**kw)
        else:
            mat = (G.HemiPhysicalMaterial if o["coat"] else G.HemiStandardMaterial)(**kw)
            mat.c2v_coats = tuple(o["coat"])
            if "anisotropy" in o["coat"]:
                mat.anisotropy_map = G.neutral()
            if mode == "basic":
                mat.c2v_mode = 6
            if mode == "shadow":
                mat.c2v_mode = 1
                mat.color = "#000000"
                mat.alpha_mode = "blend"
                mat.depth_write = True
            elif o.get("glass"):
                self.glassy(mat, 3 if o.get("refract") else 2)
        wrap = o.get("wrap", "clamp")
        tmap = lambda tex: gfx.TextureMap(tex, filter="linear", mipmap_filter="linear", wrap=wrap)  # noqa: E731
        video = o.get("video")
        if video:
            mat.map = tmap(gfx.Texture(load_rgba(video["path"].format(i=0)), dim=2, generate_mipmaps=True))
        elif o.get("texture"):
            mat.map = tmap(self.texture(o["texture"]))
        if mode != "basic":
            if o.get("roughness_map"):
                mat.roughness_map = tmap(self.texture(o["roughness_map"], colorspace="physical"))
            if o.get("metalness_map"):
                mat.metalness_map = tmap(self.texture(o["metalness_map"], colorspace="physical"))
            if o.get("normal_map"):
                mat.normal_map = tmap(self.texture(o["normal_map"], colorspace="physical"))
        it = {"video": video, "frame": 0 if video else None, "tmpl": g, "inst_key": None}
        cols = np.ones((len(g["pos"]), 3), np.float32) if o.get("instances") else None
        mesh = gfx.Mesh(self.geometry(g, cols), mat)
        if look:
            self.style(mesh, look, o.get("matcap"))
            self.hull({0: [mesh]})
        holder = gfx.Group()
        holder.add(mesh)
        return {"holder": holder, "meshes": [mesh], "mats": [mat], **it}

    def set_geometry(self, it: dict, g: dict, cols=None) -> None:
        self.set_mesh(it["meshes"][0], g, cols, max(len(it.get("order", ())), 1))

    def reshape(self, it: dict, at: float) -> None:
        if at != it["at"]:
            it["at"], it["blank"], made = at, [], it["timed"]
            for key, m in it["prims"].items():
                node = int(key.split(":")[0])
                if node not in made.nodes:
                    continue
                g = made.shape(node, at).get(it["prim_mats"][key])
                if g is None:
                    it["blank"].append(key)
                    continue
                own = getattr(m.geometry, "colors", None)
                cols = None if own is None else np.ones((len(g["pos"]), own.data.shape[1]), np.float32)
                if own is not None and "col" in g:
                    cols[:, :3] = g["col"]
                self.set_mesh(m, g, cols)
        for key in it["blank"]:
            it["prims"][key].visible = False

    def set_mesh(self, m, g: dict, cols=None, count: int = 1) -> None:
        old = m.geometry
        same = getattr(old, "c2v_own", False) and old.positions.data.shape[0] == len(g["pos"]) and old.indices.data.shape[0] == len(g["idx"])
        if same and (cols is None) == (getattr(old, "colors", None) is None):
            for name, a in (("positions", g["pos"]), ("normals", g["nrm"]), ("texcoords", g["uv"]),
                            ("indices", g["idx"]), ("colors", cols)):
                if a is not None:
                    buf = getattr(old, name)
                    buf.data[...] = a
                    buf.update_full()
        else:
            m.geometry = self.geometry(g, cols)
            m.geometry.c2v_own = True
            for t in self.twin_of.get(id(m), ()):
                t.geometry = m.geometry
        self.hull({0: [m]}, count)

    def instances(self, it: dict, inst: dict) -> None:
        key = json.dumps(inst, sort_keys=True, default=str)
        if key == it["inst_key"]:
            return
        it["inst_key"] = key
        g = it["tmpl"]
        m, cols, regions = instance_layout(inst, float(inst.get("t", 0)), np.asarray(inst["tmpl"], np.float64).reshape(4, 4))
        n, v = len(m), len(g["pos"])
        lin = m[:, :3, :3]
        pos = np.einsum("nij,vj->nvi", lin, g["pos"].astype(np.float64)) + m[:, None, :3, 3]
        det = np.linalg.det(lin) if n else np.zeros(0)
        inv = np.linalg.inv(np.where(np.abs(det)[:, None, None] > 1e-12, lin, np.eye(3))) if n else lin
        nrm = np.einsum("nji,vj->nvi", inv, g["nrm"].astype(np.float64))
        nrm /= np.maximum(np.linalg.norm(nrm, axis=-1, keepdims=True), 1e-12)
        uv = np.broadcast_to(g["uv"], (n, v, 2)).astype(np.float64)
        if regions is not None:
            r = regions[:, None, :]
            uv = r[..., :2] + uv * (r[..., 2:] - r[..., :2])
        idx = (g["idx"][None] + (np.arange(n) * v)[:, None, None]).reshape(-1, 3)
        flip = det < 0
        if flip.any():
            idx = idx.reshape(n, -1, 3)
            idx[flip] = idx[flip][..., ::-1]
            idx = idx.reshape(-1, 3)
        c = np.repeat(cols if cols is not None else np.ones((n, 3)), v, 0)
        geo = {"pos": pos.reshape(-1, 3), "nrm": nrm.reshape(-1, 3), "uv": uv.reshape(-1, 2), "idx": idx}
        if n == 0:
            geo = {"pos": np.zeros((3, 3)), "nrm": np.tile([0, 0, 1.0], (3, 1)), "uv": np.zeros((3, 2)),
                   "idx": np.array([[0, 1, 2]])}
            c = np.ones((3, 3))
        it["at"], it["idx"], it["order"] = m[:, :3, 3], idx, np.arange(n)
        self.set_geometry(it, geo, c)

    def build_model(self, o: dict) -> dict:
        gfx = self.G.gfx
        path, ext = o["path"], Path(o["path"]).suffix.lower()
        clips: list = []
        nodes, prims, prim_mats, glass, file = {}, {}, {}, {}, None
        if ext in (".glb", ".gltf"):
            from pygfx.utils.load_gltf import _GLTF
            file = model_file(path)
            g = self.G.SharedGLTF(file)
            g._plugins.pop("KHR_materials_unlit", None)
            if o.get("parts"):
                g._load_gltf_material = type(g)._load_gltf_material.__wrapped__.__get__(g)
            g.load(path, True, True)
            root, clips = g.scene, list(g.animations or [])
            inside = {id(x) for x in root.iter()}
            for i in range(len(g._gltf.model.nodes or [])):
                obj = g._load_node(i)
                if id(obj) in inside:
                    nodes[i] = obj
                    mi = g._gltf.model.nodes[i].mesh
                    k = len(g._gltf.model.meshes[mi].primitives) if mi is not None else 0
                    for j, m in enumerate([obj] if k == 1 else list(obj.children[:k])):
                        prims[f"{i}:{j}"] = m
                        gm = prim_mats[f"{i}:{j}"] = g._gltf.model.meshes[mi].primitives[j].material
                        if gm is None:
                            m.material.side = "front"
                        ext_t = (g._gltf.model.materials[gm].extensions or {}) if gm is not None else {}
                        t = (ext_t.get("KHR_materials_transmission") or {}).get("transmissionFactor", 0.0)
                        if t > 0:
                            glass[id(m.material)] = (t, (ext_t.get("KHR_materials_ior") or {}).get("ior", 1.5),
                                                     (ext_t.get("KHR_materials_volume") or {}).get("thicknessFactor", 0.0))
            for f in vars(_GLTF).values():
                if hasattr(f, "cache_clear"):
                    f.cache_clear()
        elif ext in (".obj", ".stl", ".ply"):
            root = self.load_trimesh(path, ext)
        else:
            raise ValueError(f"{o.get('label')}: model files {ext} are not drawn here; convert it to GLB")
        inner, holder = gfx.Group(), gfx.Group()
        if o.get("fit", 0) > 0:
            lo, hi = map(np.asarray, o["bounds"]) if o.get("bounds") else root.get_world_bounding_box()
            c, r = (lo + hi) / 2, float(np.linalg.norm(hi - lo)) / 2
            s = o["fit"] / max(2 * r, 1e-9)
            inner.local.scale = (s, s, s)
            inner.local.position = tuple(-c * s)
        inner.add(root)
        holder.add(inner)
        meshes, mats, seen = [], [], set()
        looks = o.get("looks") or {}
        coats_of = {id(prims[k].material): v["coat"] for k, v in (o.get("finish") or {}).items() if v["coat"] and k in prims}
        styled = {id(m.material) for m in root.iter() if isinstance(m, gfx.Mesh)} if "*" in looks else \
            {id(prims[k].material) for k in looks if k in prims}
        for m in root.iter():
            if isinstance(m, gfx.Mesh):
                meshes.append(m)
                maps = [] if getattr(m.geometry, "texcoords", None) is not None else \
                    [k for k in dir(m.material) if k.endswith("map") and k != "env_map" and getattr(m.material, k, None)]
                if maps:
                    for k in maps:
                        setattr(m.material, k, None)
                    self.warnings.append(f"{o.get('label')}: {Path(path).name}: mesh {m.name or 'unnamed'!r} has "
                                         "textures but no UVs (TEXCOORD_0); drawn with its material colours, without "
                                         "the textures")
                if id(m.material) not in seen:
                    seen.add(id(m.material))
                    coats = coats_of.get(id(m.material), ())
                    mat = self.G.to_hemi(m.material, id(m.material) in glass or id(m.material) in styled, bool(coats))
                    if isinstance(mat, self.G.HemiPhysicalMaterial):
                        mat.c2v_coats = tuple(coats)
                        if "anisotropy" in coats:
                            self.combed(m, mat)
                        mat._c2v_coat = self.G.coated(mat)
                    m.material = mat
                    for k in ("specular_map", "roughness_map"):
                        held = getattr(mat, k, None)
                        if held is not None and type(held.texture) is gfx.Texture:
                            held.texture.__class__ = self.G.SentOnce
                    if hasattr(mat, "wireframe_thickness"):
                        mat.wireframe_thickness = WIRE
                    if id(mat) in glass:
                        t, ior, thick = glass[id(mat)]
                        self.glassy(mat, 3 if thick > 0 else 2)
                        d = mat.uniform_buffer.data
                        d["c2v_glass"], d["c2v_ior"], d["c2v_thick"] = t, ior, thick
                        mat.uniform_buffer.update_full()
                    mat._c2v_base = (np.array(mat.color.to_physical()), getattr(mat, "metalness", None),
                                     getattr(mat, "roughness", None), mat.opacity, mat.color.a)
                    mat._c2v_alpha = mat.alpha_mode
                    mats.append(mat)
        for key, look in looks.items():
            for m in meshes if key == "*" else [prims[key]] if key in prims else []:
                self.style(m, look, o.get("matcap"))
        solids: dict = {}
        for key, m in prims.items():
            solids.setdefault(key.split(":")[0], []).append(m)
        self.hull(solids or dict(enumerate([m] for m in meshes)))
        mixer, actions = None, []
        for key in ("animation", "animation2"):
            name = str(o.get(key) or "").strip()
            if not name:
                actions.append(None)
                continue
            clip = clips[int(name)] if name.isdigit() and int(name) < len(clips) else \
                next((a for a in clips if a.name == name), None)
            if clip is None:
                have = ", ".join(f"{i}: {a.name}" for i, a in enumerate(clips)) or "none"
                raise ValueError(f"{o.get('label')}: no animation clip {name!r}; the file has {have}")
            mixer = mixer or gfx.AnimationMixer()
            actions.append(mixer.clip_action(clip).play())
        skeletons = {id(m.skeleton): m.skeleton for m in meshes if isinstance(m, gfx.SkinnedMesh)}
        for b in root.iter():
            if isinstance(b, gfx.Bone) and all(type(x) in (gfx.Bone, gfx.WorldObject) for x in b.iter()):
                for x in b.iter():
                    x.visible = False
        rig = Rig([x for x in root.iter() if not x.visible], list(dict.fromkeys(a for a in actions if a)),
                  list(skeletons.values()))
        skinned = bool(skeletons)
        morphed = any(getattr(m.geometry, "morph_positions", None) for m in meshes)
        dur = [float(a._clip.duration) if a is not None else 0.0 for a in actions]
        return {"holder": holder, "meshes": meshes, "mats": mats, "mixer": mixer, "actions": actions,
                "duration": dur[0], "duration2": dur[1], "skinned": skinned,
                "deforms": skinned or morphed, "clips": [a.name for a in clips], "root": root, "nodes": nodes,
                "base": {i: np.array(obj.local.matrix) for i, obj in nodes.items()}, "prims": prims, "touched": set(), "file": file,
                "rig": rig, "prim_mats": prim_mats, "timed": opened(o["time"]) if o.get("time") else None, "at": None, "blank": []}

    def combed(self, m, mat) -> None:
        mat.anisotropy_map = mat.anisotropy_map or self.G.neutral()
        if getattr(m.geometry, "texcoords", None) is None:
            x, y, z = m.geometry.positions.data[:, :3].T
            m.geometry.texcoords = self.G.gfx.Buffer(np.stack([np.arctan2(-z, x) / (2 * np.pi), -y], -1).astype(np.float32))

    def load_trimesh(self, path: str, ext: str):
        import trimesh
        gfx = self.G.gfx
        m = trimesh.load(path, force="mesh", process=False)
        v, f = np.asarray(m.vertices, np.float32), np.asarray(m.faces, np.int32)
        cols = None
        if ext == ".ply" and getattr(m.visual, "kind", None) == "vertex":
            cols = np.asarray(m.visual.vertex_colors, np.float32)[:, :4] / 255
            cols[:, :3] = np.where(cols[:, :3] <= 0.04045, cols[:, :3] / 12.92, ((cols[:, :3] + 0.055) / 1.055) ** 2.4)
            cols[:, :3] *= 0.6038273
        if ext == ".ply":
            n = np.asarray(m.vertex_normals, np.float32)
        else:
            v = v[f].reshape(-1, 3)
            tri = v.reshape(-1, 3, 3)
            fn = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
            fn /= np.maximum(np.linalg.norm(fn, axis=1, keepdims=True), 1e-12)
            n = np.repeat(fn, 3, 0).astype(np.float32)
            f = np.arange(len(v), dtype=np.int32).reshape(-1, 3)
        kw = {"positions": v, "normals": n, "indices": f}
        if cols is not None:
            kw["colors"] = np.ascontiguousarray(cols, np.float32)
        geo = gfx.Geometry(**kw)
        if ext == ".obj":
            mat = self.G.HemiPhongMaterial(color="#ffffff", side="front")
        else:
            mat = self.G.HemiStandardMaterial(color="#cccccc", roughness=0.6, metalness=0.0, side="front",
                                              color_mode="vertex" if cols is not None else "auto")
        return gfx.Mesh(geo, mat)

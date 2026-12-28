from __future__ import annotations

from pathlib import Path

import numpy as np

from .geometry import hull_normals, solid_faces

PREMUL = {"method": "blended", "color_op": "add", "alpha_op": "add", "color_constant": (0, 0, 0), "alpha_constant": 0,
          "color_src": "one", "color_dst": "one-minus-src-alpha", "alpha_src": "one",
          "alpha_dst": "one-minus-src-alpha"}
REPLACE = dict(PREMUL, color_dst="zero", alpha_dst="zero")
STRAIGHT = dict(PREMUL, color_src="src-alpha")
TWIN_MAPS = ("map", "normal_map", "roughness_map", "metalness_map", "emissive_map", "ao_map", "light_map", "env_map", "anisotropy_map")
WIRE = 1.5


class Looks:
    def glassy(self, mat, mode: int) -> None:
        mat.c2v_mode = mode
        mat.alpha_config = REPLACE if mode == 3 else PREMUL
        mat.depth_write = False
        if mode == 3:
            mat.c2v_back = self.backdrop(1, 1)

    def matcap(self, path: str):
        if path not in self.matcaps:
            self.matcaps[path] = self.G.file_texture(Path(path).read_bytes(), "physical", False)
        return self.matcaps[path]

    def twin_mat(self, src, kind: str):
        key = (id(src), kind)
        if key not in self.twin_mats:
            m = type(src)(side=src.side, flat_shading=src.flat_shading, wireframe_thickness=WIRE, color_mode=src.color_mode)
            if isinstance(m, self.G.HemiPhysicalMaterial):
                m.c2v_coats = src.c2v_coats
            for k in TWIN_MAPS:
                if getattr(src, k, None) is not None:
                    setattr(m, k, getattr(src, k))
            m.c2v_mode, m.c2v_premul, m.c2v_matcap = src.c2v_mode, src.c2v_premul, src.c2v_matcap
            self.twin_mats[key] = m
            self.twin_pairs.append((src, m))
        return self.twin_mats[key]

    def twin(self, m, mat, outline: bool):
        gfx = self.G.gfx
        if isinstance(m, gfx.SkinnedMesh):
            t = gfx.SkinnedMesh(m.geometry, mat)
            t.bind(m.skeleton, m.bind_matrix)
            t.bind_mode = m.bind_mode
        else:
            t = gfx.Mesh(m.geometry, mat)
        t.cast_shadow = False
        t._c2v_outline = outline
        m.add(t)
        self.twin_of.setdefault(id(m), []).append(t)
        self.twin_meshes.append((m, t))
        return t

    def style(self, m, look: dict, matcap: str | None) -> None:
        mat = m.material
        if not isinstance(mat, self.G.HemiStandardMaterial):
            w = "toon shading, outlines and blend are drawn on standard materials: OBJ models keep their Phong material"
            if w not in self.warnings:
                self.warnings.append(w)
            return
        mat.c2v_mode = look["mode"] or mat.c2v_mode
        if look["mode"] == 4 and matcap:
            mat.c2v_matcap = self.matcap(matcap)
        if look["blend"]:
            mat.c2v_premul = look["blend"] == "premultiplied"
            cfg = PREMUL if mat.c2v_premul else STRAIGHT
            fr = self.twin_mat(mat, "fringe")
            if not getattr(mat, "_c2v_fixed", False):
                mat.alpha_config, mat.depth_write, mat.alpha_test, mat.render_queue = cfg, True, look["cut"], 2700
                mat._c2v_fixed = True
                fr.alpha_config, fr.depth_write, fr.alpha_test, fr.alpha_compare = cfg, False, look["cut"], ">="
            self.twin(m, fr, False)
        if look["outline"]:
            ol = self.twin_mat(mat, "outline")
            ol.c2v_mode, ol.c2v_premul, ol.c2v_matcap, ol.side = 5, False, None, "both"
            ol.alpha_mode, ol.depth_write = "solid", True
            ol.alpha_test = look["cut"] if look["blend"] else mat.alpha_test
            self.twin(m, ol, True)

    def hull(self, solids: dict, copies: int = 1) -> None:
        gfx = self.G.gfx
        rows = [(m, t, p) for p, meshes in enumerate(solids.values()) for m in meshes
                for t in self.twin_of.get(id(m), ()) if t._c2v_outline]
        if not rows:
            return
        cols, mats, n = [], [], [0]
        for m, _, p in rows:
            g, w = m.geometry, np.eye(4) if isinstance(m, gfx.SkinnedMesh) else np.asarray(m.world.matrix)
            M, v = w[:3, :3], len(g.positions.data)
            cols.append((g.positions.data[:, :3] @ M.T + w[:3, 3], g.normals.data[:, :3] @ np.linalg.pinv(M),
                         g.indices.data.reshape(-1, 3).astype(np.int64) + n[-1],
                         p * copies + np.arange(v) // max(v // copies, 1)))
            mats.append(M)
            n.append(n[-1] + v)
        out = hull_normals(*(np.concatenate(a) for a in zip(*cols)))
        for (m, t, _), M, a, b, (pos, _, idx, _) in zip(rows, mats, n, n[1:], cols):
            s = out[a:b] @ M
            s *= np.linalg.norm(out[a:b], axis=1, keepdims=True) / np.maximum(np.linalg.norm(s, axis=1, keepdims=True), 1e-12)
            t.geometry = gfx.Geometry()
            for k, v in m.geometry.items():
                setattr(t.geometry, k, v)
            t.geometry.normals = gfx.Buffer(s.astype(np.float32))
            t.geometry.indices = gfx.Buffer(solid_faces(pos, idx - a).astype(np.int32))

    def apply_toon(self, meshes, v: dict) -> None:
        for m in meshes:
            mat = m.material
            if isinstance(mat, self.G.HemiStandardMaterial):
                d = mat.uniform_buffer.data
                d["c2v_tn"], d["c2v_tr"], d["c2v_tx"], d["c2v_ol"] = v["tn"], v["tr"], v["tx"], v["ol"]
                mat.uniform_buffer.update_full()
            for t in self.twin_of.get(id(m), ()):
                if t._c2v_outline:
                    t.visible = v["ol"][3] != 0

    def sync_twins(self) -> None:
        for src, m in self.twin_pairs:
            a = m.alpha_test
            m.uniform_buffer.data[...] = src.uniform_buffer.data
            m.uniform_buffer.data["alpha_test"] = a
            m.uniform_buffer.update_full()
            if m.env_map is not src.env_map:
                m.env_map = src.env_map
            if m.c2v_mode != 5 and m.wireframe != src.wireframe:
                m.wireframe = src.wireframe
        for m, t in self.twin_meshes:
            if t.receive_shadow != m.receive_shadow:
                t.receive_shadow = m.receive_shadow
            if getattr(m.geometry, "morph_positions", None):
                t.morph_target_influences = m.morph_target_influences

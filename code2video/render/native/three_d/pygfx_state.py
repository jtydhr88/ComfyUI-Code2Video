from __future__ import annotations

import math

import numpy as np

from .environment import between, cube_size, env_irradiance, equirect_to_cube, load_env, load_rgba
from .mesh_wgsl import RECT_MAX
from .pygfx_build import decode


class FrameState:
    def sort_see_through(self, camera: list) -> None:
        view = np.linalg.inv(np.asarray(camera, np.float64).reshape(4, 4))[2]
        items = [it for it in self.items if it["kind"] in ("primitive", "instances") and it["holder"].visible and
                 it["mats"][0].render_queue == 2600]
        rows = [view @ np.asarray(it["holder"].local.matrix) for it in items]
        cards = [r[3] for r, it in zip(rows, items) if it["mats"][0].opacity >= 1]
        zs = [r[3] for r in rows]
        for k, (r, it) in enumerate(zip(rows, items)):
            if it["kind"] != "instances":
                continue
            geo = it["meshes"][0].geometry
            order = np.argsort(it["at"] @ r[:3], kind="stable")
            if not np.array_equal(order, it["order"]):
                it["order"] = order
                geo.indices.data[...] = it["idx"].reshape(len(order), -1, 3)[order].reshape(-1, 3)
                geo.indices.update_full()
            if it["mats"][0].opacity < 1:
                near = (geo.positions.data @ r[:3]).max() + r[3]
                zs[k] = max([zs[k]] + [z + 1e-4 for z in cards if z < near])
        for n, k in enumerate(sorted(range(len(items)), key=zs.__getitem__)):
            items[k]["meshes"][0].render_order = n

    def apply(self, state: dict) -> None:
        gfx = self.G.gfx
        shadows = bool(state.get("shadows"))
        for it, st in zip(self.items, state["objects"]):
            if "holder" not in it or st is None:
                continue
            h = it["holder"]
            h.visible = bool(st["vis"])
            if not h.visible:
                continue
            h.local.matrix = np.asarray(st["m"], np.float64).reshape(4, 4)
            for m in it["meshes"]:
                cast, recv = shadows and st["cast"], shadows and st["recv"]
                if m.cast_shadow != cast:
                    m.cast_shadow = cast
                if m.receive_shadow != recv:
                    m.receive_shadow = recv
            if it["kind"] == "model":
                for i in it["touched"]:
                    it["nodes"][i].local.matrix = it["base"][i]
                it["touched"] = set()
                if it["mixer"] is not None:
                    mix = st.get("mix", 0.0)
                    for a, ct, wt in zip(it["actions"], (st["ct"], st.get("ct2", 0.0)), (1 - mix, mix)):
                        if a is not None:
                            a.time = ct
                            a.set_effective_weight(wt)
                    it["mixer"].update(0)
                tint = np.asarray(st["tint"]) if st.get("tint") else None
                for m in it["mats"]:
                    col, metal, rough, base_op, ca = m._c2v_base
                    m.color = gfx.Color.from_physical(*(col * tint if tint is not None else col), ca)
                    if metal is not None:
                        m.metalness = min(metal * st["metal"], 1.0)
                        m.roughness = min(rough * st["rough"], 1.0)
                    m.opacity = base_op * st["op"]
                    if hasattr(m, "wireframe") and m.wireframe != st["wire"]:
                        m.wireframe = st["wire"]
                self.apply_parts(it, st.get("parts") or {}, tint, st)
                it["rig"].pose([(it["nodes"].get(int(k)), np.asarray(v, np.float64).reshape(4, 4))
                                for k, v in ((st.get("parts") or {}).get("rel") or {}).items()])
                if "time" in st:
                    self.reshape(it, st["time"])
                for m in it["mats"]:
                    a = m._c2v_alpha if m.opacity >= 1 or m._c2v_alpha == "custom" else "blend"
                    if m.alpha_mode != a and not getattr(m, "_c2v_fixed", False):
                        m.alpha_mode = a
                        m.depth_write = True
                for key, v in (st.get("toon") or {}).items():
                    self.apply_toon(it["meshes"] if key == "*" else [it["prims"][key]] if key in it["prims"] else [], v)
            else:
                m = it["mats"][0]
                m.color = gfx.Color.from_physical(*st["color"])
                if isinstance(m, gfx.MeshStandardMaterial):
                    m.metalness, m.roughness = st["metal"], st["rough"]
                    m.emissive = gfx.Color.from_physical(*st["emissive"])
                    m.emissive_intensity = st["ei"]
                    if isinstance(m, self.G.HemiPhysicalMaterial):
                        self.G.coat(m, st["finish"])
                    if m.normal_map is not None:
                        m.normal_scale = (st["ns"], -st["ns"])
                    if m.c2v_mode in (2, 3):
                        d = m.uniform_buffer.data
                        d["c2v_glass"], d["c2v_ior"], d["c2v_thick"] = st["trans"], st["ior"], st["thick"]
                        m.uniform_buffer.update_full()
                m.opacity = st["op"]
                if m.alpha_mode == "auto":
                    m.render_queue = 2550 if st["op"] >= 1 and m.map is None else 2600
                geo = st.get("geo")
                if geo and geo.get("data"):
                    it["tmpl"] = {k: decode(v) for k, v in geo["data"].items()}
                    it["inst_key"] = None
                    if it["kind"] == "primitive":
                        self.set_geometry(it, it["tmpl"])
                if it["kind"] == "instances":
                    self.instances(it, st["inst"])
                if m.wireframe != st["wire"]:
                    m.wireframe = st["wire"]
                if it["video"] and st.get("vf") is not None and st["vf"] != it["frame"]:
                    tex = m.map.texture
                    tex.data[...] = load_rgba(it["video"]["path"].format(i=st["vf"]))
                    tex.update_full()
                    it["frame"] = st["vf"]
                if st.get("toon"):
                    self.apply_toon(it["meshes"], st["toon"])
        self.apply_lights(state["lights"])
        self.apply_camera(state["camera"])
        if any(it["kind"] == "instances" for it in self.items):
            self.sort_see_through(state["camera"]["matrix"])
        self.sync_twins()

    def apply_parts(self, it: dict, parts: dict, tint, st: dict) -> None:
        gfx = self.G.gfx
        for k, rel in (parts.get("rel") or {}).items():
            node = it["nodes"].get(int(k))
            if node is not None:
                node.local.matrix = np.asarray(node.local.matrix) @ np.asarray(rel, np.float64).reshape(4, 4)
                it["touched"].add(int(k))
        for m in it["prims"].values():
            if not m.visible:
                m.visible = True
        for k, v in (parts.get("mat") or {}).items():
            m = it["prims"].get(k)
            if m is None:
                continue
            if v.get("vis") is False:
                m.visible = False
                continue
            mat = m.material
            if isinstance(mat, self.G.HemiPhysicalMaterial):
                self.G.coat(mat, {**mat._c2v_coat, **v})
            col, metal, rough, base_op, ca = mat._c2v_base
            c = np.asarray(v["color"]) if "color" in v else col
            if "tint" in v:
                c = c * np.asarray(v["tint"])
            elif tint is not None and "color" in v:
                c = c * tint
            mat.color = gfx.Color.from_physical(*c, ca)
            if "op" in v:
                mat.opacity = base_op * st["op"] * v["op"]
            if "emissive" in v and hasattr(mat, "emissive"):
                mat.emissive = gfx.Color.from_physical(*v["emissive"])
            if metal is not None:
                if "metalness" in v:
                    mat.metalness = v["metalness"]
                if "roughness" in v:
                    mat.roughness = v["roughness"]

    def apply_lights(self, L: dict) -> None:
        gfx = self.G.gfx
        sig = tuple(x["type"] for x in L["lights"])
        if sig != self.light_sig:
            for lo in self.lights_out:
                self.scene.remove(lo)
            self.lights_out = []
            for kind in sig:
                lo = {"directional": gfx.DirectionalLight, "point": gfx.PointLight, "spot": gfx.SpotLight}[kind]()
                lo.shadow.cull_mode = "none"
                self.scene.add(lo)
                self.lights_out.append(lo)
            self.light_sig = sig
        for lo, x in zip(self.lights_out, L["lights"]):
            lo.color = gfx.Color.from_physical(*x["color"])
            lo.intensity = x["intensity"]
            lo.local.position = tuple(x["position"])
            if lo.cast_shadow != x["cast_shadow"]:
                lo.cast_shadow = x["cast_shadow"]
            if hasattr(lo, "target"):
                lo.target.local.position = tuple(x["target"])
            if x["type"] in ("point", "spot"):
                lo.distance, lo.decay = x["range"], 2
            if x["type"] == "spot":
                lo.angle, lo.penumbra = x["angle"], x["penumbra"]
            lo.shadow.bias = 1e-5
            soft = [0.0] * 4
            if x["type"] == "directional":
                lo.shadow.camera.width = lo.shadow.camera.height = x["shadow_area"]
                lo.shadow.camera.depth_range = (0.05, 200)
                lo.shadow.bias = 1e-5 * min(x["shadow_area"] / 10, 1)
                soft[0] = 199.95 * math.tan(math.radians(x["radius"]) / 2) / x["shadow_area"]
            elif x["type"] == "spot":
                soft = [x["radius"] / (2 * math.tan(x["angle"])), 0.0, 0.5, (lo.distance * 10) or 500.0]
            lo.uniform_buffer.data["c2v_soft"] = soft
            if x["type"] == "point" and x["radius"] > 0 and x["cast_shadow"]:
                self.warn("a point light's radius gives hard shadows on the pygfx engine (engine raycast draws them soft)")
        amb = [*L["ambient"], 0.0]
        hr = np.asarray(L["hemi"], np.float32).reshape(3, 3)
        for m in self.std:
            d = m.uniform_buffer.data
            d["c2v_amb"] = amb
            d["c2v_hr"], d["c2v_hg"], d["c2v_hb"] = ([*hr[0], 0.0], [*hr[1], 0.0], [*hr[2], 0.0])
            m.uniform_buffer.update_full()
        rects = L.get("rects") or []
        if len(rects) > RECT_MAX:
            self.warn(f"{len(rects)} rect area lights: the pygfx engine draws the first {RECT_MAX} (engine raycast draws "
                      "all of them)")
        for m in self.pbr:
            d = m.uniform_buffer.data
            for i in range(RECT_MAX):
                x = rects[i] if i < len(rects) else None
                d[f"c2v_r{i}"] = np.array([[*x["center"], 0], [*x["ex"], 0], [*x["ey"], 0], [*x["radiance"], 0]],
                                          np.float32) if x else 0
            m.uniform_buffer.update_full()
        self.apply_env(L.get("env_map"))

    def warn(self, text: str) -> None:
        if text not in self.frame_warnings:
            self.frame_warnings.append(text)

    def surroundings(self, srcs: tuple, turn: float, blend: float) -> tuple[np.ndarray, np.ndarray]:
        if self.env_pair[0] != (srcs, turn):
            imgs = [load_env(src) for src in dict.fromkeys(srcs)]
            size = max(map(cube_size, imgs))
            self.env_pair = (srcs, turn), [(equirect_to_cube(img, size, turn), env_irradiance(img, turn).astype(np.float32)) for img in imgs]
        pair = self.env_pair[1]
        if blend == 0:
            self.env_pair = (None, None)
            return pair[0]
        (a, light), (b, other) = pair[0], pair[-1]
        return between(a, b, blend), light * np.float32(1 - blend) + other * np.float32(blend)

    def apply_env(self, e: dict | None) -> None:
        gfx = self.G.gfx
        srcs = next((it["env_maps"] for it in self.items if it["kind"] == "lights" and it.get("env_maps")), None)
        if e is None or srcs is None:
            return
        key = (tuple(srcs[i] for i in e["maps"]), round(e["rotation"], 6), e["blend"])
        if key != self.env_key:
            cube, irr = self.surroundings(*key[:2], e["blend"])
            size = cube.shape[1]
            tex = self.G.SentOnce(cube, dim=2, size=(size, size, 6), colorspace="srgb", generate_mipmaps=True)
            self.env, self.env_key = tex, key
            for m in self.pbr:
                m.env_map = tex
                d = m.uniform_buffer.data
                d["c2v_er"], d["c2v_eg"], d["c2v_eb"] = irr
                m.uniform_buffer.update_full()
            if self.env_bg is not None:
                self.scene.remove(self.env_bg)
                self.env_bg = None
        for m in self.pbr:
            m.env_map_intensity = e["intensity"]
        if self.env_bg is not None and not e["background"]:
            self.scene.remove(self.env_bg)
            self.env_bg = None
        if e["background"] and self.env_bg is None:
            self.env_bg = gfx.Background(None, gfx.BackgroundSkyboxMaterial(map=self.env))
            self.scene.add(self.env_bg)

    def apply_camera(self, c: dict) -> None:
        self.view = c
        self.cam.local.matrix = np.asarray(c["matrix"], np.float64).reshape(4, 4)
        self.cam.c2v = (c["fov"], c["ortho"], c["near"], c["far"])
        self.cam.flag_update()

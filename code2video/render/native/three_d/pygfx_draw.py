from __future__ import annotations

import math
import sys
from types import SimpleNamespace

import numpy as np

from . import lens as LN
from .pass_wgsl import AIR_MAX, OPEN, TONE
from .pygfx_build import decode


class Drawing:
    def backdrop(self, W: int, H: int):
        gfx, wgpu = self.G.gfx, self.G.wgpu
        if self.back is None or self.back.size[:2] != (W, H):
            self.back = gfx.Texture(dim=2, size=(W, H, 1), format="rgba16float", generate_mipmaps=True)
            self.back._wgpu_usage |= wgpu.TextureUsage.COPY_DST | wgpu.TextureUsage.TEXTURE_BINDING
            for m in self.pbr:
                if m.c2v_mode == 3:
                    m.c2v_back = self.back
        return self.back

    def encode(self, post: dict | None) -> None:
        self.G.gfx.renderers.wgpu.get_shared().uniform_buffer.data["c2v_out"] = \
            [1.0, post["exposure"], TONE.get(post["tone"], 5), OPEN if post["tone"] == "open" else 1.0] if post else [0.0] * 4

    def refracted(self, r, post: dict | None) -> None:
        from pygfx.renderers.wgpu.engine.mipmapsutil import generate_texture_mipmaps
        from pygfx.renderers.wgpu.engine.update import ensure_wgpu_object
        glass = [m for it in self.items if "holder" in it and it["holder"].visible for m in it["meshes"]
                 if m.visible and getattr(m.material, "c2v_mode", 0) == 3]
        self.encode(None if glass else post)
        if not glass:
            r.ren.render(self.scene, self.cam, flush=False)
            return
        for m in glass:
            m.visible = False
        r.ren.render(self.scene, self.cam, flush=False)
        dev = self.G.gfx.renderers.wgpu.get_shared().device
        src = r.ren._blender.get_texture("color")
        back = self.backdrop(src.size[0], src.size[1])
        enc = dev.create_command_encoder()
        enc.copy_texture_to_texture({"texture": src}, {"texture": ensure_wgpu_object(back)}, (src.size[0], src.size[1], 1))
        dev.queue.submit([enc.finish()])
        generate_texture_mipmaps(back)
        self.encode(post)
        if post:
            r.ren.render(self.scene, self.cam, flush=False, clear=True)
        rest = [m for it in self.items for m in it.get("meshes", ()) if m.visible]
        rest += [self.env_bg] if self.env_bg is not None else []
        for m in rest:
            m.visible = False
        for m in glass:
            m.visible = True
        try:
            r.ren.render(self.scene, self.cam, flush=False)
        finally:
            for m in rest:
                m.visible = True

    def turned(self, cam: dict | None, R=None, wide: float = 0) -> None:
        d = self.G.gfx.renderers.wgpu.get_shared().uniform_buffer.data
        turn = np.eye(4, dtype=np.float32)
        if cam:
            turn[:3, :3] = np.asarray(R).T
        d["c2v_turn"] = turn
        d["c2v_lens"] = [cam["fov"], wide, 0, 0] if cam else [0.0] * 4

    def shoot(self, r, paint, spill: bool = False, pick: bool = False) -> None:
        cam = self.view
        if cam["circle"] is None:
            return paint(r)
        w, h = r.ren.logical_size
        glass = any(getattr(m, "c2v_mode", 0) == 3 for it in self.items if "holder" in it and it["holder"].visible
                    for m in it.get("mats", ()))
        ps = r.ren.pixel_scale * LN.SHARP
        faces = LN.faces(cam, w, h, spill, glass)
        sizes = LN.sizes([rect for _, rect in faces], cam, h, ps)
        self.views = {s: self.views.get(s) or self.make_renderer(*s) for s in {(*s, ps) for s in sizes}}
        r.ren._blender.ensure_target_size(r.ren.physical_size)
        r.ren._name_of_texture_with_effects = None
        main = np.asarray(cam["matrix"], np.float64).reshape(4, 4)
        try:
            for i, ((R, rect), size) in enumerate(zip(faces, sizes)):
                v = self.views[(*size, ps)]
                m = main.copy()
                m[:3, :3] = main[:3, :3] @ R
                self.cam.local.matrix = m
                self.cam.face = rect
                self.cam.flag_update()
                self.turned(cam, R, w * ps)
                self.sort_see_through(m)
                paint(v)
                v.ren._renders_since_last_flush = 0
                self.resample.draw(v.ren._blender, r.ren._blender, cam, R, rect, i == 0, pick)
        finally:
            self.cam.face = None
            self.turned(None)
            self.apply_camera(cam)

    def renderer(self, w: int, h: int, k: int, role: str = "main", deep: bool = False):
        key = (w, h, k, role, deep)
        r = self.renderers.get(key)
        if r is None:
            if len(self.renderers) >= 4:
                self.renderers.pop(next(iter(self.renderers)))
            r = self.renderers[key] = self.make_renderer(w, h, k, deep)
        return r

    def make_renderer(self, w: int, h: int, k: float, deep: bool = False) -> SimpleNamespace:
        gfx, wgpu = self.G.gfx, self.G.wgpu
        target = gfx.Texture(dim=2, size=(w, h, 1), format="rgba16float" if deep else "rgba8unorm")
        target._wgpu_usage |= wgpu.TextureUsage.COPY_SRC
        ren = gfx.WgpuRenderer(target, pixel_scale=k, ppaa="none", color_precision="float16", enable_events=False)
        ren.sort_objects = True
        ren._blender.texture_info["pick"]["usage"] |= wgpu.TextureUsage.TEXTURE_BINDING
        return SimpleNamespace(ren=ren, target=target, passes=None)

    def hybrid_lights(self, state: dict) -> list[int]:
        mode = state.get("skin_shadow", "auto")
        if not state.get("shadows") or mode == "off":
            return []
        if mode == "auto" and not any((it.get("deforms") or it.get("rays")) and st and st["vis"] and st["cast"]
                                      for it, st in zip(self.items, state["objects"])):
            return []
        return [i for i, x in enumerate(state["lights"]["lights"]) if x["cast_shadow"]]

    def render(self, state: dict, w: int, h: int, out: np.ndarray | None = None,
               shadows_off: list[int] | None = None) -> np.ndarray:
        from pygfx.renderers.wgpu.engine.update import ensure_wgpu_object
        post = state["post"]
        k = int(post["k"])
        deep = bool(post.get("deep"))
        r = self.renderer(w, h, k, deep=deep)
        dof = state["camera"].get("dof")
        bloom = state.get("bloom")
        rows = decode(state["particles"]) if state.get("particles") else None
        under = dof or rows is not None or bloom
        self.post.configure(k, [0.0] * 4 if under else post["background"])
        self.tone.configure(post["tone"], post["exposure"], post["under"] if under else None)
        r.ren._output_pass = self.post
        if dof:
            self.bokeh.configure(dof, state["camera"])
        sparks = rows is not None and len(rows) > 0
        if sparks:
            c = state["camera"]
            self.sparks.data = rows
            self.sparks.cam = [c["near"], c["far"], 0.0 if c["ortho"] else 1.0, 0.0]
        if bloom:
            self.bloom.cfg = bloom
        hy = [] if shadows_off is not None else self.hybrid_lights(state)
        for i in hy + list(shadows_off or ()):
            self.lights_out[i].cast_shadow = False
        air, ao = state.get("air"), state.get("ao")
        lens = state["camera"]["circle"] is not None
        enc = None if under or air or ao else post
        if air or ao:
            c = state["camera"]
            top = c["ortho"] if c["ortho"] else c["near"] * math.tan(c["fov"] / 2)
            fn = self.G.la.mat_orthographic if c["ortho"] else self.G.la.mat_perspective
            inv = np.linalg.inv(np.asarray(fn(-top * w / h, top * w / h, top, -top, c["near"], c["far"],
                                              depth_range=(0, 1)), np.float64))
            if len((air or {}).get("volumes") or []) > AIR_MAX:
                self.warn(f"{len(air['volumes'])} spot lights with volume: the first {AIR_MAX} get a light shaft")
            if air:
                self.air.configure(air, inv, c)
            if ao:
                self.ao.configure(ao, inv, c, h * k)
        r.ren.effect_passes = ([self.ao] if ao else []) + ([self.air] if air else []) + ([self.bokeh] if dof else []) + \
            ([self.sparks] if sparks else []) + ([self.bloom] if bloom else []) + ([] if enc else [self.tone]) + \
            ([self.mask] if lens else [])
        if lens:
            self.mask._uniform_data["radius"] = LN.reach(state["camera"])
        spill = bool(dof or bloom or ao)
        if hy:
            self.shoot(r, lambda v: self.refracted(v, None), spill)
            self.trace_shadows(state, w, h, k, r, hy)
            r.ren._renders_since_last_flush = 0
        self.shoot(r, lambda v: self.refracted(v, enc), spill)
        r.ren.flush()
        self.encode(None)
        dev = self.G.gfx.renderers.wgpu.get_shared().device
        data = dev.queue.read_texture({"texture": ensure_wgpu_object(r.target), "mip_level": 0, "origin": (0, 0, 0)},
                                      {"offset": 0, "bytes_per_row": (8 if deep else 4) * w, "rows_per_image": h}, (w, h, 1))
        img = np.frombuffer(data, np.uint8).reshape(h, 2 * w if deep else w, 4)
        if out is not None:
            out[...] = img
            return out
        return img.copy()

    def gpu_texture(self, name: str, W: int, H: int, fmt):
        wgpu = self.G.wgpu
        key = (name, W, H, fmt)
        t = self.textures.get(key)
        if t is None:
            self.textures = {k: v for k, v in self.textures.items() if k[1:3] == (W, H)}
            dev = self.G.gfx.renderers.wgpu.get_shared().device
            t = self.textures[key] = dev.create_texture(
                size=(W, H, 1), format=fmt, usage=wgpu.TextureUsage.RENDER_ATTACHMENT | wgpu.TextureUsage.COPY_SRC
                | wgpu.TextureUsage.COPY_DST | wgpu.TextureUsage.TEXTURE_BINDING)
        return t

    def copy_color(self, r, name: str):
        wgpu = self.G.wgpu
        dev = self.G.gfx.renderers.wgpu.get_shared().device
        src = r.ren._blender.get_texture("color")
        dst = self.gpu_texture(name, src.size[0], src.size[1], src.format)
        enc = dev.create_command_encoder()
        enc.copy_texture_to_texture({"texture": src}, {"texture": dst}, (src.size[0], src.size[1], 1))
        dev.queue.submit([enc.finish()])
        return dst

    def sample_depth(self, r, cam: dict) -> np.ndarray:
        wgpu = self.G.wgpu
        dev = self.G.gfx.renderers.wgpu.get_shared().device
        bl = r.ren._blender
        W, H = bl.get_texture("color").size[:2]
        tgt = self.gpu_texture("depth", W, H, wgpu.TextureFormat.r32float)
        self.depth_copy._set_template_var(k=1, persp=cam.get("ortho") is None)
        self.depth_copy._uniform_data["near"], self.depth_copy._uniform_data["far"] = cam["near"], cam["far"]
        enc = dev.create_command_encoder()
        self.depth_copy.render(enc, bl.get_texture_view("color", wgpu.TextureUsage.TEXTURE_BINDING),
                               bl.get_texture_view("depth_stencil", wgpu.TextureUsage.TEXTURE_BINDING),
                               tgt.create_view())
        dev.queue.submit([enc.finish()])
        return np.frombuffer(dev.queue.read_texture({"texture": tgt, "mip_level": 0, "origin": (0, 0, 0)},
                                                    {"offset": 0, "bytes_per_row": 4 * W, "rows_per_image": H},
                                                    (W, H, 1)), np.float32).reshape(H, W)

    def without_light(self, w: int, h: int, k: int, i: int, name: str):
        r = self.renderer(w, h, k, "aux")
        d = self.lights_out[i].uniform_buffer
        keep = float(d.data["c2v_soft"][1])
        d.data["c2v_soft"][1] = -1.0
        d.update_full()
        try:
            r.ren.effect_passes = []
            self.shoot(r, lambda v: v.ren.render(self.scene, self.cam, flush=False, clear=True), True)
        finally:
            d.data["c2v_soft"][1] = keep
            d.update_full()
            r.ren._renders_since_last_flush = 0
        return self.copy_color(r, name)

    def skin_shadow(self):
        if self.skin is None:
            from .skin_shadow import SkinShadow
            self.skin = SkinShadow(self.desc)
            if not self.skin.A.kitchen:
                from ..raycast import kitchen_warning
                self.frame_warnings.append(kitchen_warning("3D shadows of skinned meshes"))
            self.frame_warnings += self.skin.rc.warnings
        return self.skin

    def trace_shadows(self, state: dict, w: int, h: int, k: int, r, lights: list[int]) -> None:
        wgpu, gfx = self.G.wgpu, self.G.gfx
        from pygfx.renderers.wgpu.engine.update import ensure_wgpu_object
        z = self.sample_depth(r, state["camera"])
        H, W = z.shape
        vis = self.skin_shadow().visibility(state, z, k, lights)
        sys.modules["torch"].cuda.empty_cache()
        if self.rays is None or self.rays.size != (W, H, len(lights)):
            self.rays = gfx.Texture(dim=2, size=(W, H, len(lights)), format="r8unorm")
            self.rays._wgpu_usage |= wgpu.TextureUsage.COPY_DST | wgpu.TextureUsage.TEXTURE_BINDING
            for m in self.std:
                m.c2v_rays = self.rays
        gfx.renderers.wgpu.get_shared().device.queue.write_texture(
            {"texture": ensure_wgpu_object(self.rays), "mip_level": 0, "origin": (0, 0, 0)}, np.stack(vis),
            {"offset": 0, "bytes_per_row": W, "rows_per_image": H}, (W, H, len(lights)))
        for j, i in enumerate(lights):
            self.lights_out[i].uniform_buffer.data["c2v_soft"][1] = j + 1

    def light(self, state: dict, w: int, h: int, i: int) -> np.ndarray:
        k = int(state["post"]["k"])
        r = self.renderer(w, h, k)
        self.lights_out[i].cast_shadow = False
        r.ren.effect_passes = []
        self.shoot(r, lambda v: v.ren.render(self.scene, self.cam, flush=False, clear=True), True)
        r.ren._renders_since_last_flush = 0
        full = self.copy_color(r, "full")
        minus = self.without_light(w, h, k, i, "minus0")
        dev = self.G.gfx.renderers.wgpu.get_shared().device
        W, H = full.size[:2]
        rd = lambda t: np.frombuffer(dev.queue.read_texture(  # noqa: E731
            {"texture": t, "mip_level": 0, "origin": (0, 0, 0)}, {"offset": 0, "bytes_per_row": 8 * W,
                                                                  "rows_per_image": H}, (W, H, 1)),
            np.float16).reshape(H, W, 4).astype(np.float32)
        d = rd(full) - rd(minus)
        return d[..., :3].reshape(h, k, w, k, 3).mean((1, 3)).astype(np.float32)

    def passes(self, state: dict, w: int, h: int, names: list[str]) -> dict:
        from pygfx.renderers.wgpu.engine.update import ensure_wgpu_object
        gfx, wgpu = self.G.gfx, self.G.wgpu
        dev = gfx.renderers.wgpu.get_shared().device
        r = self.renderer(w, h, 1)
        cam = state["camera"]
        out = {}
        shown = [(t, t.visible) for _, t in self.twin_meshes]
        for t, _ in shown:
            t.visible = False
        r.ren.effect_passes = []
        self.post.configure(1, [0.0] * 4)
        r.ren._output_pass = self.post
        pick = "object_id" in names
        mats = [(m, m.pick_write) for it in self.items for m in it.get("mats", ())] if pick else []
        for m, _ in mats:
            m.pick_write = True
        paint = lambda v: v.ren.render(self.scene, self.cam, flush=False, clear=True)  # noqa: E731
        try:
            self.shoot(r, paint, pick=pick)
        finally:
            for m, keep in mats:
                m.pick_write = keep
        bl = r.ren._blender
        if "depth" in names:
            tgt = dev.create_texture(size=(w, h, 1), format=wgpu.TextureFormat.rgba32float,
                                     usage=wgpu.TextureUsage.RENDER_ATTACHMENT | wgpu.TextureUsage.COPY_SRC)
            self.depth_copy._set_template_var(k=1, persp=cam.get("ortho") is None)
            self.depth_copy._uniform_data["near"], self.depth_copy._uniform_data["far"] = cam["near"], cam["far"]
            enc = dev.create_command_encoder()
            self.depth_copy.render(enc, bl.get_texture_view("color", wgpu.TextureUsage.TEXTURE_BINDING),
                                   bl.get_texture_view("depth_stencil", wgpu.TextureUsage.TEXTURE_BINDING),
                                   tgt.create_view())
            dev.queue.submit([enc.finish()])
            d = np.frombuffer(dev.queue.read_texture({"texture": tgt, "mip_level": 0, "origin": (0, 0, 0)},
                                                     {"offset": 0, "bytes_per_row": 16 * w, "rows_per_image": h},
                                                     (w, h, 1)), np.float32).reshape(h, w, 4)
            out["depth"] = np.where(d[..., 1] >= 1.0, np.inf, d[..., 0]).astype(np.float32)
        if pick:
            p = np.frombuffer(dev.queue.read_texture({"texture": bl.get_texture("pick"), "mip_level": 0,
                                                      "origin": (0, 0, 0)},
                                                     {"offset": 0, "bytes_per_row": 8 * w, "rows_per_image": h},
                                                     (w, h, 1)), np.uint16).reshape(h, w, 4)
            wid = (p[..., 0].astype(np.int64) | (p[..., 1].astype(np.int64) << 16)) & 0xFFFFF
            ids = np.full((h, w), -1, np.int32)
            for it in self.items:
                for m in it.get("meshes", ()):
                    ids[wid == m.id] = it["index"]
            out["object_id"] = ids
        if "normal" in names:
            keep = []
            for it in self.items:
                for m in it.get("meshes", ()):
                    keep.append((m, m.material))
                    m.material = gfx.MeshNormalMaterial(side=getattr(m.material, "side", "both"))
            try:
                self.shoot(r, paint)
                c = np.frombuffer(dev.queue.read_texture({"texture": bl.get_texture("color"), "mip_level": 0,
                                                          "origin": (0, 0, 0)},
                                                         {"offset": 0, "bytes_per_row": 8 * w, "rows_per_image": h},
                                                         (w, h, 1)), np.float16).reshape(h, w, 4).astype(np.float32)
            finally:
                for m, mat in keep:
                    m.material = mat
            n = c[..., :3] * 2 - 1
            n /= np.maximum(np.linalg.norm(n, axis=-1, keepdims=True), 1e-6)
            n[c[..., 3] <= 0] = 0
            out["normal"] = n.astype(np.float32)
        if cam["circle"] is not None:
            dark = ~LN.lit(cam, w, h, *np.meshgrid(np.arange(w) + 0.5, np.arange(h) + 0.5))
            for name, a in out.items():
                a[dark] = {"depth": np.inf, "object_id": -1, "normal": 0}[name]
        for t, v in shown:
            t.visible = v
        r.ren.flush()
        return out

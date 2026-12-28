from __future__ import annotations

import math

import numpy as np
import pygfx as gfx
import wgpu
from pygfx.renderers.wgpu.engine.effectpasses import EffectPass, FullQuadPass

from . import lens as LN
from .pass_wgsl import (AIR_MAX, AIR_STEPS, AIR_WGSL, AO_APPLY_WGSL, AO_RAW_WGSL, AVG_WGSL, BLOOM_SCALES, BLUR_WGSL,
                        BOKEH_WGSL, BRIGHT_WGSL, COPY_WGSL, DOWN_WGSL, MIX_WGSL, OPEN, PARTICLE_BLEND, PARTICLE_WGSL, TONE,
                        TONE_WGSL, bloom_plan)


class TonePass(EffectPass):
    USES_DEPTH = True
    uniform_type = dict(EffectPass.uniform_type, exposure="f4", under="4xf4")
    wgsl = TONE_WGSL

    def configure(self, tone: str, exposure: float, under=None):
        self._set_template_var(tone=TONE.get(tone, 5), tone_all=under is not None, top=OPEN if tone == "open" else 1.0)
        self._uniform_data["exposure"] = float(exposure)
        self._uniform_data["under"] = under if under is not None else [0.0] * 4


class AirPass(EffectPass):
    USES_DEPTH = True
    uniform_type = dict(EffectPass.uniform_type, inv_proj="4x4xf4", cam="4x4xf4", lens="4xf4", fog="4xf4",
                        fog_range="4xf4", vpos=f"{AIR_MAX}*4xf4", vdir=f"{AIR_MAX}*4xf4", vcol=f"{AIR_MAX}*4xf4",
                        vrange=f"{AIR_MAX}*4xf4")
    wgsl = AIR_WGSL

    def configure(self, air: dict, inv_proj, cam: dict):
        vols = (air.get("volumes") or [])[:AIR_MAX]
        self._set_template_var(n=len(vols), steps=AIR_STEPS, lens=cam["circle"] is not None)
        u = self._uniform_data
        u["inv_proj"] = np.asarray(inv_proj, np.float32).T
        u["cam"] = np.asarray(cam["matrix"], np.float32).reshape(4, 4).T
        u["lens"] = [cam["fov"], cam["near"], cam["far"], 0]
        fog = air.get("fog")
        u["fog"] = [*fog["color"], 1.0] if fog else [0.0] * 4
        u["fog_range"] = [fog["near"], fog["far"], 0, 0] if fog else [0.0] * 4
        for k in ("vpos", "vdir", "vcol", "vrange"):
            u[k] = np.zeros((AIR_MAX, 4), np.float32)
        for i, v in enumerate(vols):
            u["vpos"][i] = [*v["position"], v["density"]]
            u["vdir"][i] = [*v["direction"], v["cos_outer"]]
            u["vcol"][i] = [*v["color"], v["cos_inner"]]
            u["vrange"][i] = [v["reach"], v["cutoff"], v["radius"], 0]


class PostPass(EffectPass):
    uniform_type = dict(EffectPass.uniform_type, background="4xf4")
    wgsl = AVG_WGSL

    def __init__(self):
        super().__init__()
        self.gamma = 1.0

    def configure(self, k: int, background):
        self._set_template_var(k=int(k))
        self._uniform_data["background"] = background


class BokehPass(EffectPass):
    USES_DEPTH = True
    uniform_type = dict(EffectPass.uniform_type, focus="f4", aperture="f4", maxblur="f4", near="f4", far="f4",
                        aspect="f4")
    wgsl = BOKEH_WGSL

    def configure(self, dof: dict, cam: dict):
        self._set_template_var(persp=cam.get("ortho") is None)
        for k in ("focus", "aperture", "maxblur"):
            self._uniform_data[k] = float(dof[k])
        self._uniform_data["near"], self._uniform_data["far"] = cam["near"], cam["far"]
        self._uniform_data["aspect"] = float(cam["aspect"])


class LensMask(EffectPass):
    uniform_type = dict(EffectPass.uniform_type, radius="f4")
    wgsl = LN.MASK_WGSL


class LensResample:
    def __init__(self):
        self.dev = gfx.renderers.wgpu.get_shared().device
        self.pipes: dict = {}
        self.smp = self.dev.create_sampler(min_filter="linear", mag_filter="linear")

    def pipe(self, pick: bool):
        if pick not in self.pipes:
            mod = self.dev.create_shader_module(code=LN.resample_wgsl(pick))
            self.pipes[pick] = self.dev.create_render_pipeline(
                layout=wgpu.AutoLayoutMode.auto, vertex={"module": mod, "entry_point": "vs_main", "buffers": []},
                primitive={"topology": "triangle-list"},
                depth_stencil={"format": "depth32float", "depth_write_enabled": True, "depth_compare": "always"},
                fragment={"module": mod, "entry_point": "fs_main",
                          "targets": [{"format": "rgba16float"}] + ([{"format": "rgba16uint"}] if pick else [])})
        return self.pipes[pick]

    def draw(self, src, dst, cam: dict, R, rect, clear: bool, pick: bool) -> None:
        use, names = wgpu.TextureUsage, ("color", "pick") if pick else ("color",)
        turn = np.eye(4)
        turn[:3, :3] = R
        data = np.array([cam["fov"], cam["near"], cam["far"], 0, *rect, *dst.size, *src.size, *turn.reshape(-1)],
                        np.float32)
        buf = self.dev.create_buffer_with_data(data=data, usage=wgpu.BufferUsage.UNIFORM)
        pipe = self.pipe(pick)
        tex = [src.get_texture_view(n, use.TEXTURE_BINDING) for n in ("color", "depth_stencil", *names[1:])]
        group = self.dev.create_bind_group(layout=pipe.get_bind_group_layout(0), entries=[
            {"binding": 0, "resource": {"buffer": buf, "offset": 0, "size": buf.size}},
            {"binding": 1, "resource": self.smp}, *({"binding": 2 + i, "resource": t} for i, t in enumerate(tex))])
        view = lambda n: dst.get_texture_view(n, use.RENDER_ATTACHMENT, create_if_not_exist=True)  # noqa: E731
        load = "clear" if clear else "load"
        enc = self.dev.create_command_encoder()
        rp = enc.begin_render_pass(
            color_attachments=[{"view": view(n), "resolve_target": None, "load_op": load, "store_op": "store",
                                "clear_value": (0, 0, 0, 0)} for n in names],
            depth_stencil_attachment={"view": view("depth_stencil"), "depth_clear_value": 1.0, "depth_load_op": load,
                                      "depth_store_op": "store"})
        rp.set_pipeline(pipe)
        rp.set_bind_group(0, group)
        rp.draw(3)
        rp.end()
        self.dev.queue.submit([enc.finish()])


class DepthCopy(EffectPass):
    USES_DEPTH = True
    blend_state = None
    uniform_type = dict(EffectPass.uniform_type, near="f4", far="f4")
    wgsl = """
@fragment
fn fs_main(varyings: Varyings) -> @location(0) vec4<f32> {
    let p = vec2<i32>(varyings.position.xy) * {{ k }} + vec2<i32>({{ k }} / 2);
    let d = textureLoad(depthTex, p, 0);
    let n = u_effect.near;
    let f = u_effect.far;
    $$ if persp
    let z = -(n * f / ((f - n) * d - f));
    $$ else
    let z = d * (f - n) + n;
    $$ endif
    return vec4<f32>(select(z, 0.0, d >= 1.0), d, 0.0, 1.0);
}
"""


class AoRaw(EffectPass):
    USES_DEPTH = True
    uniform_type = dict(EffectPass.uniform_type, inv_proj="4x4xf4", lens="4xf4", radius="f4", strength="f4",
                        pscale="f4", maxpx="f4")
    wgsl = AO_RAW_WGSL


class AoPass(EffectPass):
    USES_DEPTH = True
    uniform_type = AoRaw.uniform_type
    wgsl = AO_APPLY_WGSL

    def __init__(self):
        super().__init__()
        self.raw = AoRaw()
        self.tex = None

    def configure(self, ao: dict, inv_proj, cam: dict, h: int):
        lens = cam["circle"] is not None
        top = cam["ortho"] if cam["ortho"] else cam["fov"] / 2 if lens else math.tan(cam["fov"] / 2)
        self._set_template_var(lens=lens)
        self.raw._set_template_var(lens=lens)
        for u in (self._uniform_data, self.raw._uniform_data):
            u["lens"] = [cam["fov"], cam["near"], cam["far"], 0]
            u["inv_proj"] = np.asarray(inv_proj, np.float32).T
            u["radius"], u["strength"] = ao["radius"], ao["strength"]
            u["pscale"], u["maxpx"] = 0.5 * h / top, 0.1 * h
        self.raw._set_template_var(persp=cam["ortho"] is None)

    def render(self, command_encoder, color_tex, depth_tex, target_tex):
        size = color_tex.texture.size
        if self.tex is None or self.tex.size != size:
            self.tex = self._device.create_texture(
                size=size, format=wgpu.TextureFormat.r16float,
                usage=wgpu.TextureUsage.RENDER_ATTACHMENT | wgpu.TextureUsage.TEXTURE_BINDING)
        view = self.tex.create_view()
        self.raw.render(command_encoder, color_tex, depth_tex, view)
        FullQuadPass.render(self, command_encoder, colorTex=color_tex, depthTex=depth_tex, aoTex=view,
                            targetTex=target_tex)


class ParticlePass(EffectPass):
    USES_DEPTH = True
    wgsl = COPY_WGSL

    def __init__(self):
        super().__init__()
        self.data = np.zeros((0, 12), np.float32)
        self.cam = [0.1, 1000.0, 1.0, 0.0]
        self.pipes: dict = {}
        self.ubuf = self._device.create_buffer(size=32, usage=wgpu.BufferUsage.UNIFORM | wgpu.BufferUsage.COPY_DST)

    def pipe(self, fmt):
        if fmt not in self.pipes:
            mod = self._device.create_shader_module(code=PARTICLE_WGSL)
            self.pipes[fmt] = self._device.create_render_pipeline(
                layout=wgpu.AutoLayoutMode.auto, vertex={"module": mod, "entry_point": "vs_main", "buffers": []},
                primitive={"topology": "triangle-list"},
                fragment={"module": mod, "entry_point": "fs_main",
                          "targets": [{"format": fmt, "blend": PARTICLE_BLEND}]})
        return self.pipes[fmt]

    def render(self, command_encoder, color_tex, depth_tex, target_tex):
        FullQuadPass.render(self, command_encoder, colorTex=color_tex, targetTex=target_tex)
        dev = self._device
        pipe = self.pipe(target_tex.texture.format)
        w, h = target_tex.texture.size[:2]
        dev.queue.write_buffer(self.ubuf, 0, np.array([w, h, 0, 0, *self.cam], np.float32))
        buf = dev.create_buffer_with_data(data=np.ascontiguousarray(self.data, np.float32),
                                          usage=wgpu.BufferUsage.STORAGE)
        group = dev.create_bind_group(layout=pipe.get_bind_group_layout(0), entries=[
            {"binding": 0, "resource": {"buffer": self.ubuf, "offset": 0, "size": 32}},
            {"binding": 1, "resource": {"buffer": buf, "offset": 0, "size": buf.size}},
            {"binding": 2, "resource": depth_tex}])
        rp = command_encoder.begin_render_pass(color_attachments=[
            {"view": target_tex, "resolve_target": None, "load_op": "load", "store_op": "store"}])
        rp.set_pipeline(pipe)
        rp.set_bind_group(0, group)
        rp.draw(6, len(self.data))
        rp.end()


class BloomBright(EffectPass):
    uniform_type = dict(EffectPass.uniform_type, threshold="f4")
    wgsl = BRIGHT_WGSL


class BloomDown(EffectPass):
    wgsl = DOWN_WGSL


class BloomBlur(EffectPass):
    uniform_type = dict(EffectPass.uniform_type, dx="f4", dy="f4", sigma="f4", taps="f4")
    wgsl = BLUR_WGSL


class BloomPass(EffectPass):
    uniform_type = dict(EffectPass.uniform_type, strength="f4", s0="f4", s1="f4", s2="f4", s3="f4", s4="f4")
    wgsl = MIX_WGSL

    def __init__(self):
        super().__init__()
        self.bright, self.down = BloomBright(), BloomDown()
        self.blurs = [BloomBlur() for _ in range(2 * BLOOM_SCALES)]
        self.cfg = {"strength": 0.0, "threshold": 1.0, "radius": 0.04}
        self.tex: dict = {}
        self.size = None

    def target(self, name: str, size):
        if name not in self.tex:
            self.tex[name] = self._device.create_texture(
                size=(*size, 1), format=wgpu.TextureFormat.rgba16float,
                usage=wgpu.TextureUsage.RENDER_ATTACHMENT | wgpu.TextureUsage.TEXTURE_BINDING)
        return self.tex[name].create_view()

    def render(self, command_encoder, color_tex, depth_tex, target_tex):
        W, H = color_tex.texture.size[:2]
        sizes, scales = bloom_plan(W, H, self.cfg["radius"])
        if self.size != (W, H, tuple(scales)):
            self.tex, self.size = {}, (W, H, tuple(scales))
        self.bright._uniform_data["threshold"] = self.cfg["threshold"]
        pyr = [self.target("p0", sizes[0])]
        FullQuadPass.render(self.bright, command_encoder, colorTex=color_tex, targetTex=pyr[0])
        for lv in range(1, len(sizes)):
            pyr.append(self.target(f"p{lv}", sizes[lv]))
            FullQuadPass.render(self.down, command_encoder, srcTex=pyr[lv - 1], targetTex=pyr[lv])
        outs = {}
        for j, (lv, sig, taps) in enumerate(scales):
            tmp, out = self.target(f"t{j}", sizes[lv]), self.target(f"b{j}", sizes[lv])
            for blur, src, dst, d in ((self.blurs[2 * j], pyr[lv], tmp, (1, 0)),
                                      (self.blurs[2 * j + 1], tmp, out, (0, 1))):
                u = blur._uniform_data
                u["dx"], u["dy"], u["sigma"], u["taps"] = d[0], d[1], sig, taps
                FullQuadPass.render(blur, command_encoder, srcTex=src, targetTex=dst)
            outs[f"b{j}Tex"] = out
            self._uniform_data[f"s{j}"] = 2.0 ** (lv + 1)
        self._uniform_data["strength"] = self.cfg["strength"]
        FullQuadPass.render(self, command_encoder, colorTex=color_tex, **outs, targetTex=target_tex)

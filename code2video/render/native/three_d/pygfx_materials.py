from __future__ import annotations

import math
from functools import lru_cache

import numpy as np
import pygfx as gfx
from pygfx.renderers.wgpu import Binding, GfxSampler, GfxTextureView, load_wgsl, register_wgpu_render_function
from pygfx.renderers.wgpu.shaders.meshshader import MeshPhongShader, MeshPhysicalShader, MeshStandardShader
from pygfx.utils import array_from_shadertype

from . import coat_wgsl as CW
from . import lens as LN
from .gpu import PINS
from .mesh_wgsl import (DIRECT_CALL, ENV_IRRADIANCE, FACET_WGSL, FRAG_ANCHOR, HEMI_ANCHOR, LIGHT_INFO, MODE_OUT, OUT_ANCHOR,
                        PREMUL_OUT, PUNCTUAL_INC, RAYS_WGSL, RECT_MAX, RECT_WGSL, REFLECTED_ANCHOR, SHADED, SHADOW_ANCHOR,
                        SOFT_CALLS, SOFT_WGSL, TOON_INDIRECT, TOON_OUT, TOON_PUNCTUAL, TOON_UNIFORMS, TOON_WGSL)

hemi_code = (HEMI_ANCHOR + "\n        irradiance += u_material.c2v_amb.rgb + vec3<f32>(dot(geometry.normal, "
             "u_material.c2v_hr.xyz), dot(geometry.normal, u_material.c2v_hg.xyz), dot(geometry.normal, "
             "u_material.c2v_hb.xyz));")
hemi_uniforms = dict(c2v_amb="4xf4", c2v_hr="4xf4", c2v_hg="4xf4", c2v_hb="4xf4")
env_uniforms = dict(c2v_er="4xf4", c2v_eg="4xf4", c2v_eb="4xf4")
rect_uniforms = {f"c2v_r{i}": "4x4xf4" for i in range(RECT_MAX)}
rect_call = "".join(f"\n        c2v_rect(u_material.c2v_r{i}, geometry, material, &reflected_light);"
                    for i in range(RECT_MAX))
coat_call = "".join(f"\n        c2v_rect_coat(u_material.c2v_r{i}, geometry, material);" for i in range(RECT_MAX))
rect_call += "\n        $$ if USE_CLEARCOAT is defined" + coat_call + "\n        $$ endif"


def patch(code: str, rects: bool) -> str:
    for anchor in (HEMI_ANCHOR, FRAG_ANCHOR, REFLECTED_ANCHOR, PUNCTUAL_INC, OUT_ANCHOR, "out.color = out_color;",
                   *TOON_INDIRECT):
        if anchor not in code:
            raise RuntimeError("pygfx's mesh shader changed: the light patches do not apply "
                               f"(pygfx {gfx.__version__}; the pack is pinned to {PINS['pygfx']}x)")
    code = code.replace(HEMI_ANCHOR, (rect_call + "\n        " if rects else "") + hemi_code)
    punctual = load_wgsl("light_punctual.wgsl")
    if punctual.count(SHADOW_ANCHOR) != 3 or not all(k in punctual for k in SOFT_CALLS):
        raise RuntimeError(f"pygfx's light_punctual.wgsl changed: the shadow patches do not apply "
                           f"(pygfx {gfx.__version__}; the pack is pinned to {PINS['pygfx']}x)")
    for k, v in SOFT_CALLS.items():
        punctual = punctual.replace(k, v)
    for k, v in LIGHT_INFO.items():
        if v not in punctual:
            raise RuntimeError(f"pygfx's light_punctual.wgsl changed: the shadow patches do not apply "
                               f"(pygfx {gfx.__version__}; the pack is pinned to {PINS['pygfx']}x)")
        punctual = punctual.replace(v, v + SHADED.format(k=k))
    code = code.replace(FRAG_ANCHOR, LN.OUTLINE_WGSL + RAYS_WGSL + SOFT_WGSL + FRAG_ANCHOR, 1).replace(REFLECTED_ANCHOR, FACET_WGSL + REFLECTED_ANCHOR)
    if not rects:
        return code.replace(PUNCTUAL_INC, punctual)
    if punctual.count(DIRECT_CALL) != 3:
        raise RuntimeError(f"pygfx's light_punctual.wgsl changed: the toon patch does not apply "
                           f"(pygfx {gfx.__version__}; the pack is pinned to {PINS['pygfx']}x)")
    for k, v in TOON_PUNCTUAL.items():
        punctual = punctual.replace(k, v)
    for k, v in TOON_INDIRECT.items():
        code = code.replace(k, v)
    code = code.replace(PUNCTUAL_INC, punctual.replace(SHADOW_ANCHOR, SHADOW_ANCHOR + " c2v_shadow *= shadow;"))
    code = code.replace(REFLECTED_ANCHOR, "var c2v_shadow = 1.0;\n    var c2v_sh = 1.0;\n    " + REFLECTED_ANCHOR)
    out = MODE_OUT.replace("$$ else\n    let out_color = vec4<f32>(physical_color",
                           TOON_OUT + "$$ else\n    let out_color = vec4<f32>(physical_color")
    code = code.replace(OUT_ANCHOR, out + PREMUL_OUT).replace("out.color = out_color;", "out.color = c2v_out;")
    code = code.replace(FRAG_ANCHOR, TOON_WGSL + FRAG_ANCHOR, 1)
    inc = "{$ include 'pygfx.light_pbr.wgsl' $}"
    pbr = load_wgsl("light_pbr.wgsl")
    old = "return srgb2physical(envMapColor_srgb.rgb) * u_material.env_map_intensity * PI;"
    code, pbr = CW.swapped(code, CW.MESH) or "", CW.swapped(pbr, CW.PBR) or ""
    if inc not in code or old not in pbr:
        raise RuntimeError(f"pygfx's light_pbr.wgsl changed: the image-based diffuse, coat and sheen patches do not apply "
                           f"(pygfx {gfx.__version__}; the pack is pinned to {PINS['pygfx']}x)")
    code = code.replace(inc, pbr.replace(old, ENV_IRRADIANCE))
    return code.replace(FRAG_ANCHOR, RECT_WGSL + CW.COAT_WGSL + FRAG_ANCHOR, 1)


class Rays:
    @property
    def c2v_rays(self):
        return getattr(self._store, "c2v_rays", None)

    @c2v_rays.setter
    def c2v_rays(self, tex):
        self._store.c2v_rays = tex


class RaysShader:
    def __init__(self, wobject):
        super().__init__(wobject)
        self["c2v_rays"] = wobject.material.c2v_rays is not None

    def bind(self, out, name, view):
        n = len(out[0])
        out[0][n] = Binding(name, "texture/auto", view, "FRAGMENT")
        self.define_binding(0, n, out[0][n])

    def get_bindings(self, wobject, shared, scene):
        out = super().get_bindings(wobject, shared, scene)
        if self["c2v_rays"]:
            self.bind(out, "t_c2v_rays", GfxTextureView(wobject.material.c2v_rays, view_dim="2d-array"))
        return out


class HemiStandardMaterial(Rays, gfx.MeshStandardMaterial):
    uniform_type = dict(gfx.MeshStandardMaterial.uniform_type, **hemi_uniforms, **rect_uniforms, **env_uniforms,
                        **TOON_UNIFORMS, c2v_glass="f4", c2v_ior="f4", c2v_thick="f4")
    c2v_mode = 0
    c2v_premul = False
    c2v_matcap = None

    @property
    def c2v_back(self):
        return self._store.c2v_back

    @c2v_back.setter
    def c2v_back(self, tex):
        self._store.c2v_back = tex


@register_wgpu_render_function(gfx.Mesh, HemiStandardMaterial)
class HemiStandardShader(RaysShader, MeshStandardShader):
    def __init__(self, wobject):
        super().__init__(wobject)
        self["c2v_mode"] = int(wobject.material.c2v_mode)
        self["c2v_premul"] = bool(wobject.material.c2v_premul)
        self["c2v_matcap"] = wobject.material.c2v_matcap is not None and self["c2v_mode"] == 4
        if self["c2v_mode"] == 1:
            self["receive_shadow"] = True

    def get_bindings(self, wobject, shared, scene):
        out = super().get_bindings(wobject, shared, scene)
        extra = []
        if self["c2v_mode"] == 3:
            extra += [("back", wobject.material.c2v_back)]
        if self["c2v_matcap"]:
            extra += [("matcap", wobject.material.c2v_matcap)]
        self.sampled(out, extra)
        return out

    def sampled(self, out, extra):
        smp = GfxSampler("linear, linear, linear", "clamp")
        for name, tex in extra:
            n = len(out[0])
            for j, b in enumerate((Binding(f"s_c2v_{name}", "sampler/filtering", smp, "FRAGMENT"),
                                   Binding(f"t_c2v_{name}", "texture/auto", GfxTextureView(tex), "FRAGMENT"))):
                out[0][n + j] = b
                self.define_binding(0, n + j, b)

    def get_code(self):
        return patch(super().get_code(), True)


class HemiPhysicalMaterial(HemiStandardMaterial, gfx.MeshPhysicalMaterial):
    uniform_type = dict(gfx.MeshPhysicalMaterial.uniform_type, **HemiStandardMaterial.uniform_type)
    c2v_coats = ()


@register_wgpu_render_function(gfx.Mesh, HemiPhysicalMaterial)
class HemiPhysicalShader(HemiStandardShader, MeshPhysicalShader):
    def get_bindings(self, wobject, shared, scene):
        out = super().get_bindings(wobject, shared, scene)
        for k, name in (("clearcoat", "USE_CLEARCOAT"), ("sheen", "USE_SHEEN"), ("anisotropy", "USE_ANISOTROPY")):
            if k in wobject.material.c2v_coats:
                self[name] = True
        if "clearcoat" in wobject.material.c2v_coats or wobject.material.clearcoat:
            self.sampled(out, [("ltc1", ltc()[0]), ("ltc2", ltc()[1])])
        return out


@lru_cache(maxsize=1)
def ltc() -> list[gfx.Texture]:
    return [gfx.Texture(t.astype(np.float16), dim=2, colorspace="physical") for t in CW.tables()]


def neutral() -> gfx.TextureMap:
    return gfx.TextureMap(gfx.Texture(np.array([[[255, 128, 255, 255]]], np.uint8), dim=2, colorspace="physical"))


def coat(mat, v: dict) -> None:
    for k in ("clearcoat", "clearcoat_roughness", "sheen", "sheen_roughness", "anisotropy"):
        if getattr(mat, k) != v[k]:
            setattr(mat, k, v[k])
    mat.sheen_color = gfx.Color.from_physical(*v["sheen_color"])
    mat.anisotropy_rotation = math.radians(v["anisotropy_rotation"])


def coated(mat) -> dict:
    return {**{k: getattr(mat, k) for k in ("clearcoat", "clearcoat_roughness", "sheen", "sheen_roughness", "anisotropy")},
            "sheen_color": list(mat.sheen_color.to_physical()), "anisotropy_rotation": math.degrees(mat.anisotropy_rotation)}


class HemiPhongMaterial(Rays, gfx.MeshPhongMaterial):
    uniform_type = dict(gfx.MeshPhongMaterial.uniform_type, **hemi_uniforms)


@register_wgpu_render_function(gfx.Mesh, HemiPhongMaterial)
class HemiPhongShader(RaysShader, MeshPhongShader):
    def get_code(self):
        return patch(super().get_code(), False)


def to_hemi(mat, glass=False, coats=False):
    cls = {gfx.MeshStandardMaterial: HemiStandardMaterial, gfx.MeshPhongMaterial: HemiPhongMaterial,
           gfx.MeshPhysicalMaterial: HemiPhysicalMaterial}.get(type(mat))
    if cls is None and glass and isinstance(mat, gfx.MeshStandardMaterial):
        cls = HemiStandardMaterial
    if cls is None:
        return mat
    fresh = None
    if coats and cls is HemiStandardMaterial:
        cls, fresh = HemiPhysicalMaterial, HemiPhysicalMaterial(sheen_color="#fff")
        for own, new in ((mat._store, fresh._store), (vars(mat), vars(fresh))):
            for k, v in dict.items(new):
                own.setdefault(k, v)
    data = mat.uniform_buffer.data
    mat.__class__ = cls
    mat._store.uniform_buffer = gfx.Buffer(array_from_shadertype(cls.uniform_type), force_contiguous=True)
    new = mat.uniform_buffer.data
    if fresh is not None:
        new[...] = fresh.uniform_buffer.data
    for k in data.dtype.names:
        if k in new.dtype.names and new[k].shape == data[k].shape:
            new[k] = data[k]
    mat.uniform_buffer.update_full()
    return mat

from __future__ import annotations

import math

import pygfx as gfx
import pylinalg as la
from pygfx.objects._lights import PointLightShadow, SpotLightShadow
from pygfx.renderers.wgpu.engine import blender, renderstate, shared
from pygfx.utils.load_gltf import _GLTF

from .gpu import SETTINGS
from .pass_wgsl import OUT_APPLY, OUT_WGSL
from .pygfx_build import ModelFile
from .pygfx_textures import file_texture

SPECGLOSS, WEBP = "KHR_materials_pbrSpecularGlossiness", "EXT_texture_webp"
MIPMAPPED = (None, 9984, 9985, 9986, 9987)


class ThreeCamera(gfx.PerspectiveCamera):
    def __init__(self):
        super().__init__(50)
        self.c2v = (math.radians(50), None, 0.1, 1000.0)
        self.face = None

    def _update_projection_matrix(self):
        fov, ortho, near, far = self.c2v
        if self.face:
            left, right, bottom, top = (x * near for x in self.face)
            m = la.mat_perspective(left, right, top, bottom, near, far, depth_range=(0, 1))
            m.flags.writeable = False
            return m
        aspect = self._view_size[0] / self._view_size[1]
        top = ortho if ortho else near * math.tan(fov / 2)
        right = top * aspect
        fn = la.mat_orthographic if ortho else la.mat_perspective
        m = fn(-right, right, top, -top, near, far, depth_range=(0, 1))
        m.flags.writeable = False
        return m


class SharedGLTF(_GLTF):
    def __init__(self, file: ModelFile):
        super().__init__()
        self.file = file

    def _GLTF__inner_load(self, path, quiet=False, remote_ok=True):
        if self.file.doc is None:
            super()._GLTF__inner_load(path, quiet, remote_ok)
            self.file.doc = self._gltf
        self._gltf = self.file.doc
        self._node_marks = self._mark_nodes()

    def _load_gltf_texture(self, index):
        model = self._gltf.model
        glossy = [(m.extensions or {}).get(SPECGLOSS, {}).get("specularGlossinessTexture") or {} for m in model.materials or []]
        if index in [t.get("index") for t in glossy]:
            return super()._load_gltf_texture(index)
        desc = model.textures[index]
        webp = (desc.extensions or {}).get(WEBP) or {}
        source = webp.get("source", desc.source)
        if source is None:
            return None
        image = model.images[source]
        raw = self._get_resource_by_uri(image.uri).data if image.bufferView is None else self._get_buffer_memory_view(image.bufferView)
        return file_texture(raw, mipmaps=desc.sampler is not None and model.samplers[desc.sampler].minFilter in MIPMAPPED)


def extend_engine() -> None:
    keep_setup = renderstate.LightRenderState._setup_light_resources

    def setup(self):
        self.shadow_map_size = (SETTINGS["shadow_map_size"],) * 2
        keep_setup(self)
    renderstate.LightRenderState._setup_light_resources = setup

    shared.stdinfo_uniform_type["c2v_out"] = "4xf4"
    shared.stdinfo_uniform_type["c2v_lens"] = "4xf4"
    shared.stdinfo_uniform_type["c2v_turn"] = "4x4xf4"
    keep_kwargs = blender.Blender.get_shader_kwargs

    def shader_kwargs(self, pick, cfg):
        out = keep_kwargs(self, pick, cfg)
        if out["alpha_method"] == "weighted":
            return out
        code = out["fragment_output_code"].replace(
            "struct FragmentOutput {", "struct FragmentOutput {\n// virtualfield c2v_z : f32 = varyings.position.z;", 1)
        apply = "{\n(*outp).color = c2v_out((*outp).color, c2v_z);\n"
        if OUT_APPLY in code:
            head, _, rest = code.partition(OUT_APPLY + ", ")
            sig, _, body = rest.partition("{")
            code = head + OUT_APPLY + ", c2v_z: f32, " + sig + apply + body
        else:
            code += OUT_APPLY + ", c2v_z: f32) " + apply + "}\n"
        out["fragment_output_code"] = OUT_WGSL + code
        return out
    blender.Blender.get_shader_kwargs = shader_kwargs

    gfx.DirectionalLight.uniform_type = dict(gfx.DirectionalLight.uniform_type, c2v_soft="4xf4")
    gfx.SpotLight.uniform_type = dict(gfx.SpotLight.uniform_type, c2v_soft="4xf4")
    gfx.PointLight.uniform_type = dict(gfx.PointLight.uniform_type, c2v_soft="4xf4")

    for cls in (SpotLightShadow, PointLightShadow):
        def update(self, light, _keep=cls._update_matrix, _spot=cls is SpotLightShadow):
            cam = self.camera
            if _spot:
                cam.fov, cam.aspect = 180 / math.pi * 2 * light.angle * self._focus, 1
            far = (light.distance * 10) or 500.0
            if tuple(cam.depth_range) != (0.5, far):
                cam.depth_range = (0.5, far)
            _keep(self, light)
        cls._update_matrix = update

from __future__ import annotations

import importlib
import sys
from functools import lru_cache
from types import SimpleNamespace

EXPORTS = {
    "build_bvh": ("mesh", "_build_triangle_bvh"),
    "closest_hit": ("mesh", "_closest_hit_rays_bvh"),
    "any_hit": ("raycast", "any_hit_rays_bvh"),
    "barycentric": ("mesh", "_barycentric"),
    "pixel_rays": ("mesh", "_pixel_rays"),
    "quad_neighbour_pixels": ("mesh", "_quad_neighbour_pixels"),
    "neighbour_barycentrics": ("mesh", "_neighbour_barycentrics"),
    "geometry_roughness": ("mesh", "_geometry_roughness"),
    "derivative_tangent_frame": ("mesh", "_derivative_tangent_frame"),
    "material_surface": ("mesh", "_material_slot_surface"),
    "sample_texture": ("mesh", "_sample_texture"),
    "sample_texels": ("mesh", "_sample_texels"),
    "MipTextures": ("mesh", "_MipTextures"),
    "compute_vertex_normals": ("mesh", "_compute_vertex_normals"),
    "kitchen_op": ("mesh", "_kitchen_op"),
    "srgb_to_linear": ("mesh", "srgb_to_linear"),
    "linear_to_srgb": ("mesh", "linear_to_srgb"),
    "PhysicalSurface": ("lighting", "PhysicalSurface"),
    "light_contribution": ("lighting", "light_contribution"),
    "sample_dfg": ("lighting", "sample_dfg"),
    "parse_container": ("gltf_read", "parse_container"),
    "load_buffers": ("gltf_read", "load_buffers"),
    "read_accessor": ("gltf_read", "read_accessor"),
    "to_float": ("gltf_read", "to_float"),
    "node_local_matrix": ("gltf_read", "_node_local_matrix"),
    "node_world_matrices": ("gltf_read", "_node_world_matrices"),
    "scene_roots": ("gltf_read", "_scene_roots"),
    "instance_matrices": ("gltf_read", "_instance_matrices"),
    "to_triangles": ("gltf_read", "_to_triangles"),
    "view_data": ("gltf_read", "_view_data"),
    "resolve_uri": ("gltf_read", "_resolve_uri"),
    "sample_channel": ("gltf_pose", "sample_channel"),
    "surface_material": ("gltf_pose", "surface_material"),
}
DEVICE: str | None = None
KITCHEN_OPS = ("mesh_bvh", "closest_point_on_mesh", "closest_hit_on_mesh")


def comfy_device():
    mm = sys.modules.get("comfy.model_management")
    return mm and mm.get_torch_device()


@lru_cache(maxsize=1)
def api() -> SimpleNamespace:
    import torch
    mods = {m: importlib.import_module(f".{m}", __name__) for m in {m for m, _ in EXPORTS.values()}}
    ns = SimpleNamespace(**{n: getattr(mods[m], a) for n, (m, a) in EXPORTS.items()})
    ns.device = torch.device(DEVICE) if DEVICE else comfy_device() or \
        torch.device("cuda" if torch.cuda.is_available() else "cpu")
    probe = torch.zeros((1, 3, 3), device=ns.device)
    ns.kitchen = all(ns.kitchen_op(op, probe) is not None for op in KITCHEN_OPS)
    return ns


def kitchen_warning(label: str) -> str:
    return (f"{label}: comfy-kitchen's CUDA ray-casting kernels are not available here, so the ray caster runs in "
            "plain torch, much slower; it needs an NVIDIA GPU, a PyTorch built for CUDA 13 and the comfy-kitchen package")

# Vendored: ComfyUI core's ray caster

Copied from ComfyUI core (github.com/comfyanonymous/ComfyUI), branch
`feat/render-mesh-specular` (PRs #18468 lighting + glTF posing, #18534 PBR), commit
`cc014b538a12637ed663c49939536cce9ffeb5be`. GPL-3.0, as ComfyUI and this pack. Copied and modified for this pack in
December 2026. SHA-256 of every source file or function (its text in the source file, LF line ends) at that commit:
`sources.json`.

| File here | Source in core | Taken |
|---|---|---|
| `raycast.py` | `comfy_extras/mesh3d/raycast.py` | whole file |
| `lighting.py` | `comfy_extras/mesh3d/lighting.py` | whole file |
| `gltf_read.py` | `comfy_extras/mesh3d/fileio/gltf_read.py` | whole file |
| `gltf_pose.py` | `comfy_extras/mesh3d/fileio/gltf_pose.py` | whole file |
| `mesh.py` | `comfy_extras/nodes_mesh_postprocess.py` | `_msb_int64`, `_morton_expand21`, `_build_triangle_bvh`, `_torch_triangle_bvh`, `_ray_tri_intersect`, `_closest_hit_rays_bvh`, `_onb`, `_barycentric`, `_pixel_rays`, `_view_rays`, `_quad_neighbour_pixels`, `_neighbour_barycentrics`, `_geometry_roughness`, `_wrap_texel`, `_sample_texels`, `_sample_level`, the `GLTF_*` filter / wrap constants and `SAVE_GLB_FILTER`, `_MipChain`, `_MipTextures`, `_filter_varies_with_lod`, `_sample_image01`, `_sample_texture`, `_wrap_uv`, `_factor_times_texture`, `_metalness_roughness`, `_tangent_space_normal`, `_occlusion`, `_material_slot_surface`, `_derivative_tangent_frame` |
| `mesh.py` | `comfy_extras/mesh3d/postprocess/qem_decimate.py` | `_compute_vertex_normals`, `_kitchen_op` |
| `mesh.py` | `comfy_extras/nodes_images.py` | `srgb_to_linear`, `linear_to_srgb` |
| `_shim.py` | (pack) | stands in for `comfy.model_management` |

Not taken: `_render_view` and `_render_mesh_surface`. The pack's `three_d/raycast_engine.py` recomposes them from the
functions above because it needs hooks inside the per-hit loop that core does not have (near / far planes, per-object
back-face culling, continuing rays through cut-out and blended hits, per-object receive flags, wireframe, rect area
lights, the environment map, linear output for tone mapping).

## Local changes

- Every file: a header naming the source and this file.
- Imports made package-relative (`from .gltf_read import ...`, `from .raycast import ...`). Nothing imports
  `comfy`, `comfy_api` or `comfy_extras`, so the copy runs in plain Python, in the 3D worker process and on a ComfyUI
  without the PR code.
- `lighting.py`: `comfy.model_management` is `_shim.py` (the interrupt check of the running ComfyUI when the module
  is loaded there, nothing elsewhere); the `IO.Load3DLightInfo.LightInfo` annotations of `clean_light` are `dict`;
  `srgb_to_linear` from `mesh.py`. Shadow rays go through `_blocked`, which calls `bvh["occlusion"](origin, dirs,
  tmin, tmax)` when the BVH dict carries one (the pack's test that continues through cut-out texels and blended
  casters) and core's `any_hit_rays_bvh` otherwise; the result is the same blocked fraction core computes.
- `mesh.py`: `_kitchen_op` imports comfy-kitchen itself (`_ck()`, with core's CUDA 13 check) instead of reading
  `comfy.quant_ops.ck`. The functions are in dependency order, constants before their use.

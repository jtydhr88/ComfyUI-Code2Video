from __future__ import annotations

from types import SimpleNamespace

PINS = {"pygfx": "0.18.", "wgpu": "0.33."}
SETTINGS = {"shadow_map_size": 2048}
RAYCAST = "set engine to raycast on the 3D Scene node (advanced inputs): PyTorch then draws the scene, fast with CUDA, slow on a CPU"
_G = None


def pygfx_ns() -> SimpleNamespace:
    global _G
    if _G is not None:
        return _G
    import pygfx as gfx
    import pylinalg as la
    import wgpu
    from .pygfx_engine import SharedGLTF, ThreeCamera, extend_engine
    from .pygfx_materials import HemiPhongMaterial, HemiPhysicalMaterial, HemiStandardMaterial, coat, coated, neutral, to_hemi
    from .pygfx_textures import SentOnce, file_texture
    from .pygfx_passes import (AirPass, AoPass, BloomPass, BokehPass, DepthCopy, LensMask, LensResample, ParticlePass,
                               PostPass, TonePass)
    extend_engine()
    _G = SimpleNamespace(gfx=gfx, SharedGLTF=SharedGLTF, SentOnce=SentOnce, file_texture=file_texture, la=la, wgpu=wgpu, HemiStandardMaterial=HemiStandardMaterial,
                         HemiPhongMaterial=HemiPhongMaterial, HemiPhysicalMaterial=HemiPhysicalMaterial, coat=coat, coated=coated,
                         neutral=neutral, to_hemi=to_hemi,
                         ThreeCamera=ThreeCamera, PostPass=PostPass, AirPass=AirPass, TonePass=TonePass, BokehPass=BokehPass, DepthCopy=DepthCopy,
                         LensMask=LensMask, LensResample=LensResample, AoPass=AoPass, ParticlePass=ParticlePass, BloomPass=BloomPass)
    return _G


def adapter_info() -> dict:
    import sys
    import pygfx as gfx
    import wgpu
    for name, want in (("pygfx", PINS["pygfx"]), ("wgpu", PINS["wgpu"])):
        have = (gfx if name == "pygfx" else wgpu).__version__
        if not have.startswith(want):
            raise RuntimeError(f"3D layers need {name} {want}x (found {have}): pip install pygfx==0.18.0 wgpu==0.33.0, or {RAYCAST}")
    try:
        adapter = wgpu.gpu.request_adapter_sync(power_preference="high-performance")
    except Exception as e:
        adapter = None
        err = f"{type(e).__name__}: {e}"
    else:
        err = ""
    hint = ("Install the driver of your GPU, or without one Mesa's lavapipe (software Vulkan, mesa-vulkan-drivers)"
            if sys.platform.startswith("linux") else "Install the driver of your GPU")
    if adapter is None:
        raise RuntimeError(f"3D layers: no Vulkan / Direct3D 12 / Metal GPU adapter found{f' ({err})' if err else ''}. "
                           f"{hint}, or {RAYCAST}.")
    info = dict(adapter.info)
    if "Microsoft Basic Render Driver" in str(info.get("device", "")):
        raise RuntimeError(f"3D layers: the only adapter is Microsoft Basic Render Driver, Windows' software renderer (WARP), "
                           f"which draws 3D wrong. {hint}, or {RAYCAST}.")
    gfx.renderers.wgpu.select_adapter(adapter)
    soft = str(info.get("adapter_type", "")).lower() == "cpu" or "llvmpipe" in str(info.get("device", "")).lower()
    return {"device": str(info.get("device", "")), "backend": str(info.get("backend_type", "")), "software": soft,
            "pygfx": gfx.__version__, "wgpu": wgpu.__version__}

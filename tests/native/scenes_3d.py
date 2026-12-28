from __future__ import annotations

from pathlib import Path

from tests import fixtures_3d as F3
from tests.native.scenes import Scene, bg, comp, kf, tr

HEART = ("M12 21 L10.5 19.6 C5.4 15 2 11.9 2 8.1 C2 5 4.4 2.6 7.5 2.6 C9.2 2.6 10.9 3.4 12 4.7 C13.1 3.4 14.8 2.6 "
         "16.5 2.6 C19.6 2.6 22 5 22 8.1 C22 11.9 18.6 15 13.5 19.6 Z")


def o(kind, chain=(), **p):
    return {"v": 1, "kind": kind, "params": p, "chain": list(chain)}


def anim(prop, value):
    return {"v": 1, "kind": "animate", "params": {"property": prop, "value": value}}


def s3d(objects, chain=(), **p):
    return {"v": 1, "kind": "scene3d", "params": {"objects": objects, **p}, "chain": list(chain)}


def files(media: Path) -> Path:
    inp = media / "input"
    inp.mkdir(parents=True, exist_ok=True)
    for name, make in (("c2v_arm.glb", F3.animated_glb), ("c2v_product.glb", F3.product_glb),
                       ("c2v_skinned.glb", F3.skinned_glb), ("c2v_sky.png", F3.equirect),
                       ("c2v_box.obj", F3.write_obj), ("c2v_box.stl", F3.write_stl), ("c2v_box.ply", F3.write_ply)):
        if not (inp / name).exists():
            make(inp / name)
    if not (inp / "c2v_card.png").exists():
        F3.card(inp / "c2v_card.png", (40, 120, 220), "B")
    if not (inp / "sub" / "c2v_pointer.gltf").exists():
        (inp / "sub").mkdir(exist_ok=True)
        F3.write_gltf(inp / "sub" / "c2v_pointer.gltf", [F3.pointer((0.2, 0.7, 0.9, 1))])
    if not (inp / "c2v_masked.png").exists():
        import numpy as np
        from PIL import Image
        a = np.zeros((100, 160, 4), np.uint8)
        a[..., :3] = (230, 80, 120)
        a[..., 3] = 255
        a[:30, :40, 3] = 0
        Image.fromarray(a).save(inp / "c2v_masked.png")
    return inp


def ground(**p):
    return o("primitive", shape="plane", size=[10, 10, 1], rotation=[-90, 0, 0], position=[0, -1, 0],
             color="#9aa0a6", roughness=0.9, **p)


def primitives(media):
    files(media)
    cam = o("camera", keys=[{"t": 0, "position": [0, 1.6, 6.5], "target": [0, 0, 0]},
                            {"t": 2, "position": [1.5, 1.2, 5.2], "target": [0, 0.1, 0], "easing": "easeInOutCubic"}],
            fov=42)
    return comp([bg("#101820"), s3d([
        ground(),
        o("primitive", [anim("rotation_y", kf((0, 0, None), (2, 120, None)))], shape="torus", size=[1.4, 1.4, 1],
          tube=0.2, color="#4cc9f0", metalness=0.3, roughness=0.3),
        o("primitive", shape="text", text="Code 3D", text_size=0.55, depth=0.15, bevel=0.02, position=[0, 1.35, 0],
          color="#ffcc33", metalness=0.4, roughness=0.35),
        o("primitive", shape="box", size=[0.7, 0.7, 0.7], position=[-2.2, -0.65, 0.4], rotation=[0, 25, 0],
          color="#e63946", roughness=0.4),
        o("primitive", shape="sphere", size=[0.8, 0.8, 0.8], position=[2.2, -0.6, 0.4], color="#ffffff",
          metalness=1.0, roughness=0.2),
        o("primitive", shape="cylinder", size=[0.5, 0.9, 0.5], position=[-1.1, -0.55, -0.9], color="#2a9d8f"),
        o("primitive", shape="cone", size=[0.6, 0.9, 0.6], position=[1.1, -0.55, -0.9], color="#f4a261"),
        o("primitive", shape="svg", path=HEART, size=[0.9, 0.9, 1], depth=0.2, bevel=0.03, position=[0, -0.55, 1.2],
          color="#ff5d8f", roughness=0.35),
        cam,
        o("lights", lights=[{"type": "directional", "intensity": 2.6, "position": {"x": 3, "y": 6, "z": 4}}],
          environment={"color": "#ffffff", "ground_color": "#445566", "intensity": 1.0}),
    ], shadows="pcf")], duration=2.0)


def model(media):
    files(media)
    return comp([bg({"type": "linear", "angle": 180, "stops": [[0, "#1b2735"], [1, "#090a0f"]]}), s3d([
        o("model", src="input:c2v_arm.glb", animation="spin", fit=1.6, position=[-1.6, 0.4, 0]),
        o("model", src="input:c2v_product.glb", fit=1.8, position=[0.4, 0.2, 0],
          chain=[anim("rotation_y", kf((0, 0, None), (2, 90, None)))]),
        o("model", src="input:sub/c2v_pointer.gltf", position=[1.9, 0.8, 0], rotation=[0, 0, 20], tint="#ffcc66"),
        o("model", src="input:c2v_box.obj", position=[-1.8, -1.0, 0.5], rotation=[20, 30, 0], scale=0.7),
        o("model", src="input:c2v_box.stl", position=[0, -1.1, 0.8], rotation=[20, 30, 0], scale=0.7),
        o("model", src="input:c2v_box.ply", position=[1.8, -1.0, 0.5], rotation=[20, 30, 0], scale=0.7),
        o("camera", position=[0, 0.8, 6], target=[0, 0, 0], fov=45),
        o("lights", lights=[{"type": "directional", "intensity": 3, "position": {"x": 3, "y": 5, "z": 4}}],
          environment={"color": "#ffffff", "ground_color": "#555555", "intensity": 1}),
    ])], duration=2.0)


def camera(media):
    files(media)
    row = [o("primitive", shape="box", size=[0.8, 0.8, 0.8], position=[x, 0, z], color=c, roughness=0.5)
           for x, z, c in ((-2.4, -3, "#e63946"), (0, -3, "#f1fa8c"), (2.4, -3, "#2a9d8f"), (-1.2, 0, "#e9c46a"),
                           (1.2, 0, "#f4a261"), (0, 2, "#ffffff"))]
    persp = o("camera", keys=[{"t": 0, "position": [0, 1, 9], "target": [0, 0, 0], "fov": 29.443, "roll": 0},
                              {"t": 1, "position": [4, 2, 6], "target": [0, 0, -0.5], "fov": 25.174, "roll": 12,
                               "easing": "easeInOutSine"},
                              {"t": 2, "position": [4, 2, 6], "quaternion": [-0.12, 0.3, 0.04, 0.95]}],
              fov=42.471, near=0.5, far=40)
    ortho = o("camera", position=[3, 3, 5], target=[0, 0, -0.5], projection="orthographic", ortho_height=6,
              chain=[tr(rotation=10)])
    lights = o("lights", lights=[{"type": "directional", "intensity": 2.5, "position": {"x": -3, "y": 6, "z": 4}}])
    return comp([bg("#0b132b"), s3d([*row, ground(), persp, lights], width=0.5, background="#0b132b",
                                    chain=[tr(x=0.25)]),
                 s3d([*row, ground(), ortho, lights], width=0.5, background="#14213d", chain=[tr(x=0.75)])],
                duration=2.0)


def lights(media):
    files(media)
    rig = o("lights", lights=[
        {"type": "spot", "intensity": kf((0, 20, None), (2, 90, None)), "color": "#fff1d0",
         "position": {"x": 2.5, "y": 4, "z": 2}, "outer_cone_angle": 35, "inner_cone_angle": 20},
        {"type": "point", "intensity": 6, "color": "#66ccff", "position": {"x": -2, "y": 1, "z": 1.5}, "range": 8},
        {"type": "hemisphere", "color": "#ffeedd", "ground_color": "#223344", "intensity": 0.4},
        {"type": "ambient", "color": "#ffffff", "intensity": 0.1},
        {"type": "rectArea", "color": "#9ad1ff", "intensity": 6, "width": 3, "height": 2,
         "position": {"x": -3, "y": 2, "z": -1}, "target": {"x": 0, "y": 0, "z": 0}},
    ], env_map="input:c2v_sky.png", env_intensity=0.6, chain=[anim("rotation_y", kf((0, 0, None), (2, 60, None)))])
    return comp([bg("#000000"), s3d([
        o("primitive", shape="plane", size=[10, 10, 1], rotation=[-90, 0, 0], position=[0, -0.5, 0],
          color="#d0d0d0", roughness=0.9),
        o("primitive", shape="sphere", position=[-0.8, 0, 0], color="#ffffff", metalness=1.0, roughness=0.15),
        o("primitive", shape="box", size=[0.9, 0.9, 0.9], position=[0.9, -0.05, 0], rotation=[0, 30, 0],
          color="#ff7b00", roughness=0.5),
        o("camera", position=[0, 2.2, 4.5], target=[0, -0.2, 0], fov=45),
        rig,
    ], shadows="pcf", background="#05070a", tone_mapping="aces")], duration=2.0)


def environment(media):
    files(media)
    return comp([s3d([
        o("primitive", shape="sphere", size=[1.6, 1.6, 1.6], position=[-1.1, 0, 0], metalness=1, roughness=0.05),
        o("primitive", shape="sphere", size=[1.6, 1.6, 1.6], position=[1.1, 0, 0], color="#dddddd", roughness=0.6),
        o("camera", position=[0, 0, 5], fov=50),
        o("lights", env_map="input:c2v_sky.png", env_background=True, env_intensity=1.0, env_rotation=30),
    ], tone_mapping="agx")], duration=1.0)


def textures(media):
    inp = files(media)
    from tests.native.scenes import media_dir
    media_dir(media)
    return comp([bg("#14213d"), {"v": 1, "kind": "shape", "params": {"shape": "rect", "width": 0.3, "height": 0.4,
                                                                    "fill": "#0000ff"}, "chain": [tr(x=0.5, y=0.5)]},
                 s3d([
                     o("primitive", shape="plane", size=[1.6, 1.0, 1], texture="input:c2v_masked.png",
                       material="basic", side="double", position=[-2.2, 0.6, 0], rotation=[0, 160, 0]),
                     o("primitive", shape="box", size=[1.4, 0.8, 0.8], video="input:c2v_test_video.mp4",
                       material="basic", position=[1.9, 0.6, 0], rotation=[0, -25, 0]),
                     o("primitive", shape="plane", size=[1.2, 1.2, 1], color="#ff0000", material="basic",
                       opacity=0.5),
                     o("primitive", shape="torus", size=[1.2, 1.2, 1], position=[-2, -1, 0], color="#222222",
                       emissive="#33ff88", emissive_intensity=0.8),
                     o("primitive", shape="sphere", position=[0, -1.1, 0], color="#ffd166", wireframe=True),
                     o("primitive", shape="sphere", segments=10, position=[2, -1.1, 0], color="#06d6a0",
                       flat_shading=True),
                     o("primitive", shape="plane", size=[1.4, 0.9, 1], texture="input:c2v_card.png",
                       position=[0, 1.2, -0.5], chain=[anim("opacity", kf((0, 1, None), (1, 0.3, None)))]),
                     o("camera", position=[0, 0, 6], fov=45),
                 ], tone_mapping="none")], duration=1.0)


def region_pivot(media):
    files(media)
    from tests.native.scenes import media_dir
    media_dir(media)
    quads = [o("primitive", shape="plane", size=[1.2, 0.75, 1], texture="input:c2v_card.png", material="basic",
               texture_region=[x0, y0, x0 + 0.5, y0 + 0.5], position=[-1.9 + 1.35 * k, 0.8, 0])
             for k, (x0, y0) in enumerate(((0, 0), (0.5, 0), (0, 0.5), (0.5, 0.5)))]
    return comp([bg("#1d2330"), s3d([
        *quads,
        o("primitive", shape="plane", size=[1.6, 1.0, 1], texture="input:c2v_card.png", material="basic",
          texture_region=[1, 0, 0, 1], position=[-1.2, -0.7, 0]),
        o("primitive", shape="box", size=[1.2, 0.8, 0.8], video="input:c2v_test_video.mp4", material="basic",
          texture_region=[0.25, 0.25, 0.75, 0.75], position=[1.3, -0.7, 0], rotation=[0, -25, 0]),
        o("primitive", [anim("rotation", kf((0, 0, None), (1, 90, None)))], shape="box", size=[0.5, 0.2, 0.2],
          color="#ffd166", material="basic", position=[2.6, 1.5, 0], pivot=[-0.6, 0, 0]),
        o("primitive", [anim("rotation", kf((0, 0, None), (1, 90, None)))], shape="box", size=[0.2, 0.2, 0.2],
          color="#ef476f", material="basic", position=[2.0, 1.5, 0]),
        o("camera", position=[0, 0, 6], fov=45),
    ], tone_mapping="none")], duration=1.0)


def dof(media):
    files(media)
    stripes = [o("primitive", size=[0.08, 3, 0.1], position=[-2 + i * 0.2, 0, -6], color="#ffffff", material="basic")
               for i in range(20)]
    return comp([bg("#202830"), s3d([
        *stripes,
        o("primitive", shape="sphere", size=[1.2, 1.2, 1.2], color="#ff8040", material="basic"),
        o("primitive", shape="box", size=[0.6, 0.6, 0.6], position=[1.2, -0.6, 2.5], color="#40c0ff",
          material="basic"),
        o("camera", position=[0, 0, 5], dof=True, focus=5, aperture=0.02, max_blur=0.015),
    ], tone_mapping="none")], duration=1.0)


def skinned(media):
    files(media)
    return comp([bg("#101820"), s3d([
        o("model", src="input:c2v_skinned.glb", animation="bend", position=[0, -1.1, 0]),
        ground(),
        o("camera", position=[0, 1.2, 5], target=[0, 0, 0], fov=45),
        o("lights", lights=[{"type": "directional", "intensity": 3, "position": {"x": 3, "y": 5, "z": 4}}],
          environment={"color": "#ffffff", "ground_color": "#444444", "intensity": 0.6}),
    ], shadows="pcf", tone_mapping="none")], duration=2.0)


def layered(media):
    files(media)
    spin = [anim("rotation_y", kf((0, 0, None), (2, 180, None)))]

    def scene(color, **kw):
        return s3d([o("primitive", spin, shape="torus", size=[1.6, 1.6, 1], tube=0.25, color=color, roughness=0.3),
                    o("camera", position=[0, 0.5, 4.5], fov=45)], **kw)
    a = scene("#ffb703", chain=[tr(scale=0.9, rotation=8), {"v": 1, "kind": "effect", "params": {"name": "glow", "intensity": 0.6,
                                                                                       "color": "#ff006e"}},
                                {"v": 1, "kind": "mask", "params": {"shape": "rect", "width": 0.12, "height": 1.0}}])
    b = scene("#8ecae6", chain=[{"v": 1, "kind": "timeRemap", "params": {"speed": 0.5}}])
    seq = {"v": 1, "kind": "sequence", "params": {"transitions": [{"preset": "circleOpen", "duration": 0.6}]},
           "children": [a | {"duration": 1.0}, b | {"duration": 1.4}]}
    return comp([bg("#023047"), seq], duration=2.0, motion_blur={"samples": 4, "shutter": 180})


OWN_TESTS = True
SCENES = {
    "i1_primitives": Scene(primitives, [0.0, 1.0, 1.9], "3d"),
    "i1_model": Scene(model, [0.0, 0.5, 1.5], "3d"),
    "i1_camera": Scene(camera, [0.0, 0.6, 1.2, 1.9], "3d"),
    "i1_lights": Scene(lights, [0.0, 1.0, 1.9], "3d"),
    "i1_environment": Scene(environment, [0.0], "3d"),
    "i1_textures": Scene(textures, [0.0, 0.5, 0.9], "3d"),
    "i1_dof": Scene(dof, [0.0], "3d"),
    "i1_region_pivot": Scene(region_pivot, [0.0, 0.5, 0.9], "3d"),
    "i1_skinned": Scene(skinned, [0.0, 0.5, 1.0], "3d"),
    "i1_layered": Scene(layered, [0.3, 0.5, 0.75, 1.7], "3d"),
}

PARITY = {
    "3d_model": ([0.0, 0.5, 1.2], "3d"),
    "3d_primitive": ([0.0, 1.0, 2.0], "3d"),
    "3d_camera": ([0.0, 1.5, 2.9], "3d"),
    "3d_lights": ([0.0, 1.0, 2.0, 2.9], "3d"),
    "3d_turntable": ([0.2, 2.0, 3.9], "3d"),
    "3d_cards": ([0.2, 1.0, 2.0, 3.9], "3d"),
}

from __future__ import annotations

from tests import fixtures_3d as F3
from tests.native.scenes import Scene, bg, comp, kf, tr
from tests.native.scenes_3d import anim, files, o, s3d

OWN_TESTS = True
SUN = {"type": "directional", "intensity": 2.5, "position": {"x": 3, "y": 5, "z": 4}}


def ref(measure, anchor):
    return {"v": 1, "kind": "ref", "params": {"layer": "s", "measure": measure, "anchor": anchor}}


def structure(media):
    files(media)
    def wheel(x):
        return o("primitive", [anim("rotation", kf((0, 0, None), (2, -360, None)))], shape="cylinder",
                 size=[0.5, 0.2, 0.5], rotation=[90, 0, 0], position=[x, -0.35, 0.35], color="#333333")
    axle = o("group", [anim("rotation_y", kf((0, 0, None), (2, 30, None)))], objects=[wheel(-0.5), wheel(0.5)])
    car = o("group", [anim("x", kf((0, -1.5, None), (2, 1.5, None))), anim("rotation_y", kf((0, 0, None), (2, 40, None)))],
            name="car", objects=[o("primitive", shape="box", size=[1.6, 0.5, 0.8], color="#e63946", radius=0.15),
                                 axle])
    model = o("model", src="input:c2v_product.glb", fit=1.4, position=[1.6, 0.9, 0], name="prod",
              explode=kf((0, 0, None), (2, 1.0, None)),
              parts=[{"name": "*", "tint": "#88ccff"}, {"name": "mesh1", "color": "#ffd166",
                                                        "rotation": [0, 0, kf((0, 0, None), (2, 45, None))]}])
    inst = o("instances", template=[o("primitive", shape="box", size=[0.17, 0.17, 0.17], color="#ffffff")],
             layout="grid", grid=[14, 1, 6], spacing=[0.24, 0.24, 0.24], position=[0, -0.8, -1],
             colors=["#ffd166", "#06d6a0", "#118ab2"], wave_amplitude=0.15, wave_length=2,
             reveal=kf((0, 0, None), (1.5, 1, None)), reveal_order="center", turn=[0, 30, 0], scale_range=[0.6, 1.2])
    ring = o("instances", template=[o("primitive", shape="plane", size=[0.3, 0.2, 1], texture="input:c2v_card.png",
                                      material="basic", side="double")],
             layout="ring", count=12, size=[2.2, 1, 1], tiles=[4, 3], position=[-2.2, -0.4, -0.8], spin=0,
             chain=[anim("rotation_y", kf((0, 0, None), (2, 90, None)))])
    txt = o("primitive", [anim("depth", kf((0, 0.4, None), (2, 0.02, None))),
                          anim("text", kf((0, "ONE", None), (1, "TWO", None))),
                          anim("radius", kf((0, 0, None), (2, 0, None)))],
            shape="text", text="ONE", text_size=0.4, position=[-1.8, 1, 0], color="#ffcc33", bevel=0.01)
    return comp([bg("#101820"), s3d([car, model, inst, ring, txt,
                                     o("camera", position=[0, 1.2, 6], target=[0, 0.2, 0], fov=45),
                                     o("lights", lights=[SUN], environment={"color": "#ffffff", "ground_color": "#445566",
                                                                            "intensity": 1.0})],
                                    shadows="pcf")], duration=2.0)


def labels(media):
    c = structure(media)
    c["layers"][1]["id"] = "s"

    def dot(a, col):
        return {"v": 1, "kind": "shape", "params": {"shape": "ellipse", "width": 0.02, "height": 0.035, "fill": col},
                "chain": [tr(x=ref("x", a), y=ref("y", a), opacity=ref("visible", a))]}
    box = {"v": 1, "kind": "shape", "params": {"shape": "rect", "width": ref("width", "car"),
                                                 "height": ref("height", "car"), "fill": "#00000000",
                                                 "stroke_color": "#00ff88", "stroke_width": 0.004},
           "chain": [tr(x=ref("x", "car"), y=ref("y", "car"))]}
    c["layers"] += [box, dot("prod/mesh1", "#ff00ff"), dot("car@0.8,0.25,0", "#ffffff"), dot("prod", "#00ffff")]
    return c


def materials(media):
    files(media)
    floor = o("primitive", shape="plane", size=[10, 10, 1], rotation=[-90, 0, 0], position=[0, -1, 0],
              material="shadow", opacity=0.6)
    metal = o("primitive", shape="text", text="METAL", text_size=0.55, depth=0.2, bevel=0.02, position=[0, 0.7, 0],
              color="#cccccc", metalness=1, roughness=0.3, surface="scratched", texture_repeat=[2, 2])
    conc = o("primitive", shape="box", size=[1, 1, 1], position=[-1.6, -0.5, 0], rotation=[0, 30, 0], color="#b0aaa0",
             surface="concrete", texture_repeat=[2, 2], roughness=0.9, normal_scale=1.5)
    tiled = o("primitive", shape="plane", size=[1.2, 0.6, 1], position=[0, -0.65, 0.8], rotation=[-30, 0, 0],
              texture="input:c2v_card.png", texture_repeat=[3, 2], texture_offset=[0.25, 0], material="basic")
    glass = o("primitive", shape="box", size=[1.2, 0.8, 0.05], radius=0.1, position=[1.5, -0.4, 0.5],
              rotation=[0, -20, 0], color="#ffffff", roughness=0.05, transmission=kf((0, 1, None), (1, 0.6, None)))
    screen = o("primitive", shape="plane", size=[1.2, 0.8, 1], radius=0.1, position=[1.5, -0.4, 0.45],
               rotation=[0, -20, 0], texture="input:c2v_card.png", material="basic")
    lights = o("lights", lights=[SUN, {"type": "spot", "intensity": 60, "position": {"x": -2, "y": 4, "z": 1},
                                       "outer_cone_angle": 20, "inner_cone_angle": 10, "volume": 0.03,
                                       "cast_shadow": False}],
               env_map="input:c2v_sky.png", env_intensity=1.0)
    return comp([bg("#506070"), s3d([floor, metal, conc, tiled, screen, glass,
                                     o("camera", position=[0, 1, 6], target=[0, 0, 0], fov=45), lights],
                                    shadows="pcf", fog="#506070", fog_near=5, fog_far=14)], duration=1.0)


def sharp_dof(media):
    files(media)
    return comp([bg("#000000"), s3d([
        o("primitive", shape="box", size=[1.2, 1.2, 0.05], color="#ff8040", material="basic"),
        o("primitive", shape="plane", size=[30, 1, 1], position=[0, -2, -20], color="#3060ff", material="basic"),
        o("camera", position=[0, 0, 5], dof=True, focus=5, aperture=0.05, max_blur=0.02)], tone_mapping="none")],
        duration=1.0)


def stone(media):
    files(media)
    ball = media / "input" / "c2v_stone.glb"
    if not ball.exists():
        pos, nrm, idx = F3.sphere(160, 80, 0.5)
        F3.write_glb(ball, [{"pos": pos, "nrm": nrm, "idx": idx, "color": (1, 1, 1, 1), "metallic": 0.0, "roughness": 1.0}])
    return comp([bg("#20283a"), s3d([
        o("model", src="input:c2v_stone.glb", fit=2.2, position=[-1.2, 0, 0], rotation=[20, 30, 0], surface="marble",
          tint="#f0dcc6", roughness=0.6, metalness=0),
        o("model", src="input:c2v_stone.glb", fit=2.2, position=[1.2, 0, 0], rotation=[20, -30, 0], surface="stone",
          surface_strength=1.5, tint="#8a8784", roughness=0.6, metalness=0),
        o("camera", position=[0, 0.4, 5], target=[0, 0, 0], fov=45), o("lights", lights=[SUN])])], duration=1.0)


def blend(media, glow=False):
    import numpy as np
    from PIL import Image
    inp = files(media)
    if not (inp / "c2v_head.glb").exists():
        pos, nrm, idx = F3.sphere(64, 32, 0.5)
        F3.write_glb(inp / "c2v_head.glb", [{"pos": pos, "nrm": nrm, "idx": idx, "color": (0.75, 0.42, 0.26, 1),
                                             "metallic": 0.0, "roughness": 0.7}])
    for name, premul in (("c2v_cards_premul.glb", True), ("c2v_cards_straight.glb", False)):
        if not (inp / name).exists():
            F3.hair_cards_glb(inp / name, premul)
    if not (inp / "c2v_ramp.png").exists():
        a = np.zeros((64, 256, 4), np.uint8)
        a[..., 0], a[..., 3] = 255, np.arange(256, dtype=np.uint8)
        Image.fromarray(a).save(inp / "c2v_ramp.png")

    def green(x, y):
        return o("primitive", shape="box", size=[1.0, 1.0, 0.2], color="#20c040", material="basic",
                 position=[x + 0.35, y, -1])

    def head(x, y):
        return o("model", src="input:c2v_head.glb", fit=1.1, position=[x, y, -0.8])

    glass = {"shape": "sphere", "size": [0.9, 0.9, 0.9], "color": "#ffffff", "transmission": 0.85, "roughness": 0.1}
    objs = [green(-2.2, 0.8), o("primitive", shape="plane", size=[0.9, 0.9, 1], color="#ff0000", material="basic",
                                opacity=0.5, position=[-2.2, 0.8, 0]),
            green(-2.2, -0.8), o("primitive", shape="plane", size=[1.2, 0.8, 1], material="basic",
                                 texture="input:c2v_ramp.png", position=[-2.2, -0.8, 0]),
            head(-0.7, 0.8), o("primitive", shape="plane", size=[1.0, 1.2, 1], color="#ffffff", opacity=0.35,
                               roughness=0.9, position=[-0.7, 0.8, 0]),
            head(-0.7, -0.8), o("model", src="input:c2v_cards_premul.glb", fit=1.1, position=[-0.7, -0.8, 0],
                                blend="premultiplied"),
            green(0.7, 0.8), o("primitive", shape="sphere", size=[0.9, 0.9, 0.9], color="#ff4060", material="toon",
                               opacity=0.5, rim_alpha=0.6, position=[0.7, 0.8, 0]),
            green(0.7, -0.8), o("primitive", position=[0.7, -0.8, 0], **glass),
            green(2.2, 0.8), o("primitive", position=[2.2, 0.8, 0], thickness=0.5, **glass),
            head(2.2, -0.8), o("model", src="input:c2v_cards_straight.glb", fit=1.1, position=[2.2, -0.8, 0]),
            o("camera", position=[0, 0, 6], target=[0, 0, 0], fov=32), o("lights", lights=[SUN], environment={
                "color": "#ffffff", "ground_color": "#444466", "intensity": 0.6})]
    if glow:
        objs.append(o("emitter", shape="box", extent=[5, 3, 0.5], rate=40, lifetime=2, prewarm=2, size=0.06,
                      color="#ffd080", intensity=4, seed=5))
    return comp([bg("#808080"), s3d(objs, tone_mapping="neutral", **({"bloom": 0.5} if glow else {}))], duration=1.0)


SCENES = {
    "i3_structure": Scene(structure, [0.0, 1.0, 1.9], "3d-soft"),
    "i3_labels": Scene(labels, [0.0, 1.0, 1.9], "3d-soft"),
    "i3_materials": Scene(materials, [0.0, 0.9], "3d-soft"),
    "i3_sharp_dof": Scene(sharp_dof, [0.0], "3d-soft"),
    "i3_stone": Scene(stone, [0.0], "3d-soft"),
    "i3_blend": Scene(blend, [0.0], "3d-soft"),
    "i3_blend_glow": Scene(lambda m: blend(m, True), [0.0], "3d-soft"),
}

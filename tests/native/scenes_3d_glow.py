from __future__ import annotations

from tests.native.scenes import Scene, bg, comp, kf
from tests.native.scenes_3d import anim, o, s3d

OWN_TESTS = True
STONE = {"color": "#8a8378", "roughness": 0.9}


def embers(rate=260, **scene):
    return o("emitter", shape="box", extent=[4.5, 0.3, 3], position=[0, -0.9, 0], rate=rate, prewarm=5, lifetime=3.5,
             velocity=[0, 0.7, 0], spread=50, gravity=[0, 0.2, 0], turbulence=0.35, turbulence_scale=0.7, size=0.04,
             size_end=0.015, color="#ffd27a", color_end="#ff3a0a", intensity=7, flicker=0.6, seed=5, **scene)


def stones():
    return [o("primitive", shape="box", size=[0.9, 1.6, 0.9], position=[-0.9, -0.2, 0.2], rotation=[0, 20, 0], **STONE),
            o("primitive", shape="cylinder", size=[0.8, 1.2, 0.8], position=[1.0, -0.4, -0.5], **STONE),
            o("primitive", shape="plane", size=[14, 14, 1], rotation=[-90, 0, 0], position=[0, -1, 0], color="#25262b")]


def light():
    return o("lights", lights=[{"type": "directional", "intensity": 1.0, "position": {"x": 2, "y": 4, "z": 3}}],
             environment={"color": "#6070a0", "ground_color": "#201a18", "intensity": 0.5})


def ember_field(media):
    cam = o("camera", keys=[{"t": 0, "position": [0, 0.5, 5.2], "target": [0, 0.1, 0]},
                            {"t": 2, "position": [0.8, 0.7, 4.6], "target": [0, 0.2, 0]}], fov=45)
    return comp([bg("#0b1426"), s3d([*stones(), embers(), cam, light()], background="#0b1426", bloom=1.6,
                                    bloom_radius=0.05, fog="#0b1426", fog_near=6, fog_far=16)], duration=2.0)


def ember_dof(media):
    cam = o("camera", position=[0, 0.3, 4.5], target=[0, 0, 0], fov=40, dof=True, focus=4.2, aperture=0.04,
            max_blur=0.012)
    moving = embers(rate=120, chain=[anim("x", kf((0, -0.5, None), (2, 0.5, None)))])
    return comp([bg("#000000"), s3d([*stones(), moving, cam, light()], bloom=1.0, bloom_threshold=0.8)], duration=2.0)


def ember_glow_only(media):
    ball = o("primitive", shape="sphere", size=[0.5, 0.5, 0.5], color="#000000", emissive="#ff7a20",
             emissive_intensity=5)
    cam = o("camera", position=[0, 0, 5], target=[0, 0, 0], fov=40, projection="orthographic", ortho_height=3)
    sparks = o("emitter", shape="sphere", extent=[0.6, 0.6, 0.6], rate=40, prewarm=2, lifetime=2, velocity=[0, 0, 0],
               spread=360, speed_var=1, size=0.05, color="#a0d0ff", intensity=3, seed=2)
    return comp([bg("#202020"), s3d([*stones()[:1], ball, sparks, cam, light()], bloom=2.0, bloom_radius=0.08)],
                duration=1.0)


SCENES = {
    "i3_ember_field": Scene(ember_field, [0.0, 1.0, 1.9], "3d-soft"),
    "i3_ember_dof": Scene(ember_dof, [0.0, 1.5], "3d-soft"),
    "i3_ember_glow": Scene(ember_glow_only, [0.0, 0.7], "3d-soft"),
}

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image

from tests import fixtures_3d as F3
from tests.native.scenes import Scene, bg, comp, kf
from tests.native.scenes_3d import anim, files, o, s3d

OWN_TESTS = True
SUN = {"type": "directional", "intensity": 2.5, "position": {"x": 3, "y": 4, "z": 2}, "cast_shadow": True}
SKY = {"color": "#ffffff", "ground_color": "#444466", "intensity": 0.6}
TOON = {"shade_color": "#6a5a9a", "shade_softness": 0.02, "rim_strength": 0.5, "rim_width": 0.25}


def matcap(path: Path, size: int = 128) -> Path:
    y, x = (np.mgrid[0:size, 0:size] + 0.5) / size * 2 - 1
    z = np.sqrt(np.clip(1 - x * x - y * y, 0, 1))
    spec = np.clip(x * -0.4 + y * -0.6 + z * 0.7, 0, 1) ** 24
    band = np.exp(-((y + 0.2) * 6) ** 2) * 0.35
    img = np.clip(np.stack([spec + band * 0.9, spec + band * 0.6, spec + band * 1.0], -1), 0, 1)
    Image.fromarray((img * 255).astype(np.uint8)).save(path)
    return Path(path)


def toon_files(media: Path) -> Path:
    inp = files(media)
    for name, make in (("c2v_toon.glb", F3.toon_glb), ("c2v_matcap.png", matcap),
                       ("c2v_cards_premul.glb", lambda p: F3.hair_cards_glb(p, True)),
                       ("c2v_cards_straight.glb", lambda p: F3.hair_cards_glb(p, False)),
                       ("c2v_strands.png", lambda p: F3.strands(True).save(p))):
        if not (inp / name).exists():
            make(inp / name)
    return inp


def primitives(media):
    toon_files(media)
    sun = {**SUN, "position": {"x": 3, "y": 4, "z": 2}}
    return comp([bg("#202028"), s3d([
        o("primitive", shape="sphere", size=[1.2, 1.2, 1.2], color="#e05050", material="toon", position=[-1.1, 0, 0],
          segments=64, outline_width=0.004, **TOON),
        o("primitive", shape="torus", size=[1.3, 1.3, 1.3], tube=0.25, color="#50a0e0", material="toon",
          position=[0.6, 0.1, -0.3], rotation=[60, 0, 0], matcap="input:c2v_matcap.png", matcap_strength=0.8,
          shade_threshold=0.2, shade_softness=0.1, shade_color="#304070"),
        o("primitive", shape="box", size=[0.8, 0.8, 0.8], color="#f0d060", material="toon", position=[1.9, -0.2, 0.6],
          rotation=[0, 35, 0], outline_width=0.003, outline_color="#402000", shade_color="#b07040"),
        o("primitive", shape="plane", size=[10, 10, 1], rotation=[-90, 0, 0], position=[0, -0.6, 0], color="#dcdcdc",
          material="toon", shade_color="#7080b0"),
        o("camera", position=[0, 1.2, 5], target=[0, 0, 0], fov=40),
        o("lights", [anim("rotation_y", kf((0, 0, None), (1, 70, None)))], lights=[sun], environment=SKY)],
        shadows="pcf", tone_mapping="none", fog="#202028", fog_near=6, fog_far=12, ambient_occlusion=0.6, ao_radius=0.3)],
        duration=1.0)


def model(media):
    toon_files(media)
    return comp([bg("#28303a"), s3d([
        o("model", src="input:c2v_toon.glb", fit=2.2, position=[-0.9, 0.4, 0]),
        o("model", src="input:c2v_skinned.glb", position=[1.3, -1.0, 0], animation="bend", shading="toon",
          shade_color="#a05030", rim_strength=0.4, outline_width=0.004),
        o("primitive", shape="sphere", size=[0.3, 0.3, 0.3], position=[0.2, -0.6, 1.0], color="#ffffff",
          emissive="#ffaa40", emissive_intensity=4, material="toon"),
        o("camera", position=[0, 0.3, 5], target=[0, 0, 0], fov=40, dof=True, focus=5, aperture=0.02, max_blur=0.006),
        o("lights", lights=[SUN], environment=SKY)], shadows="pcf", tone_mapping="none", bloom=0.6, bloom_threshold=1.0)],
        duration=1.0)


def cards(media):
    toon_files(media)
    return comp([bg("#f2efe8"), s3d([
        o("model", src="input:c2v_cards_premul.glb", position=[-1.4, 0, 0], parts=[{"name": "hair",
                                                                                    "blend": "premultiplied"}]),
        o("model", src="input:c2v_cards_premul.glb", position=[0, 0, 0]),
        o("model", src="input:c2v_cards_straight.glb", position=[1.4, 0, 0], blend="straight"),
        o("camera", position=[0, 0, 4.2], target=[0, 0, 0], fov=40),
        o("lights", lights=[{**SUN, "cast_shadow": False}], environment=SKY)], tone_mapping="none")], duration=1.0)


def hair_over_primitive(media):
    toon_files(media)
    return comp([bg("#2050a0"), s3d([
        o("primitive", shape="sphere", size=[2.4, 2.4, 2.4], position=[0, 0, -1], segments=64, color="#e0a070"),
        o("primitive", shape="plane", size=[3, 2.2, 1], position=[0, 0, 0.5], material="basic",
          texture="input:c2v_strands.png", blend="straight", alpha_cutoff=0.004),
        o("camera", position=[0, 0, 5], target=[0, 0, 0], projection="orthographic", ortho_height=3),
        o("lights", lights=[{**SUN, "cast_shadow": False}], environment=SKY)], tone_mapping="none")], duration=1.0)


SCENES = {
    "t1_toon_primitives": Scene(primitives, [0.0, 1.0], "3d-soft"),
    "t1_toon_model": Scene(model, [0.0, 0.5, 1.0], "3d-soft"),
    "t1_hair_cards": Scene(cards, [0.0], "3d"),
    "t1_hair_over_primitive": Scene(hair_over_primitive, [0.0], "3d"),
}

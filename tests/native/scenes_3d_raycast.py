from __future__ import annotations

from pathlib import Path

from tests import fixtures_3d as F3
from tests.native import fixtures_raycast as FR
from tests.native.scenes import Scene, bg, comp
from tests.native.scenes_3d import files as i1_files
from tests.native.scenes_3d import ground, o, s3d

PARITY = {"3d_skinned_shadow": ([0.0, 0.5, 1.0, 1.5], "3d")}


def files(media: Path) -> Path:
    inp = i1_files(media)
    for name, make in (("c2v_column.glb", FR.morph_glb), ("c2v_cutout.glb", FR.cutout_glb),
                       ("c2v_skinned.glb", F3.skinned_glb)):
        if not (inp / name).exists():
            make(inp / name)
    return inp


def sun(**kw):
    return o("lights", lights=[{"type": "directional", "intensity": 3, "position": {"x": 3, "y": 5, "z": 2}}],
             environment={"color": "#ffffff", "ground_color": "#444444", "intensity": 0.6}, **kw)


def skinned_shadow(media):
    files(media)
    return comp([bg("#101820"), s3d([
        o("model", src="input:c2v_skinned.glb", animation="bend", position=[0.6, -1.1, 0]),
        o("model", src="input:c2v_skinned.glb", animation="bend", animation_offset=0.7, position=[-1.4, -1.1, -0.6],
          rotation=[0, 90, 0]),
        o("primitive", shape="box", size=[0.5, 0.5, 0.5], position=[1.9, -0.85, 0.6], color="#e63946"),
        ground(),
        o("camera", position=[0, 1.6, 5.5], target=[0, -0.2, 0], fov=45),
        sun(),
    ], shadows="pcf", tone_mapping="none")], duration=2.0)


def morph_shadow(media):
    files(media)
    return comp([bg("#101820"), s3d([
        o("model", src="input:c2v_column.glb", animation="lean", position=[-0.6, -1, 0]),
        o("model", src="input:c2v_column.glb", animation="lean", animation_offset=1.0, position=[0.9, -1, -0.4]),
        o("primitive", shape="plane", size=[8, 8, 1], rotation=[-90, 0, 0], position=[0, -1, 0], color="#9aa0a6",
          roughness=0.9),
        o("camera", position=[-1.5, 1.8, 5], target=[0, -0.4, 0], fov=45),
        o("lights", lights=[{"type": "directional", "intensity": 3, "position": {"x": -4, "y": 5, "z": 1}}],
          environment={"color": "#ffffff", "ground_color": "#444444", "intensity": 0.6}),
    ], shadows="pcf", tone_mapping="none")], duration=2.0)


def rc_alpha(media):
    files(media)
    return comp([bg("#14213d"), s3d([
        ground(),
        o("model", src="input:c2v_cutout.glb", position=[-1.2, 0.2, 0], rotation=[-35, 25, 0], scale=0.8),
        o("primitive", shape="box", size=[0.8, 0.8, 0.8], position=[1.3, -0.6, -0.3], color="#2a9d8f"),
        o("primitive", shape="plane", size=[1.2, 1.2, 1], position=[1.2, -0.3, 0.6], color="#ff4040", opacity=0.5,
          cast_shadow=False),
        o("primitive", shape="plane", size=[1.6, 1.0, 1], texture="input:c2v_masked.png", side="double",
          position=[0.2, 0.9, -1.2], rotation=[0, 200, 0], material="basic"),
        o("primitive", shape="box", size=[0.6, 0.6, 0.6], position=[0.2, -0.7, 0.9], color="#ffd166", cast_shadow=False),
        o("primitive", shape="sphere", size=[0.6, 0.6, 0.6], position=[-1.6, -0.7, 0.8], color="#ffffff",
          receive_shadow=False),
        o("camera", position=[0, 1.8, 5.2], target=[0, -0.2, 0], fov=45),
        sun(),
    ], shadows="pcf", tone_mapping="neutral", engine="raycast")], duration=1.0)


SCENES = {
    "i2_skinned_shadow": Scene(skinned_shadow, [0.0, 0.5, 1.0, 1.5], "3d"),
    "i2_morph_shadow": Scene(morph_shadow, [0.0, 0.5, 1.0], "3d"),
    "i2_rc_alpha": Scene(rc_alpha, [0.0], "3d"),
}

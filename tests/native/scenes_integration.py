from __future__ import annotations

from tests.native.scenes import Scene, bg, comp
from tests.native.scenes_3d import ground, o, s3d
from tests.native.scenes_3d_raycast import files, sun


def cutout_shadows(media):
    files(media)
    return comp([bg("#14213d"), s3d([
        ground(),
        o("model", src="input:c2v_cutout.glb", position=[-1.2, 0.2, 0], rotation=[-35, 25, 0], scale=0.8),
        o("primitive", shape="box", size=[0.8, 0.8, 0.8], position=[1.3, -0.6, -0.3], color="#2a9d8f"),
        o("primitive", shape="plane", size=[1.6, 1.0, 1], texture="input:c2v_masked.png", side="double",
          position=[0.2, 0.9, -1.2], rotation=[0, 200, 0], material="basic"),
        o("primitive", shape="plane", size=[1.2, 0.8, 1], side="double", position=[1.0, 0.4, 1.0],
          rotation=[-20, 30, 0], color="#ffd166"),
        o("camera", position=[0, 1.8, 5.2], target=[0, -0.2, 0], fov=45),
        sun(),
    ], shadows="pcf", tone_mapping="neutral")], duration=1.0)


SCENES = {
    "z_3d_cutout_shadows": Scene(cutout_shadows, [0.0], "3d"),
}

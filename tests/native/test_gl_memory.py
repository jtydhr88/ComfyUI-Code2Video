import gc
import sys

import numpy as np
import psutil
import pytest

pytestmark = [pytest.mark.native_only, pytest.mark.skipif(sys.platform != "win32", reason="private bytes hold the GPU textures on Windows")]


def test_effect_textures_of_earlier_frames_are_released():
    from code2video.render.native import thread
    from code2video.render.native.gl.fx import BLIT, run_chain
    step = {"key": "#test", "params": {}, "passes": [(False, BLIT)], "values": {}}

    def draw():
        used = []
        for i in range(160):
            run_chain(np.zeros((1080 - i % 2 * 8, 1920 - i % 2 * 8, 4), np.uint8), [step], 0.0, i)
            used.append(psutil.Process().memory_info().vms / (1 << 20))
        return max(used[20:]) - used[10]
    assert thread.call(draw) < 300


def test_ray_scenes_of_earlier_calls_are_released(tmp_path):
    from code2video.render import render_frames
    from code2video.schema.build import composition, entry, layer
    from tests import fixtures_3d as F3
    from tests.native.scenes import resolver_for
    (tmp_path / "input").mkdir()
    pos, nrm, uv, idx = F3.uv_sphere(32, 16)
    g = F3.Glb()
    attrs = {"POSITION": g.acc(pos, "VEC3", 34962, True), "NORMAL": g.acc(nrm, "VEC3", 34962), "TEXCOORD_0": g.acc(uv, "VEC2", 34962)}
    g.doc["materials"].append({"alphaMode": "BLEND", "pbrMetallicRoughness": {
        "baseColorTexture": {"index": g.image(F3.checker(2048, 8))}, "baseColorFactor": [1, 1, 1, 0.5]}})
    g.doc["meshes"].append({"primitives": [{"attributes": attrs, "indices": g.acc(idx.reshape(-1), "SCALAR", 34963), "material": 0}]})
    g.doc["nodes"].append({"mesh": 0})
    g.doc["scenes"][0]["nodes"] = [0]
    g.write(tmp_path / "input" / "ball.glb")
    objects = [entry("model", {"src": "input:ball.glb", "fit": 1.6}), entry("camera", {"position": [0, 0, 4], "target": [0, 0, 0]}),
               entry("lights", {"lights": [{"type": "directional", "intensity": 3, "position": {"x": 2, "y": 5, "z": 3}}]})]
    c = composition([layer("scene3d", {"objects": objects, "engine": "raycast", "shadows": "pcf"})], width=160, height=90, duration=1.0)
    used = []
    gc.disable()
    try:
        for _ in range(12):
            render_frames(c, [0.0], backend="native", resolver=resolver_for(tmp_path))
            used.append(psutil.Process().memory_info().vms / (1 << 20))
    finally:
        gc.enable()
    assert max(used[4:]) - used[3] < 100, used

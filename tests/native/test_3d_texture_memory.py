import gc

import numpy as np
import pytest
from PIL import Image

from code2video.render.native.three_d.raycast_engine import RaycastLayer
from code2video.render.native.three_d.client import Scene3DLayer
from code2video.render.workers import KeptWorker, WorkerError
from code2video.schema.build import entry
from tests import fixtures_3d as F3

pytestmark = pytest.mark.native_only
SIDE, COUNT = 1024, 8
TEXELS = SIDE * SIDE


def noise(seed, side=SIDE):
    small = np.random.default_rng(seed).integers(0, 256, (16, 16, 3), np.uint8)
    return Image.fromarray(small).resize((side, side), Image.BICUBIC)


def cards(path, images, alpha=None):
    g = F3.Glb()
    pos = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]], np.float32)
    uv = np.array([[0, 1], [1, 1], [1, 0], [0, 0]], np.float32)
    attrs = {"POSITION": g.acc(pos, "VEC3", 34962, True), "TEXCOORD_0": g.acc(uv, "VEC2", 34962)}
    idx = g.acc(np.array([0, 1, 2, 0, 2, 3], np.uint32), "SCALAR", 34963)
    for i, im in enumerate(images):
        g.doc["materials"].append({"pbrMetallicRoughness": {"baseColorTexture": {"index": g.image(im)}}, **({"alphaMode": alpha} if alpha else {})})
        g.doc["meshes"].append({"primitives": [{"attributes": attrs, "indices": idx, "material": i}]})
        g.doc["nodes"].append({"mesh": i, "translation": [i % 4 - 2, i // 4 - 1, 0]})
    g.doc["scenes"][0]["nodes"] = list(range(len(images)))
    g.write(path)


def scene(*objects, kind=Scene3DLayer):
    params = {"objects": [*objects, entry("camera", {"position": [0, 0, 6], "target": [0, 0, 0]}),
                          entry("lights", {"lights": [{"type": "directional", "intensity": 3, "position": {"x": 1, "y": 2, "z": 5}}]})]}
    return kind(params, "layers[0] (scene3d)", lambda p: p, None, {}, "layers/0")


@pytest.fixture
def worker(monkeypatch):
    pool = KeptWorker("tests.native.worker_3d_handlers:Textures", "info", name="c2v-3d-textures", start_timeout=120, exit_timeout=2)
    monkeypatch.setattr("code2video.render.native.three_d.client.POOL3D", pool)
    monkeypatch.setattr("code2video.render.native.three_d.client.comfy_device", lambda: None)
    yield pool
    pool.stop()


def test_a_model_s_textures_are_decoded_one_at_a_time_and_not_kept(worker, tmp_path):
    cards(tmp_path / "set.glb", [noise(i) for i in range(COUNT)])
    s = scene(entry("model", {"src": str(tmp_path / "set.glb")}))
    img = s.frame(0, 320, 180)
    assert (img[..., :3].max(-1) > 40).mean() > 0.1
    got = worker.call("textures", {"side": SIDE}, 60)[0]
    assert got["gpu"] == COUNT
    assert got["kept"] == 0 and got["peak"] < COUNT * 3 * TEXELS, got


def test_one_picture_on_many_cards_in_two_scenes_is_held_once(worker, tmp_path):
    noise(1).save(tmp_path / "photo.png")
    cards(tmp_path / "a.glb", [noise(1)] * 4)
    planes = [entry("primitive", {"shape": "plane", "texture": str(tmp_path / "photo.png"), "position": [i, 0, 0]}) for i in range(4)]
    first = scene(*planes)
    second = scene(*planes[:2], entry("model", {"src": str(tmp_path / "a.glb"), "position": [0, 1, 0]}))
    for s in (first, second):
        assert s.frame(0, 160, 90).any()
    assert worker.call("textures", {"side": SIDE}, 60)[0]["gpu"] == 1


def test_the_ray_caster_keeps_the_full_size_as_bytes(tmp_path):
    import torch
    cards(tmp_path / "set.glb", [noise(i) for i in range(4)])
    noise(9).save(tmp_path / "photo.png")
    planes = [entry("primitive", {"shape": "plane", "texture": str(tmp_path / "photo.png"), "position": [i, -2, 0]}) for i in range(4)]
    s = scene(entry("model", {"src": str(tmp_path / "set.glb")}), *planes, kind=RaycastLayer)
    assert s.frame(0, 320, 180).any()
    gc.collect()
    held, arrays = {}, {}
    for o in gc.get_objects():
        if isinstance(o, torch.Tensor) and o.dim() == 2 and o.shape[1] == 3 and o.shape[0] >= TEXELS // 4:
            held[o.untyped_storage().data_ptr()] = o.untyped_storage().nbytes()
        elif isinstance(o, dict):
            arrays.update({id(v): v.nbytes for v in list(o.values()) if isinstance(v, np.ndarray) and v.shape[:2] == (SIDE, SIDE)})
    assert sum(held.values()) < 5 * 8 * TEXELS, sum(held.values()) / TEXELS
    assert sum(arrays.values()) == 0


def test_the_ray_caster_out_of_memory_names_the_textures(tmp_path, monkeypatch):
    import torch
    from code2video.render.native.three_d import textures
    noise(1).save(tmp_path / "wall.png")

    def full(self):
        raise torch.OutOfMemoryError("CUDA out of memory.")
    monkeypatch.setattr(textures.Levels, "half", full)
    s = scene(entry("primitive", {"shape": "plane", "texture": str(tmp_path / "wall.png")}), kind=RaycastLayer)
    with pytest.raises(torch.OutOfMemoryError, match=r"layers\[0\] \(scene3d\): CUDA out of memory.*\n.*wall.png 1024 x 1024 \(5 MB\)"):
        s.frame(0, 160, 90)


@pytest.mark.parametrize("fault", ["memory", "gpu"])
def test_running_out_of_memory_names_the_textures(worker, tmp_path, fault):
    noise(1).save(tmp_path / "wall.png")
    noise(3, 512).save(tmp_path / "floor.jpg")
    cards(tmp_path / "place.glb", [noise(2)])
    s = scene(entry("primitive", {"shape": "plane", "texture": str(tmp_path / "wall.png")}),
              entry("primitive", {"shape": "plane", "texture": str(tmp_path / "floor.jpg")}), entry("model", {"src": str(tmp_path / "place.glb")}))
    worker.start(device=None)
    worker.call("fail", {"with": fault}, 60)
    with pytest.raises((WorkerError, MemoryError)) as e:
        s.frame(0, 160, 90)
    text = str(e.value)
    assert "layers[0] (scene3d)" in text and "wall.png 1024 x 1024 (5 MB)" in text and "place.glb image 0 1024 x 1024 (5 MB)" in text
    assert "floor.jpg 512 x 512 (1 MB)" in text and "take up to 12 MB" in text, text
    assert s.frame(0, 160, 90).any(), "the next draw starts afresh"

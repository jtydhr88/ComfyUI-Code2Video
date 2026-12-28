from __future__ import annotations

import copy
import json

import numpy as np
import pytest
from PIL import Image

from tests import test_3d_api as T3  # noqa: E402

pytestmark = [pytest.mark.native_only, pytest.mark.api]
SIX = {"3d_model": [0.0, 0.5, 1.2], "3d_primitive": [0.0, 1.0, 2.0], "3d_camera": [0.0, 1.5, 2.9],
       "3d_lights": [0.0, 1.0, 2.0, 2.9], "3d_turntable": [0.2, 2.0, 3.9], "3d_cards": [0.2, 1.0, 2.0, 3.9]}


class Raycast:
    def __init__(self, srv, engine: str | None = "raycast"):
        self.srv, self.engine = srv, engine

    def run(self, prompt: dict) -> dict:
        p = copy.deepcopy(prompt)
        for n in p.values():
            if n["class_type"] == "C2V_3DScene" and self.engine:
                n["inputs"]["engine"] = self.engine
        return self.srv.run(p, backend="native")

    def __getattr__(self, name):
        return getattr(self.srv, name)


@pytest.fixture(scope="module")
def srv(tmp_path_factory, comfy_session):
    from tests import fixtures_3d as F3
    from tests.media_fixtures import make_image, make_video
    media = tmp_path_factory.mktemp("media3d")
    make_image(media / "c2v_test_image.png")
    make_video(media / "c2v_test_video.mp4")
    F3.animated_glb(media / "c2v_test_arm.glb")
    F3.product_glb(media / "c2v_test_product.glb")
    F3.skinned_glb(media / "c2v_test_skinned.glb")
    F3.equirect(media / "c2v_test_sky.png")
    F3.card(media / "c2v_test_card2.png", (40, 120, 220), "B")
    F3.card(media / "c2v_test_card3.png", (240, 170, 40), "C")
    for f in media.iterdir():
        comfy_session.upload(f)
    return comfy_session


def frames(server, name, times, tmp_path, engine="raycast"):
    from tests.native.api_frames import prompt_with_frames
    prompt, save = prompt_with_frames(name, times, "native")
    h = Raycast(server, engine).run(prompt)
    assert h["status"]["status_str"] == "success", json.dumps(h["status"]["messages"])[-3000:]
    out = []
    for i, item in enumerate(h["outputs"][save]["images"]):
        p = server.download(item, tmp_path / f"{name}_{engine}_{i}.png")
        out.append(np.asarray(Image.open(p).convert("RGB")))
    return out


@pytest.mark.parametrize("name", ["model", "primitive", "camera", "lights", "turntable", "cards"])
def test_example_checks_raycast(srv, tmp_path, name):
    getattr(T3, f"test_{name}_example")(Raycast(srv), tmp_path)


@pytest.mark.parametrize("name", list(SIX))
def test_example_raycast_matches_chrome(srv, tmp_path, name):
    from tests.native import harness as Hn
    times, ref = Hn.ref_frames(name)
    assert times == SIX[name]
    for t, img, r in zip(times, frames(srv, name, times, tmp_path), ref):
        Hn.assert_close(img, r, "3d", where=f"{name} raycast t{t}")


def test_skinned_shadow_example(srv, tmp_path):
    from tests.native import harness as Hn
    from tests.test_api_workflows import decode, run_example
    _, _, path, wall = run_example(Raycast(srv, None), "3d_skinned_shadow", tmp_path)
    info, f = decode(path)
    assert info["codec"] == "h264" and (info["width"], info["height"]) == (640, 360) and len(f) == 60
    d = [np.abs(f[0].astype(int) - f[i].astype(int)).mean() for i in (15, 30, 59)]
    assert d[1] > 2 and d[0] > 1 and d[2] < d[1], f"the tube bends and comes back: {d}"
    print(f"3d_skinned_shadow: {wall:.1f}s wall")
    times, ref = Hn.ref_frames("3d_skinned_shadow")
    for t, img, r in zip(times, frames(srv, "3d_skinned_shadow", times, tmp_path, None), ref):
        Hn.assert_close(img, r, "3d", where=f"3d_skinned_shadow t{t}")


def test_passes_show_the_scene_and_not_its_reflection():
    from code2video.catalogue import _comfy_on_path
    _comfy_on_path()
    from code2video.nodes.three_d import Scene3D
    from code2video.nodes.three_d_passes import Passes3D
    from code2video.render.native.three_d.passes import scene3d_layers
    box = {"v": 1, "kind": "primitive", "params": {"shape": "box", "color": "{{tint}}"}}
    made = Scene3D.execute(objects={"object0": box}, reflection=0.85).result[0]
    assert len(made["children"]) == 2 and scene3d_layers([made]) == [made["children"][1]]
    with pytest.raises(ValueError, match=r"uses form values \(tint\).*Connect the Composition instead"):
        Passes3D.execute(made)


def test_passes_example(srv, tmp_path):
    prompt = json.loads((T3.EXAMPLES / "3d_passes.json").read_text("utf-8"))
    h = srv.run(prompt)
    assert h["status"]["status_str"] == "success", json.dumps(h["status"]["messages"])[-3000:]

    def images(node):
        return [np.asarray(Image.open(srv.download(it, tmp_path / f"p{node}_{i}.png")).convert("RGB")).astype(int)
                for i, it in enumerate(h["outputs"][node]["images"])]
    depth, normal, mask, ids, ao, shadow = (images(n) for n in ("31", "32", "34", "35", "36", "38"))
    assert all(len(x) == 3 and x[0].shape == (360, 640, 3) for x in (depth, normal, mask, ids, ao, shadow))
    d = depth[0][..., 0]
    assert d[5, 5] == 0 and d.max() == 255, "empty is black, the nearest surface white"
    assert d[340, 320] > d[150, 320] > 0, "the ground nearer the camera is brighter"
    n = normal[0]
    assert n[340, 320, 1] > 180 and n[5, 5].sum() == 0, "the ground faces up in view space (green)"
    assert 200 < (mask[0][..., 0] > 128).sum() < 640 * 360 / 4, "object 3 (the arm) alone"
    assert not np.array_equal(mask[0], mask[2]), "the arm's clip turns it"
    assert len({tuple(c) for c in ids[0].reshape(-1, 3)[::97]}) >= 4, "one colour per object"
    assert ao[0][..., 0].min() < 200 and ao[0][5, 5, 0] == 255, "occlusion near the contacts, open elsewhere"
    assert (shadow[0][..., 0] > 128).sum() > 500, "the box and sphere shadow the ground"

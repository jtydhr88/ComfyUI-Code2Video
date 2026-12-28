from __future__ import annotations

import json
from io import BytesIO

import numpy as np
import pytest

from tests import fixtures_3d as F3
from tests.comfy_server import ComfyServer
from tests.media_fixtures import make_image, make_video, read_code
from tests.test_api_workflows import EXAMPLES, decode, run_example

BOTH_BACKENDS = True


@pytest.fixture(scope="module")
def comfy(tmp_path_factory, comfy_session):
    srv = comfy_session
    media = tmp_path_factory.mktemp("media")
    make_image(media / "c2v_test_image.png")
    make_video(media / "c2v_test_video.mp4")
    F3.animated_glb(media / "c2v_test_arm.glb")
    F3.product_glb(media / "c2v_test_product.glb")
    F3.equirect(media / "c2v_test_sky.png")
    F3.card(media / "c2v_test_card2.png", (40, 120, 220), "B")
    F3.card(media / "c2v_test_card3.png", (240, 170, 40), "C")
    F3.skinned_glb(media / "c2v_test_skinned.glb")
    F3.toon_glb(media / "c2v_test_toon.glb")
    F3.hair_cards_glb(media / "c2v_test_cards.glb", True)
    for f in media.iterdir():
        srv.upload(f)
    yield srv


def render(comfy, name, tmp_path, w, h, n):
    prompt, hist, path, wall = run_example(comfy, name, tmp_path)
    info, frames = decode(path)
    assert (info["width"], info["height"]) == (w, h) and len(frames) == n and info["codec"] == "h264"
    print(f"{name}: {wall:.1f}s wall")
    return hist, frames


def mask(img, rgb, tol=40):
    return np.abs(img.astype(int) - np.array(rgb)).max(-1) < tol


def red(img):
    return (img[..., 0].astype(int) > 150) & (img[..., 0].astype(int) > img[..., 2].astype(int) + 60)


def diff(a, b):
    return np.abs(a.astype(int) - b.astype(int)).mean()


def test_model_example(comfy, tmp_path):
    _, f = render(comfy, "3d_model", tmp_path, 640, 360, 60)
    boxes = []
    for i in (0, 15, 30):
        ys, xs = np.nonzero(red(f[i]))
        boxes.append((xs.min(), xs.max(), len(xs)))
    assert all(b[2] > 2000 for b in boxes), boxes
    assert diff(f[0], f[15]) > 1 and diff(f[0], f[30]) > 1, "the spin clip turns the model"
    w = [b[1] - b[0] for b in boxes]
    assert w[1] < 0.7 * w[0] and w[2] > 0.85 * w[0], f"a quarter turn foreshortens the arm: {boxes}"


def test_primitive_example(comfy, tmp_path):
    _, f = render(comfy, "3d_primitive", tmp_path, 640, 360, 90)
    pink = [int(mask(x[:, :240], (230, 80, 120), 50).sum()) for x in (f[0], f[60])]
    assert min(pink) > 2000, f"the IMAGE texture on the card: {pink}"
    corner = f[30][150:170, 100:125].astype(int)
    assert np.abs(corner - np.array([20, 33, 61])).max() < 30, "the image's transparent corner shows the background"
    screen = (slice(160, 250), slice(400, 530))
    assert diff(f[10][screen], f[40][screen]) > 3, "the video texture plays"
    torus = (slice(150, 250), slice(260, 380))
    assert diff(f[0][torus], f[22][torus]) > 5, "the torus turns (Animate rotation_x)"
    assert int(mask(f[45][40:130, 220:420], (180, 140, 20), 70).sum()) > 1500, "extruded Bebas Neue text"
    assert int(mask(f[45][240:320, 270:370], (230, 70, 120), 60).sum()) > 400, "extruded SVG heart"


def test_camera_example(comfy, tmp_path):
    _, f = render(comfy, "3d_camera", tmp_path, 640, 360, 90)
    bg = np.array([11, 19, 43])
    fg = [int((np.abs(x.astype(int) - bg).max(-1) > 40).sum()) for x in (f[0], f[45], f[89])]
    assert fg[0] < fg[1] < fg[2], f"the camera pushes in: {fg}"
    assert diff(f[85], f[89]) < diff(f[40], f[44]), "the move eases out"


def test_lights_example(comfy, tmp_path):
    _, f = render(comfy, "3d_lights", tmp_path, 640, 360, 90)
    floor = (slice(250, 350), slice(0, 640))
    lum = [float(f[i][floor].mean()) for i in (0, 30, 60)]
    assert lum[0] + 20 < lum[2], f"the spot intensity is animated: {lum}"
    assert diff(f[60], f[89]) > 1, "the light rig turns (Animate rotation_y on the lights)"


def test_turntable_example(comfy, tmp_path):
    _, f = render(comfy, "3d_turntable", tmp_path, 1280, 720, 120)
    blue = [int(((x[..., 2].astype(int) > 120) & (x[..., 2].astype(int) > x[..., 0].astype(int) + 60)).sum())
            for x in (f[0], f[60], f[119])]
    assert blue[0] < blue[1] < blue[2], f"the camera pushes in on the bottle: {blue}"
    title = (slice(40, 140), slice(400, 880))
    ink = [int((f[i][title].min(-1) > 200).sum()) for i in (5, 60)]
    assert ink[0] < 50 < ink[1], f"the DOM title enters over the 3D layer: {ink}"


def test_cards_example(comfy, tmp_path):
    _, f = render(comfy, "3d_cards", tmp_path, 960, 540, 120)
    blue = [int(mask(x, (40, 120, 220), 40).sum()) for x in (f[0], f[60], f[119])]
    orange = [int(mask(x, (240, 170, 40), 40).sum()) for x in (f[0], f[60], f[119])]
    assert blue[0] < blue[1] and orange[0] < orange[1], (blue, orange)
    assert blue[2] > blue[1] and orange[2] > orange[1], "the camera dollies in"
    assert mask(f[119], (0, 0, 0), 8).sum() < 50, "masked texture corners are transparent, not black"


def test_assembly_example(comfy, tmp_path):
    _, f = render(comfy, "3d_assembly", tmp_path, 960, 540, 120)
    reds = [np.argwhere(red(x)) for x in (f[10], f[110])]
    assert reds[1][:, 1].mean() > reds[0][:, 1].mean() + 150, "the car group drives right"
    white = np.argwhere(mask(f[110], (255, 255, 255), 40))
    box = white[(white[:, 0] > reds[1][:, 0].min() - 40) & (white[:, 0] < reds[1][:, 0].max() + 40)]
    r = reds[1]
    inside = ((r[:, 1] >= box[:, 1].min()) & (r[:, 1] <= box[:, 1].max()) & (r[:, 0] >= box[:, 0].min())
              & (r[:, 0] <= box[:, 0].max())).sum()
    assert len(box) and inside > 3000, "the bracket follows the car"


def test_materials_example(comfy, tmp_path):
    _, f = render(comfy, "3d_materials", tmp_path, 960, 540, 120)
    beam = f[60][20:150, 300:420].astype(int).mean()
    side = f[60][20:150, 820:950].astype(int).mean()
    assert beam > side + 10, "the spot light's shaft lights the air"
    assert diff(f[0], f[119]) > 1


def test_embers_example(comfy, tmp_path):
    _, f = render(comfy, "3d_embers", tmp_path, 960, 540, 150)
    warm = [(x[..., 0].astype(int) > 150) & (x[..., 0].astype(int) > x[..., 2].astype(int) + 80) for x in f]
    assert all(w.sum() > 300 for w in warm[::30]), "glowing embers on every frame from the first"
    sky = (slice(0, 120), slice(0, 960))
    assert diff(f[0][sky], f[10][sky]) > 0.5, "the embers drift"
    halo = f[75].astype(int)
    assert ((halo[..., 0] > 30) & (halo[..., 0] < 100) & (halo[..., 0] > halo[..., 2] + 15)).sum() > 21000, \
        "bloom: a warm glow around the embers (about 16500 such pixels with bloom 0)"


def test_robots_example(comfy, tmp_path):
    for name in ("c2v_toy_robot.glb", "c2v_toy_robot_blue.glb"):
        comfy.upload(EXAMPLES.parent / "media" / name)
    _, f = render(comfy, "3d_robots", tmp_path, 1280, 720, 120)
    left, right = np.s_[180:600, 300:580], np.s_[180:600, 660:1280]
    assert np.abs(f[3][left].astype(int) - f[48][left].astype(int)).max() > 100, "the white robot waves"

    def blue(frame):
        px = frame[right].astype(int)
        return np.nonzero((px[..., 2] - px[..., 0] > 40).any(0))[0].mean()
    assert blue(f[30]) > blue(f[60]) + 60 and blue(f[60]) > blue(f[110]) + 60, "the blue robot walks in from the right"


def test_toon_example(comfy, tmp_path):
    _, f = render(comfy, "3d_toon", tmp_path, 640, 360, 120)
    floor = f[0][215:275].astype(int)
    assert ((floor[..., 2] > floor[..., 0] + 15) & (floor[..., 2] < 200)).sum() > 1500, "shadows tinted blue-grey"
    cards = f[0][120:240, 290:350].astype(int)
    assert ((cards[..., 0] > cards[..., 2] + 60) & (cards[..., 0] > 120)).mean() > 0.2, "red front strands on top"
    assert diff(f[0], f[60]) > 1, "the clip bends and the figure turns"


def test_layers_import_example(comfy, tmp_path):
    hist, f = render(comfy, "layers_import", tmp_path, 858, 420, 60)
    comp = json.loads(hist["outputs"]["22"]["text"][0])
    grp = comp["layers"][1]
    assert grp["kind"] == "group" and [c["kind"] for c in grp["children"]] == ["image", "image"]
    photo, card = grp["children"]
    assert photo["name"] == "photo" and card["name"] == "card"
    tp = photo["chain"][0]["params"]
    assert abs(tp["x"] - 240 / 858) < 1e-4 and abs(tp["y"] - 210 / 419) < 1e-4
    tc = card["chain"][0]["params"]
    assert tc["rotation"] == 15.0 and tc["opacity"] == 0.8 and tc["scale"] == [-1.0, 1.0]
    assert abs(card["params"]["width"] - 320 / 858) < 1e-4
    last = f[59]
    assert mask(last[100:300, 100:300], (230, 80, 120), 40).mean() > 0.2, "the photo at its pixel box"
    assert mask(last[60:110, 40:140], (29, 53, 87), 20).mean() > 0.8, "the masked corner shows the background"
    assert mask(last[250:330, 620:740], (40, 120, 220), 70).mean() > 0.5, "the rotated card"
    assert diff(f[0], f[30]) > 5, "the fade-in of the group"


@pytest.mark.neutral
def test_examples_are_listed():
    names = {p.stem for p in EXAMPLES.glob("*.json")}
    assert {"3d_model", "3d_primitive", "3d_camera", "3d_camera_cuts", "3d_fisheye", "3d_lights", "3d_turntable", "3d_cards", "3d_assembly", "3d_materials",
            "3d_embers", "3d_toon", "layers_import"} <= names


@pytest.fixture
def nodes(tmp_path, monkeypatch):
    import sys
    from tests.comfy_server import COMFY
    if str(COMFY) not in sys.path:
        sys.path.insert(0, str(COMFY))
    monkeypatch.setattr("code2video.media._comfy_roots", lambda: {"temp": tmp_path})
    from code2video.nodes import three_d
    return three_d


def test_file_3d_model_info_and_camera_info(nodes, tmp_path):
    from comfy_api.latest import Types
    glb = F3.animated_glb(tmp_path / "arm.glb")
    o = nodes.Model3D.execute(model_3d=Types.File3D(BytesIO(glb.read_bytes()), file_format="glb")).result[0]
    assert o["kind"] == "model" and o["params"]["src"].startswith("sha256:") and o["params"]["src"].endswith(".glb")
    info = [{"position": {"x": 1, "y": 2, "z": 3}, "quaternion": {"x": 0, "y": 0.7071, "z": 0, "w": 0.7071},
             "scale": {"x": 2, "y": 2, "z": 2}, "animation": {"clip": 1, "time": 0.25}}]
    p = nodes.Model3D.execute(model_3d=Types.File3D(str(glb)), model_info=info).result[0]["params"]
    assert p["position"] == [1, 2, 3] and p["quaternion"] == [0, 0.7071, 0, 0.7071] and p["scale_xyz"] == [2, 2, 2]
    assert p["animation"] == "1" and p["animation_offset"] == 0.25 and "rotation" not in p
    cam = {"position": {"x": 0, "y": 1, "z": 6}, "target": {"x": 0, "y": 0, "z": 0}, "fov": 35, "zoom": 1,
           "cameraType": "perspective", "quaternion": {"x": 0, "y": 0, "z": 0, "w": 1}}
    c = nodes.Camera3D.execute(cameras={"camera0": cam, "camera1": [cam, {**cam, "useCustomUp": True}]},
                               times="0, 1, 2", easing="linear").result[0]["params"]
    assert [k["t"] for k in c["keys"]] == [0, 1, 2] and "quaternion" not in c["keys"][0]
    assert c["keys"][2]["quaternion"] == [0, 0, 0, 1] and c["keys"][0]["position"] == [0, 1, 6]
    k = nodes.Camera3D.execute(cameras={"camera0": {**cam, "zoom": 2}}).result[0]["params"]["keys"][0]
    assert k["fov"] == pytest.approx(17.92, abs=0.01) and "zoom" not in k
    with pytest.raises(ValueError, match="2 camera"):
        nodes.Camera3D.execute(cameras={"camera0": cam, "camera1": cam}, times="0")
    lights = [{"type": "point", "color": "#ff0000", "intensity": 5}]
    lt = nodes.Lights3D.execute(light="none", lights_json=json.dumps(lights), fill=0.3).result[0]["params"]
    assert lt["lights"] == lights
    assert lt["environment"] == {"color": "#ffffff", "ground_color": "#606060", "intensity": 0.3}
    assert "environment" not in nodes.Lights3D.execute(light="none", fill=0.0).result[0]["params"]


@pytest.mark.neutral
def test_transform_3d_writes_offsets_from_the_identity(nodes):
    from code2video.schema import validate
    from code2video.schema.build import composition, layer
    box = nodes.Primitive3D.execute(shape="box", width=1.0, height=1.0, color="#ffffff", position_x=1.0).result[0]
    assert nodes.Transform3D.execute(target=box).result[0] == box, "an untouched node adds nothing"
    t = nodes.Transform3D.execute(target=box, x=0.5, y=0.0, rotation_y=0.0).result[0]
    assert t["chain"][-1]["params"] == {"x": 0.5} and box["chain"] == []
    assert validate(composition([layer("scene3d", {"objects": [t]})])).ok


@pytest.mark.neutral
def test_emitter_node_writes_name_time_offset_and_min_size(nodes):
    from code2video.schema import validate
    from code2video.schema.build import composition, layer
    e = nodes.Emitter3D.execute(name=" sparks ", time_offset=12.5, min_size=0.003, rate=50.0).result[0]
    assert e["kind"] == "emitter" and e["params"] == {"name": "sparks", "time_offset": 12.5, "min_size": 0.003,
                                                      "rate": 50.0}
    assert nodes.Emitter3D.execute().result[0]["params"] == {}
    assert validate(composition([layer("scene3d", {"objects": [e]})])).ok


def test_layers_group_from_tensors(nodes):
    import torch
    img = torch.zeros(1, 20, 40, 4)
    img[..., 0] = 1
    img[..., 3] = 1
    img[:, :10, :10, 3] = 0
    doc = {"version": 1, "layers": [
        {"image": torch.ones(2, 10, 10, 3), "type": "raster", "x": 50, "y": 0, "z_index": 2, "visible": False},
        {"image": img, "type": "raster", "x": 0, "y": 0, "z_index": 1, "blend_mode": "screen"}]}
    g = nodes.layers_group(doc)
    kids = g["children"]
    assert len(kids) == 3 and kids[0]["chain"][0]["params"]["blend"] == "screen", "z order, batch frames expanded"
    assert all(k["chain"][0]["params"]["opacity"] == 0.0 for k in kids[1:]), "hidden layers are kept at opacity 0"
    assert kids[1]["chain"][0]["params"]["x"] == round(55 / 60, 6), "canvas = placed extent (60 x 20)"
    from code2video.media import MediaResolver
    from PIL import Image
    a = np.asarray(Image.open(MediaResolver().resolve(kids[0]["params"]["src"])))
    assert a.shape[-1] == 4 and a[0, 0, 3] == 0 and a[15, 30, 3] == 255, "image alpha becomes the layer's alpha"

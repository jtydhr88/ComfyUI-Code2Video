import json
import math
import struct

import numpy as np
import pytest

from code2video.schema.build import composition, entry, keyframes, layer  # noqa: E402
from tests import fixtures_3d as F3  # noqa: E402
from tests.media_fixtures import make_video, read_code  # noqa: E402
from tests.native import harness as Hn  # noqa: E402
from tests.native.fixtures_3d_pygfx import H, W, bbox, cam, close_worker, lit, media, near, obj, scene, shots  # noqa: E402, F401
from tests.native.scenes import resolver_for  # noqa: E402
from tests.native.scenes_3d import SCENES  # noqa: E402

pytestmark = pytest.mark.native_only


def session(c, media):
    from code2video.render import prepare
    from code2video.render.native import NativeSession
    from code2video.render.native.thread import call
    return call(NativeSession, prepare(c, resolver=resolver_for(media)), False, "auto")


def frame(s, n):
    from code2video.render.native.thread import call
    return call(s.frame, n)


@pytest.mark.parametrize("name", [n for n, s in SCENES.items() if s.parity])
def test_matches_chrome(name, media):
    sc = SCENES[name]
    refs = Hn.ref_frames(name)
    assert refs is not None, f"no Chrome references for {name} in tests/refs/chrome"
    times, ref = refs
    assert times == sc.times, "scene times changed: regenerate its references"
    for t, img, r in zip(times, shots(sc.build(media), times, resolver_for(media)), ref):
        Hn.assert_close(img, r, sc.cls, where=f"{name} t{t}")


@pytest.mark.parametrize("name", list(SCENES))
def test_golden(name, media):
    sc = SCENES[name]
    s = session(sc.build(media), media)
    bad = []
    for t in sc.times:
        n = min(round(t * s.fps), s.frames - 1)
        r = Hn.golden(name, n, frame(s, n))
        if not r.ok:
            bad.append(f"f{n}: {r}")
    assert not bad, bad


@pytest.mark.parametrize("name", ["i1_primitives", "i1_model", "i1_lights", "i1_textures", "i1_skinned",
                                  "i1_layered"])
def test_order_independent(name, media):
    sc = SCENES[name]
    s = session(sc.build(media), media)
    n = s.frames
    picks = sorted({0, n // 5, n // 3, n // 2, (2 * n) // 3, n - 1})
    bad = Hn.order_independent(lambda f: frame(s, f), picks,
                               lambda: (lambda f, s2=session(sc.build(media), media): frame(s2, f)))
    assert bad == []


def test_static_3d_layer_stays(media):
    still = layer("scene3d", {"objects": [obj("primitive", shape="torus", color="#4cc9f0"), cam()], "width": 0.5},
                  chain=[entry("transform", {"x": 0.25})])
    mover = layer("shape", {"width": 0.1, "height": 0.2, "fill": "#ffd166"},
                  chain=[entry("transform", {"x": keyframes((0, 0.6), (1, 0.9)), "y": 0.5})])
    s = session(composition([layer("background", {"fill": "#101820"}), still, mover], width=W, height=H,
                            duration=1.0), media)
    imgs = [frame(s, n) for n in range(0, 30, 3)]
    assert Hn.static_region_changes(imgs, (0, 0, W // 2 - 2, H)) == 0


@pytest.mark.parametrize("shape", ["box", "sphere", "plane", "cylinder", "cone", "torus"])
def test_primitives_draw_centred(shape):
    img = shots(scene(obj("primitive", shape=shape, color="#ff4040", material="basic"), cam()), [0])[0]
    b = bbox(near(img, (255, 64, 64)))
    assert b and abs((b[0] + b[2]) / 2 - W / 2) < 3 and abs((b[1] + b[3]) / 2 - H / 2) < 3, (shape, b)


def test_text_and_svg_extrude():
    t400, t700 = (shots(scene(obj("primitive", shape="text", text="Hob", weight=w, text_size=0.8, color="#ffffff",
                                  material="basic"), cam()), [0])[0] for w in (400, 700))
    ink = [int(lit(x, 128).sum()) for x in (t400, t700)]
    assert ink[0] > 400 and ink[1] > ink[0] * 1.15, f"Inter 700 is heavier than 400: {ink}"
    b = bbox(lit(t400, 128))
    assert abs((b[0] + b[2]) / 2 - W / 2) < 4 and abs((b[1] + b[3]) / 2 - H / 2) < 6, b
    o = t400[:, b[0]:b[0] + (b[2] - b[0]) // 3]
    hole = lit(o, 128)[(b[1] + b[3]) // 2 + 6]
    assert hole.any() and not hole.all(), "the counter of 'b' / 'o' is a hole"
    tri = shots(scene(obj("primitive", shape="svg", path="M0 0 L10 0 L5 8 Z", size=[2, 2, 1], color="#40ff40",
                          material="basic"), cam()), [0])[0]
    rows = near(tri, (64, 255, 64)).sum(1)
    top, bottom = np.nonzero(rows)[0][[0, -1]]
    assert rows[top + 2] > rows[bottom - 2] * 3, "SVG y points down: the apex at y = 8 is at the bottom"
    walls = shots(scene(obj("primitive", shape="text", text="O", text_size=1.2, depth=0.6, bevel=0.04,
                            rotation=[0, 50, 0], color="#ffffff"), cam()), [0])[0]
    assert lit(walls, 40).sum() > 1500, "side walls and bevel survive back-face culling"
    zh = shots(scene(obj("primitive", shape="text", text="中文", font="Noto Sans SC", text_size=1, material="basic"),
                     cam()), [0])[0]
    assert lit(zh, 128).sum() > 600


def test_outlines_fill_nonzero():
    from code2video.render.native.three_d.outlines import shapes_of, svg_rings

    def area(d):
        return sum(s.area for s in shapes_of(svg_rings(d, 4)))
    assert area("M0 0 H10 V10 H0 Z M5 2 H15 V8 H5 Z") == pytest.approx(130), "overlapping strokes add up"
    assert area("M0 0 H10 V10 H0 Z M3 3 V7 H7 V3 Z") == pytest.approx(84), "a reversed contour is a counter"
    assert area("M0 0 H10 V10 H0 Z M3 3 V7 H7 V3 Z M4 4 H6 V6 H4 Z") == pytest.approx(88), "an island in a counter"


def test_alpha_is_premultiplied_over_layers():
    below = [layer("shape", {"shape": "rect", "width": 1, "height": 1, "fill": "#0000ff"})]
    half = obj("primitive", shape="plane", size=[1.2, 1.2, 1], color="#ff0000", material="basic", opacity=0.5)
    img = shots(scene(half, cam(), bg=None, below=below), [0])[0]
    c = img[H // 2, W // 2, :3].astype(int)
    assert abs(c[0] - 128) < 6 and c[1] < 6 and abs(c[2] - 128) < 6, f"half red over blue: {c}"
    assert (img[5, 5, :3] == (0, 0, 255)).all()
    solid = obj("primitive", shape="sphere", size=[2, 2, 2], color="#ff0000", material="basic")
    img = shots(scene(solid, cam(), bg=None, below=below), [0])[0]
    m = near(img, (255, 0, 0), 4)
    ys, xs = np.nonzero(m ^ np.roll(m, 1, 1))
    mixed = [p for y, x in zip(ys[::7], xs[::7]) for p in img[y, x - 2:x + 3, :3].astype(int) if 20 < p[0] < 235]
    assert mixed and all(abs(int(p[0]) + int(p[2]) - 255) < 12 and p[1] < 6 for p in mixed), "no fringe"
    rgba = shots(scene(half, cam(), bg=None), [0], transparent=True)[0]
    assert rgba.shape[-1] == 4 and abs(int(rgba[H // 2, W // 2, 3]) - 128) < 4 and rgba[5, 5, 3] == 0
    assert abs(int(rgba[H // 2, W // 2, 0]) - 255) < 4


def test_transform_and_animate_on_objects():
    box = lambda chain: obj("primitive", size=[0.6, 0.6, 0.6], color="#ffffff", material="basic", chain=chain)  # noqa: E731
    cx = lambda img: np.nonzero(lit(img, 128))[1].mean()  # noqa: E731
    base = shots(scene(box(None), cam()), [0])[0]
    assert cx(shots(scene(box([entry("transform", {"x": 1.0})]), cam()), [0])[0]) - cx(base) > 20
    back = shots(scene(obj("primitive", size=[0.6, 0.6, 0.6], color="#ffffff", material="basic", position=[1, 0, 0],
                           chain=[entry("transform", {"x": -1.0})]), cam()), [0])[0]
    assert np.array_equal(back, base)
    a, b = shots(scene(box([entry("animate", {"property": "position", "value": keyframes((0, [-1, 0, 0]), (2, [1, 0, 0]))}),
                            entry("animate", {"property": "params.color",
                                              "value": keyframes((0, "#ff0000"), (2, "#0000ff"))})]), cam()), [0, 1.95])
    assert cx(a) < W / 2 - 20 and cx(b) > W / 2 + 20 and a[..., 0].max() > 200 and b[..., 2].max() > 200
    a, b = shots(scene(box(None), cam(chain=[entry("animate", {"property": "fov", "value": keyframes((0, 60), (2, 20))})])),
                 [0, 1.95])
    assert lit(b, 128).sum() > 4 * lit(a, 128).sum()
    rolled = shots(scene(obj("primitive", size=[2, 0.2, 0.2], color="#ffffff", material="basic"),
                         cam(chain=[entry("transform", {"rotation": 90})])), [0])[0]
    bb = bbox(lit(rolled, 128))
    assert bb[3] - bb[1] > 3 * (bb[2] - bb[0])


def test_camera_keys_orthographic_near_far():
    target = obj("primitive", size=[1, 1, 1], color="#ffffff", material="basic")
    a, m, b = shots(scene(target, cam(keys=[{"t": 0, "position": [0, 0, 8]},
                                            {"t": 2, "position": [0, 0, 3], "easing": "linear"}])), [0, 1, 1.95])
    ink = [lit(x, 128).sum() for x in (a, m, b)]
    assert ink[0] < ink[1] < ink[2], ink
    assert np.array_equal(m, shots(scene(target, cam(position=[0, 0, 5.5])), [0])[0])
    q1 = [0, math.sin(math.radians(15)), 0, math.cos(math.radians(15))]
    got = shots(scene(target, cam(keys=[{"t": 0, "position": [0, 0, 5], "quaternion": [0, 0, 0, 1]},
                                        {"t": 2, "position": [0, 0, 5], "quaternion": q1}])), [1])[0]
    want = shots(scene(target, cam(quaternion=[0, math.sin(math.radians(7.5)), 0, math.cos(math.radians(7.5))])),
                 [0])[0]
    assert np.abs(got.astype(int) - want.astype(int)).max() <= 1
    near_box = obj("primitive", size=[0.5, 0.5, 0.5], position=[-1, 0, 2], color="#ff0000", material="basic")
    far_box = obj("primitive", size=[0.5, 0.5, 0.5], position=[1, 0, -4], color="#00ff00", material="basic")
    persp, ortho = (shots(scene(near_box, far_box, cam(projection=p, ortho_height=4)), [0])[0]
                    for p in ("perspective", "orthographic"))
    size = lambda img, c: (lambda b: b[2] - b[0])(bbox(near(img, c)))  # noqa: E731
    assert size(persp, (255, 0, 0)) > 2 * size(persp, (0, 255, 0))
    assert abs(size(ortho, (255, 0, 0)) - size(ortho, (0, 255, 0))) <= 1
    assert abs(size(ortho, (255, 0, 0)) - 0.5 / 4 * H) < 3
    clipped = shots(scene(near_box, far_box, cam(far=6)), [0])[0]
    assert near(clipped, (255, 0, 0)).sum() > 100 and near(clipped, (0, 255, 0)).sum() == 0, "far plane"


def test_an_environment_leaves_the_background_when_it_is_switched_off(resolver):
    F3.equirect(resolver.roots["input"] / "sky.png")
    off, on, again = (shots(scene(obj("primitive", shape="sphere", size=[1, 1, 1]), obj("lights", env_map="input:sky.png",
                                  env_background=shown), cam()), [0], resolver)[0] for shown in (False, True, False))
    assert np.abs(on.astype(int) - off).max() > 40 and np.array_equal(again, off)


def test_lights_shadows_and_environment(resolver):
    ball = obj("primitive", shape="sphere", size=[2, 2, 2], color="#ffffff", roughness=0.8)
    img = shots(scene(ball, obj("lights", lights=[{"type": "directional", "intensity": 3,
                                                   "position": {"x": -5, "y": 0, "z": 1}}]), cam()), [0])[0]
    assert img[H // 2, W // 2 - 30, 0] > img[H // 2, W // 2 + 30, 0] + 60
    a, b = shots(scene(ball, cam(), obj("lights", lights=[{"type": "point", "intensity": keyframes((0, 0), (2, 40)),
                                                           "position": {"x": 0, "y": 0, "z": 3}}])), [0, 1.95])
    assert a[..., :3].max() < 10 and b[H // 2, W // 2, 0] > 120
    spot = shots(scene(obj("primitive", shape="plane", size=[8, 8, 1], color="#ffffff", roughness=1),
                       obj("lights", lights=[{"type": "spot", "intensity": 60, "position": {"x": 0, "y": 0, "z": 3},
                                              "outer_cone_angle": 15, "inner_cone_angle": 10}]), cam()), [0])[0]
    assert spot[H // 2, W // 2, 0] > 150 and spot[H // 2, 10, 0] < 20
    ground = obj("primitive", shape="plane", size=[8, 8, 1], rotation=[-90, 0, 0], position=[0, -0.5, 0], color="#ffffff")
    cube = obj("primitive", size=[1, 1, 1], position=[0, 0.5, 0], color="#ffffff")
    for L in ({"type": "directional", "intensity": 2, "position": {"x": -3, "y": 6, "z": 1}},
              {"type": "spot", "intensity": 80, "position": {"x": -2, "y": 5, "z": 1}, "outer_cone_angle": 40},
              {"type": "point", "intensity": 60, "position": {"x": -2, "y": 4, "z": 1}}):
        dark = {s: int((shots(scene(ground, cube, obj("lights", lights=[L]), cam(position=[0, 4, 5]), shadows=s),
                              [0])[0][..., 0] < 40).sum()) for s in ("off", "pcf")}
        assert dark["pcf"] > dark["off"] + 300, (L["type"], dark)
    F3.equirect(resolver.roots["input"] / "sky.png")
    img = shots(scene(obj("primitive", shape="sphere", size=[2, 2, 2], metalness=1, roughness=0.05),
                      obj("lights", env_map="input:sky.png", env_background=True), cam(), bg=None), [0], resolver)[0]
    assert img[5, W // 2, 0] > img[5, W // 2, 2] and img[H - 5, W // 2, 2] > img[H - 5, W // 2, 0], "sky up"
    assert img[H // 2 - 20, W // 2, :3].mean() > 60, "the mirror ball reflects the environment"
    rect = shots(scene(obj("primitive", shape="plane", size=[8, 8, 1], rotation=[-90, 0, 0], position=[0, -0.5, 0],
                           color="#ffffff", roughness=0.4),
                       obj("lights", lights=[{"type": "rectArea", "intensity": 8, "width": 2, "height": 1,
                                              "position": {"x": 0, "y": 1.5, "z": 0}}]), cam(position=[0, 3, 4])),
                 [0])[0]
    assert rect[H // 2, W // 2, 0] > 60 and rect[5, 5, 0] < 30, "rect area light"


def test_depth_of_field():
    stripes = [obj("primitive", size=[0.08, 3, 0.1], position=[-2 + i * 0.2, 0, -6], color="#ffffff", material="basic")
               for i in range(20)]
    sharp, soft = (shots(scene(*stripes, cam(dof=d, focus=5, aperture=0.01, max_blur=0.02)), [0])[0] for d in (False, True))
    row = lambda img: img[H // 2, :, 0].astype(int)  # noqa: E731
    assert np.abs(np.diff(row(soft))).sum() < 0.5 * np.abs(np.diff(row(sharp))).sum()
    ball = obj("primitive", shape="sphere", color="#ff8040", material="basic")
    rgba = shots(scene(stripes[0], ball, cam(dof=True, focus=5), bg=None), [0], transparent=True)[0]
    assert rgba[5, 5, 3] == 0 and rgba[H // 2, W // 2, 3] == 255


def test_textures_and_video_frames(resolver):
    from PIL import Image
    im = np.zeros((64, 128, 3), np.uint8)
    im[:, :64] = (255, 0, 0)
    im[:, 64:] = (0, 0, 255)
    Image.fromarray(im).save(resolver.roots["input"] / "card.png")
    card = shots(scene(obj("primitive", shape="plane", size=[2, 1, 1], texture="input:card.png", material="basic"),
                       cam()), [0], resolver)[0]
    assert near(card[H // 2, W // 2 - 20], (255, 0, 0)).all() and near(card[H // 2, W // 2 + 20], (0, 0, 255)).all()
    make_video(resolver.roots["input"] / "clip.mp4", fps=30, seconds=2.0)
    screen = obj("primitive", shape="plane", size=[2 * 640 / 360, 2, 1], video="input:clip.mp4", material="basic")
    comp = scene(screen, cam(projection="orthographic", ortho_height=2), w=640, h=360, antialias=False, duration=2)
    ts = [0, 0.5, 1.0, 1.5, 1.9]
    assert [read_code(i) for i in shots(comp, ts, resolver)] == [round(t * 30) for t in ts]
    rev = shots(comp, ts[::-1], resolver)
    assert [read_code(i) for i in rev] == [round(t * 30) for t in ts[::-1]]


def test_texture_region(resolver):
    from PIL import Image
    im = np.zeros((64, 128, 3), np.uint8)
    im[:32, :64], im[:32, 64:], im[32:, :64], im[32:, 64:] = (255, 0, 0), (0, 0, 255), (0, 255, 0), (255, 255, 0)
    Image.fromarray(im).save(resolver.roots["input"] / "quad.png")

    def plane(region):
        return shots(scene(obj("primitive", shape="plane", size=[2, 1, 1], texture="input:quad.png",
                               material="basic", texture_region=region), cam()), [0], resolver)[0]
    for region, rgb in (([0, 0, 0.5, 0.5], (255, 0, 0)), ([0.5, 0, 1, 0.5], (0, 0, 255)),
                        ([0, 0.5, 0.5, 1], (0, 255, 0)), ([0.5, 0.5, 1, 1], (255, 255, 0))):
        img = plane(region)
        assert near(img[H // 2 - 10:H // 2 + 10, W // 2 - 30:W // 2 + 30], rgb).all(), (region, img[H // 2, W // 2])
    flipped = plane([1, 0, 0, 0.5])
    assert near(flipped[H // 2, W // 2 - 20], (0, 0, 255)).all() and near(flipped[H // 2, W // 2 + 20], (255, 0, 0)).all()


def test_scene_reflection():
    import sys
    from pathlib import Path
    root = next(p for p in Path(__file__).resolve().parents if (p / "comfy_api").is_dir())
    if str(root) not in sys.path:
        sys.path.append(str(root))
    from code2video.nodes.three_d import Scene3D
    ball = obj("primitive", shape="sphere", size=[1, 1, 1], position=[0, 0.6, 0], color="#ff4040", material="basic")
    floor = obj("primitive", shape="plane", size=[20, 20, 1], rotation=[-90, 0, 0], color="#202020",
                material="basic", opacity=0.6)
    view = obj("camera", position=[0, 1.2, 5], target=[0, 0.3, 0], fov=40, keys=[
        {"t": 0, "position": [0, 1.2, 5], "target": [0, 0.3, 0]}, {"t": 1, "position": [1, 1.4, 5], "target": [0, 0.3, 0]}])
    out = Scene3D.execute({"object0": ball, "object1": floor, "object2": view}, reflection=0.8, reflection_y=0.0,
                          reflection_blur=0.0).result[0]
    mirror, main = out["children"]
    assert out["kind"] == "group" and main["kind"] == "scene3d" and mirror["name"] == "reflection"
    mc = mirror["params"]["objects"][2]["params"]
    assert mc["position"] == [0, -1.2, 5] and mc["up"] == [0, -1, 0] and mc["keys"][1]["target"] == [0, -0.3, 0]
    c = composition([layer("background", {"fill": "#000000"}), out], width=W, height=H, duration=1.0)
    img = shots(c, [0])[0]
    red = near(img, (255, 64, 64), 60)
    cols = np.nonzero(red.any(0))[0]
    ball_rows = np.nonzero(red[:, W // 2])[0]
    tint = img[..., 0].astype(int) - img[..., 1].astype(int)
    below = tint[ball_rows.max() + 4:, cols.min():cols.max() + 1]
    assert (below > 40).any(), "the ball shows in the floor below it"
    plain = shots(composition([layer("background", {"fill": "#000000"}), main], width=W, height=H, duration=1.0),
                  [0])[0]
    assert (plain[..., 0].astype(int) - plain[..., 1].astype(int))[ball_rows.max() + 4:].max() < 20


def test_passes_depth_normal_object_id(media):
    from code2video.render.native.three_d.client import Scene3DLayer
    params = {"objects": [obj("primitive", shape="plane", size=[2, 2, 1], position=[-1.2, 0, 0], color="#ffffff"),
                          obj("primitive", shape="box", size=[1, 1, 1], position=[1.2, 0, 0], rotation=[0, 45, 0]),
                          cam(position=[0, 0, 6], fov=40)]}
    lay = Scene3DLayer(params, "test", lambda r: r, lambda *a: None, {}, "0")
    p = lay.passes(0, W, H, normal_space="world")
    d, n, ids = p["depth"], p["normal"], p["object_id"]
    assert d.shape == (H, W) and n.shape == (H, W, 3) and ids.shape == (H, W)
    plane = ids == 0
    assert plane.sum() > 1000 and (ids == 1).sum() > 500 and ids[2, 2] == -1 and np.isinf(d[2, 2])
    assert np.abs(d[plane] - 6).max() < 1e-3, "plane at z = 0 seen from z = 6: depth 6 along the view axis"
    assert np.abs(n[plane] - [0, 0, 1]).max() < 1e-2
    box = n[ids == 1]
    assert np.abs(np.linalg.norm(box, axis=-1) - 1).max() < 1e-2 and np.abs(box[:, 1]).max() < 0.05
    pv = lay.passes(0, W, H, ("normal",), normal_space="view")
    assert np.abs(pv["normal"][plane] - [0, 0, 1]).max() < 1e-2 and set(pv) == {"normal"}


@pytest.mark.parametrize("handler,want", [("NoAdapter", "no Vulkan / Direct3D 12 / Metal GPU adapter"),
                                          ("Warp", "WARP"), ("OldPygfx", "need pygfx 0.18.x")])
def test_startup_errors(handler, want):
    from code2video.render.workers import Worker, WorkerError
    with pytest.raises(WorkerError) as e:
        Worker(f"tests.native.worker_3d_handlers:{handler}", start_timeout=120).start()
    assert want in str(e.value) and "engine to raycast on the 3D Scene node" in str(e.value) and "backend" not in str(e.value), str(e.value)


def test_worker_is_reused_restarted_and_reaped(media):
    import psutil
    from code2video.render.native.three_d.client import POOL3D
    c = SCENES["i1_primitives"].build(media)
    a = shots(c, [0.5], resolver_for(media))[0]
    pid = POOL3D.worker.pid
    b = shots(c, [0.5], resolver_for(media))[0]
    assert POOL3D.worker.pid == pid and np.array_equal(a, b), "the next render reuses the worker and its scene"
    POOL3D.worker.kill()
    assert np.array_equal(shots(c, [0.5], resolver_for(media))[0], a), "a dead worker is restarted, same pixels"
    pid = POOL3D.worker.pid
    import time
    deadline = time.monotonic() + 10
    while POOL3D.worker is not None and time.monotonic() < deadline:
        time.sleep(0.1)
    assert POOL3D.worker is None and not psutil.pid_exists(pid), "closed after workers.IDLE"


def test_dropped_scenes_free_their_gpu_memory(tmp_path, monkeypatch):
    from code2video.render.native.three_d import client, worker
    from tests.native.scenes import resolver_for
    (tmp_path / "input").mkdir()
    pos, nrm, idx = F3.sphere(256, 128)
    doc, blob = F3.gltf_doc([{"pos": pos, "nrm": nrm, "idx": idx}])
    del doc["materials"], doc["meshes"][0]["primitives"][0]["material"]
    js = json.dumps(doc).encode()
    js += b" " * (-len(js) % 4)
    (tmp_path / "input" / "bare.glb").write_bytes(struct.pack("<III", 0x46546C67, 2, 28 + len(js) + len(blob)) +
                                                  struct.pack("<II", len(js), 0x4E4F534A) + js +
                                                  struct.pack("<II", len(blob), 0x004E4942) + blob)
    client.POOL3D.stop()
    monkeypatch.setattr(client.POOL3D, "handler", "tests.native.worker_3d_handlers:Counted")
    counts = []
    for i in range(worker.SCENES_KEPT + 6):
        c = scene(obj("primitive", shape="plane", size=[8, 8, 1], rotation=[-90, 0, 0], position=[0, -1, 0],
                      side="double"),
                  obj("model", src="input:bare.glb", fit=1.5),
                  obj("primitive", shape="box", size=[0.3 + 0.01 * i, 0.3, 0.3], position=[1.5, -0.8, 0]),
                  cam(position=[0, 2, 5]),
                  obj("lights", lights=[{"type": "directional", "intensity": 3, "position": {"x": 2, "y": 5, "z": 3}}]),
                  shadows="pcf", w=160, h=90)
        shots(c, [0.0], resolver_for(tmp_path))
        counts.append({**client.ask("counts", {})[0], "pid": client.POOL3D.worker.pid})
    assert len({n["pid"] for n in counts}) == 1, "one worker throughout"
    assert not any(n["torch"] for n in counts), "no ray-traced shadow pass for a model without a material or a " \
                                                "double-sided plane"
    kept = counts[worker.SCENES_KEPT - 1]["buffers"]
    assert all(n["buffers"] <= kept for n in counts[worker.SCENES_KEPT:]), [n["buffers"] for n in counts]

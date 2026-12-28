import math

import numpy as np
import pytest

from code2video.render import check_determinism, render_frames, render_video
from code2video.schema import validate
from code2video.schema.build import composition, entry, keyframes, layer
from tests import fixtures_3d as F3
from tests.scene_3d import H, W, bbox, cam, frames, lit, near, obj, scene

BOTH_BACKENDS = True


@pytest.mark.neutral
def test_validation_of_3d_objects():
    bad = scene(obj("primitive", shape="text"), obj("primitive", shape="svg"), obj("primitive", shap="box"),
                obj("lights", lights=[{"type": "laser"}]), obj("camera", keys=[{"t": 2}, {"t": 1}, {"x": 1}]),
                obj("model", src="input:a.txt"), entry("nope", {}),
                obj("primitive", chain=[entry("enter", {"preset": "fade"}),
                                        entry("animate", {"property": "colour", "value": "#fff"}),
                                        entry("animate", {"property": "shape", "value": "box"}),
                                        entry("animate", {"property": "params.color", "value": 5}),
                                        entry("transform", {"anchor": [0, 0]})]))
    text = validate(bad).text()
    for want in ("shape text needs text", "shape svg needs an SVG path", "unknown param 'shap'", "light type must be",
                 "key times must not decrease", "a camera key is an object with t", "model files must be",
                 "unknown object3d kind 'nope'", "'enter' cannot be used on a object3d",
                 "unknown property 'colour'", "'shape' cannot be animated", "'color' must be a colour",
                 "'anchor' has no effect on a 3D object"):
        assert want in text, (want, text)
    ok = scene(obj("primitive", chain=[entry("animate", {"property": "position", "value": keyframes((0, [0, 0, 0]), (1, [1, 0, 0]))}),
                                       entry("animate", {"property": "rotation_y", "value": keyframes((0, 0), (1, 90))}),
                                       entry("transform", {"x": 1, "scale": 2})]),
               cam(chain=[entry("animate", {"property": "fov", "value": keyframes((0, 30), (1, 60))})]),
               obj("lights", lights=[{"type": "spot", "intensity": keyframes((0, 0), (1, 5))}],
                   chain=[entry("animate", {"property": "params.lights.0.intensity", "value": 3})]))
    assert validate(ok).ok, validate(ok).text()


@pytest.mark.neutral
@pytest.mark.parametrize("kind", ["group", "instances"])
@pytest.mark.parametrize("prop,value,want", [
    ("params.wobble", 1, "unknown property 'params.wobble'"),
    ("rotation", keyframes((0, [0, 0, 0]), (1, [0, 90, 0])), "'rotation' must be a number"),
    ("cast_shadow", False, "'cast_shadow' cannot be animated")])
def test_wrong_animations_on_groups_and_instances_are_errors(kind, prop, value, want):
    box = [obj("primitive", shape="box")]
    held = {"objects": box} if kind == "group" else {"template": box}
    text = validate(scene(obj(kind, chain=[entry("animate", {"property": prop, "value": value})], **held))).text()
    assert want in text, text
    held = {"objects": [cam()]} if kind == "group" else {"template": [cam()]}
    text = validate(scene(obj(kind, chain=[entry("animate", {"property": prop, "value": value})], **held))).text()
    assert want in text and ("a 3D group holds" in text or "the template of instances" in text), text


@pytest.mark.parametrize("shape", ["box", "sphere", "plane", "cylinder", "cone", "torus"])
def test_primitives_draw_centred(shape):
    img = frames(scene(obj("primitive", shape=shape, color="#ff4040", material="basic"), cam()), [0])[0]
    b = bbox(near(img, (255, 64, 64)))
    assert b and abs((b[0] + b[2]) / 2 - W / 2) < 3 and abs((b[1] + b[3]) / 2 - H / 2) < 3, (shape, b)


def test_text_and_svg_extrude():
    t400, t700 = (frames(scene(obj("primitive", shape="text", text="Hob", weight=w, text_size=0.8, color="#ffffff",
                                   material="basic"), cam()), [0])[0] for w in (400, 700))
    ink = [int(lit(x, 128).sum()) for x in (t400, t700)]
    assert ink[0] > 400 and ink[1] > ink[0] * 1.15, f"Inter 700 is heavier than 400: {ink}"
    b = bbox(lit(t400, 128))
    assert abs((b[0] + b[2]) / 2 - W / 2) < 4 and abs((b[1] + b[3]) / 2 - H / 2) < 6, b
    o = t400[:, b[0]:b[0] + (b[2] - b[0]) // 3]
    hole = lit(o, 128)[(b[1] + b[3]) // 2 + 6]
    assert hole.any() and not hole.all(), "the counter of 'b' / 'o' is a hole"
    tri = frames(scene(obj("primitive", shape="svg", path="M0 0 L10 0 L5 8 Z", size=[2, 2, 1], color="#40ff40",
                           material="basic"), cam()), [0])[0]
    g = near(tri, (64, 255, 64))
    rows = g.sum(1)
    top, bottom = np.nonzero(rows)[0][[0, -1]]
    assert rows[top + 2] > rows[bottom - 2] * 3, "SVG y points down: the apex at y = 8 is at the bottom"
    zh = render_frames(scene(obj("primitive", shape="text", text="中文", font="Noto Sans SC", text_size=1,
                                 material="basic"), cam()), [0])
    assert not zh.page_errors and lit(zh.images[0], 128).sum() > 600, zh.page_errors


def test_alpha_is_premultiplied_over_dom_layers():
    below = [layer("shape", {"shape": "rect", "width": 1, "height": 1, "fill": "#0000ff"})]
    half = obj("primitive", shape="plane", size=[1.2, 1.2, 1], color="#ff0000", material="basic", opacity=0.5)
    img = frames(scene(half, cam(), bg=None, below=below), [0])[0]
    c = img[H // 2, W // 2, :3].astype(int)
    assert abs(c[0] - 128) < 6 and c[1] < 6 and abs(c[2] - 128) < 6, f"half red over blue: {c}"
    assert (img[5, 5, :3] == (0, 0, 255)).all(), "the transparent background shows the layer below unchanged"
    solid = obj("primitive", shape="sphere", size=[2, 2, 2], color="#ff0000", material="basic")
    img = frames(scene(solid, cam(), bg=None, below=below), [0])[0]
    m = near(img, (255, 0, 0), 4)
    edge = m ^ np.roll(m, 1, 1)
    ys, xs = np.nonzero(edge)
    mixed = [img[y, x - 2:x + 3, :3].astype(int) for y, x in zip(ys[::7], xs[::7])]
    mixed = [p for row in mixed for p in row if 20 < p[0] < 235]
    assert mixed and all(abs(int(p[0]) + int(p[2]) - 255) < 12 and p[1] < 6 for p in mixed), \
        "antialiased edge pixels are a mix of red and blue (no dark or bright fringe)"
    rgba = render_frames(scene(half, cam(), bg=None), [0], transparent=True).images[0]
    assert rgba.shape[-1] == 4 and abs(int(rgba[H // 2, W // 2, 3]) - 128) < 4 and rgba[5, 5, 3] == 0
    assert abs(int(rgba[H // 2, W // 2, 0]) - 255) < 4, "unpremultiplied PNG: full red at half alpha"


def test_light_position_as_a_list():
    def shot(pos):
        return frames(scene(obj("primitive", shape="sphere", size=[1.5, 1.5, 1.5], color="#ffffff"), cam(),
                            obj("lights", lights=[{"type": "directional", "intensity": 3, "position": pos}])), [0])[0]
    a, b = shot({"x": -3, "y": 2, "z": 1}), shot([-3, 2, 1])
    assert np.array_equal(a, b)
    assert a[H // 2, W // 2 - 25, 0] > 2 * a[H // 2, W // 2 + 25, 0], "lit from -x"


def test_transform_and_animate_on_objects():
    box = lambda chain: obj("primitive", size=[0.6, 0.6, 0.6], color="#ffffff", material="basic", chain=chain)  # noqa: E731
    cx = lambda img: np.nonzero(lit(img, 128))[1].mean()  # noqa: E731
    base = frames(scene(box(None), cam()), [0])[0]
    moved = frames(scene(box([entry("transform", {"x": 1.0})]), cam()), [0])[0]
    assert cx(moved) - cx(base) > 20, "transform x is scene units"
    back = frames(scene(obj("primitive", size=[0.6, 0.6, 0.6], color="#ffffff", material="basic", position=[1, 0, 0],
                            chain=[entry("transform", {"x": -1.0})]), cam()), [0])[0]
    assert np.array_equal(back, base), "transform x adds to the position"
    anim = scene(box([entry("animate", {"property": "position", "value": keyframes((0, [-1, 0, 0]), (2, [1, 0, 0]))}),
                      entry("animate", {"property": "params.color", "value": keyframes((0, "#ff0000"), (2, "#0000ff"))})]), cam())
    a, b = frames(anim, [0, 1.95])
    assert cx(a) < W / 2 - 20 and cx(b) > W / 2 + 20 and a[..., 0].max() > 200 and b[..., 2].max() > 200
    zoom = scene(box(None), cam(chain=[entry("animate", {"property": "fov", "value": keyframes((0, 60), (2, 20))})]))
    a, b = frames(zoom, [0, 1.95])
    assert lit(b, 128).sum() > 4 * lit(a, 128).sum(), "Animate fov on the camera"
    rolled = frames(scene(obj("primitive", size=[2, 0.2, 0.2], color="#ffffff", material="basic"),
                          cam(chain=[entry("transform", {"rotation": 90})])), [0])[0]
    bb = bbox(lit(rolled, 128))
    assert bb[3] - bb[1] > 3 * (bb[2] - bb[0]), "transform rotation on a camera rolls it"


def test_camera_keys_lerp_and_slerp():
    target = obj("primitive", size=[1, 1, 1], color="#ffffff", material="basic")
    push = cam(keys=[{"t": 0, "position": [0, 0, 8]}, {"t": 2, "position": [0, 0, 3], "easing": "linear"}])
    a, m, b = frames(scene(target, push), [0, 1, 1.95])
    ink = [lit(x, 128).sum() for x in (a, m, b)]
    assert ink[0] < ink[1] < ink[2], ink
    mid = frames(scene(target, cam(position=[0, 0, 5.5])), [0])[0]
    assert np.array_equal(m, mid), "linear key at the halfway time == a static camera there"
    q0, q1 = [0, 0, 0, 1], [0, math.sin(math.radians(15)), 0, math.cos(math.radians(15))]
    turn = cam(keys=[{"t": 0, "position": [0, 0, 5], "quaternion": q0}, {"t": 2, "position": [0, 0, 5], "quaternion": q1}])
    half = [0, math.sin(math.radians(7.5)), 0, math.cos(math.radians(7.5))]
    got = frames(scene(target, turn), [1])[0]
    want = frames(scene(target, cam(quaternion=half)), [0])[0]
    assert np.abs(got.astype(int) - want.astype(int)).max() <= 1, "quaternions slerp"


def test_orthographic_camera():
    near_box = obj("primitive", size=[0.5, 0.5, 0.5], position=[-1, 0, 2], color="#ff0000", material="basic")
    far_box = obj("primitive", size=[0.5, 0.5, 0.5], position=[1, 0, -4], color="#00ff00", material="basic")
    persp, ortho = (frames(scene(near_box, far_box, cam(projection=p, ortho_height=4)), [0])[0]
                    for p in ("perspective", "orthographic"))
    size = lambda img, c: (lambda b: b[2] - b[0])(bbox(near(img, c)))  # noqa: E731
    assert size(persp, (255, 0, 0)) > 2 * size(persp, (0, 255, 0))
    assert abs(size(ortho, (255, 0, 0)) - size(ortho, (0, 255, 0))) <= 1
    assert abs(size(ortho, (255, 0, 0)) - 0.5 / 4 * H) < 3, "ortho_height is the view height in scene units"


def test_labels_land_on_points_seen_through_a_fisheye():
    spots = [(0, 0), (35, 40), (50, 170), (80, 250), (95, 330)]
    side, fov = 400, 200
    objs = []
    for i, (t, p) in enumerate((math.radians(t), math.radians(p)) for t, p in spots):
        q = [3 * math.sin(t) * math.cos(p), 3 * math.sin(t) * math.sin(p), -3 * math.cos(t)]
        objs.append(obj("primitive", shape="sphere", size=[0.45] * 3, position=q, color="#ff0000", material="basic", name=f"b{i}"))
    ref = lambda i, m: {"v": 1, "kind": "ref", "params": {"layer": "s", "measure": m, "anchor": f"b{i}@0,0,0"}}  # noqa: E731
    marks = [layer("shape", {"shape": "ellipse", "width": 0.02, "height": 0.02, "fill": "#00ff00"}, chain=[
        entry("animate", {"property": k, "value": ref(i, m)}) for k, m in (("x", "centerX"), ("y", "centerY"))])
        for i in range(len(spots))]
    lens = cam(position=[0, 0, 0], target=[0, 0, -1], fov=fov, projection="fisheye")
    lay = {**layer("scene3d", {"objects": [*objs, lens], "tone_mapping": "none"}), "id": "s"}
    img = frames(composition([lay, *marks], width=side, height=side, duration=1.0), [0])[0]
    red, green = near(img, (255, 0, 0), 80), near(img, (0, 255, 0), 80)
    ys, xs = np.mgrid[:side, :side] + 0.5
    for t, p in spots:
        x, y = side / 2 + t / fov * side * math.cos(math.radians(p)), side / 2 - t / fov * side * math.sin(math.radians(p))
        here = np.hypot(xs - x, ys - y) < 24
        dot, ball = green & here, (red | green) & here
        assert dot.sum() > 20 and ball.sum() > 2 * dot.sum()
        assert (xs[dot].mean(), ys[dot].mean()) == pytest.approx((x, y), abs=0.7)
        assert (xs[ball].mean(), ys[ball].mean()) == pytest.approx((x, y), abs=1.2)
    assert img[np.hypot(xs - side / 2, ys - side / 2) > side / 2 + 1][:, :3].max() == 0, "black outside the image circle"


def test_scene_is_deterministic(resolver, tmp_path):
    F3.animated_glb(resolver.roots["input"] / "arm.glb")
    comp = scene(
        obj("model", src="input:arm.glb", animation="spin", cast_shadow=True),
        obj("primitive", shape="plane", size=[6, 6, 1], rotation=[-90, 0, 0], position=[0, -0.6, 0], color="#808080"),
        cam(keys=[{"t": 0, "position": [0, 2, 6]}, {"t": 3, "position": [3, 3, 3], "easing": "easeInOutCubic"}]),
        obj("lights", lights=[{"type": "spot", "intensity": keyframes((0, 10), (3, 80)), "position": {"x": 2, "y": 4, "z": 2},
                               "outer_cone_angle": 40}], chain=[entry("animate", {"property": "rotation_y",
                                                                                 "value": keyframes((0, 0), (3, 180))})]),
        shadows="pcf", duration=3, bg="#101820")
    rep = check_determinism(comp, resolver=resolver)
    assert rep["mismatches"] == [], rep
    r = render_video(comp, tmp_path / "s.mp4", resolver=resolver)
    assert r.frames == 90 and not r.page_errors


@pytest.mark.chrome_only
def test_contexts_are_released():
    from code2video.render import Session
    import asyncio

    async def go():
        comp = scene(obj("primitive"), cam())
        async with Session(comp) as s:
            for _ in range(20):
                await s.page.load(comp)
                await s.page.seek(0)
            return await s.page.evaluate("document.querySelectorAll('canvas').length"), s.page.errors
    n, errs = asyncio.run(go())
    assert n == 1 and not [e for e in errs if "context" in (e.get("text") or "").lower()], errs

import math

import numpy as np
import pytest

from code2video.render import render_frames
from code2video.schema.build import composition, entry, keyframes, layer
from tests import fixtures_3d as F3
from tests.scene_3d import H, W, bbox, cam, frames, lit, near, obj, scene

BOTH_BACKENDS = True


def test_model_clip_is_seek_exact(resolver):
    F3.animated_glb(resolver.roots["input"] / "arm.glb")
    def comp(**p):
        return scene(obj("model", src="input:arm.glb", **p), cam(position=[0, 3, 5]),
                     obj("lights", lights=[{"type": "directional", "intensity": 3, "position": {"x": 2, "y": 4, "z": 3}}],
                         environment={"color": "#ffffff", "ground_color": "#555555", "intensity": 1}), duration=3)
    def width(img):
        b = bbox(lit(img, 40))
        return b[2] - b[0]
    spin = frames(comp(animation="spin"), [0, 0.5, 1.0, 2.0], resolver=resolver)
    w = [width(i) for i in spin]
    assert w[0] > 2.5 * w[1] and abs(w[2] - w[0]) < 8 and np.array_equal(spin[0], spin[3]), w
    by_index = frames(comp(animation="0"), [0.5], resolver=resolver)[0]
    assert np.array_equal(by_index, spin[1]), "clip by index == clip by name"
    held = frames(comp(animation="spin", animation_time=0.5), [0, 2.5], resolver=resolver)
    assert np.array_equal(held[0], held[1]) and np.array_equal(held[0], spin[1]), "animation_time holds the clip time"
    alone = frames(comp(animation="spin"), [1.0], resolver=resolver)[0]
    assert np.array_equal(alone, spin[2]), "a frame drawn alone equals the same frame drawn after others"
    lift = frames(comp(animation="lift", animation_loop=False), [0, 2.5], resolver=resolver)
    assert bbox(lit(lift[1], 40))[1] < bbox(lit(lift[0], 40))[1] - 15, "lift holds its last pose (moved up)"
    with pytest.raises(Exception, match=r"no animation clip [\"']dance[\"']; the file has 0: spin, 1: lift"):
        render_frames(comp(animation="dance"), [0], resolver=resolver)
    fit = frames(comp(fit=1.0), [0], resolver=resolver)[0]
    assert width(fit) < width(spin[0]) * 0.75, "fit scales the 2.1-unit model to diameter 1"


def test_clip_time_zero_and_reversed(resolver):
    F3.animated_glb(resolver.roots["input"] / "arm.glb")
    def comp(**p):
        return scene(obj("model", src="input:arm.glb", animation="spin", **p), cam(position=[0, 3, 5]), duration=3)
    spin = frames(comp(), [0, 0.5], resolver=resolver)
    held = frames(comp(animation_time=0), [0.5, 2.5], resolver=resolver)
    assert np.array_equal(held[0], spin[0]) and np.array_equal(held[1], spin[0]), "animation_time 0 holds the first pose"
    back = frames(comp(animation_time=keyframes((0, 1.0), (1, 0.0), (3, 0.0))), [0.5, 1.5], resolver=resolver)
    assert np.array_equal(back[0], spin[1]) and np.array_equal(back[1], spin[0]), "reversed, then frozen at 0"


def tube(**p):
    return obj("model", src="input:tube.glb", name="tube", position=[0, -1.1, 0], **p)


def tube_scene(*models, extra=()):
    lay = [layer("background", {"fill": "#000000"}),
           layer("scene3d", {"objects": [*models, cam(), obj("lights", lights=[{"type": "ambient", "intensity": 3}])],
                             "tone_mapping": "none"}, id="s"), *extra]
    return composition(lay, width=W, height=H, duration=2)


def test_joint_parts_pose_the_skeleton(resolver):
    F3.skinned_glb(resolver.roots["input"] / "tube.glb")
    elbow = lambda deg, **kw: [{"name": "elbow", "rotation": [0, 0, deg], **kw}]  # noqa: E731
    bind, clip70 = frames(tube_scene(tube()), [0], resolver=resolver)[0], \
        frames(tube_scene(tube(animation="bend", animation_time=1.0)), [0], resolver=resolver)[0]
    assert np.abs(bind.astype(int) - clip70.astype(int)).mean() > 2
    posed = frames(tube_scene(tube(parts=elbow(70))), [0], resolver=resolver)[0]
    assert np.abs(posed.astype(int) - clip70.astype(int)).mean() < 0.5, "a joint turned by name = the clip's pose"
    undone = frames(tube_scene(tube(animation="bend", animation_time=1.0, parts=elbow(-70, pivot="origin"))), [0],
                    resolver=resolver)[0]
    assert np.abs(undone.astype(int) - bind.astype(int)).mean() < 0.5, "parts turn a joint on top of the clip"
    keyed = frames(tube_scene(tube(parts=elbow(keyframes((0, 0.0), (2, 140.0))))), [1], resolver=resolver)[0]
    assert np.abs(keyed.astype(int) - clip70.astype(int)).mean() < 0.5, "joint rotations animate"


def test_anchor_follows_a_joint_of_a_clip(resolver):
    F3.skinned_glb(resolver.roots["input"] / "tube.glb")
    ref = lambda m: {"v": 1, "kind": "ref", "params": {"layer": "s", "measure": m, "anchor": "tube/tip"}}  # noqa: E731
    dot = layer("shape", {"shape": "rect", "width": 0.02, "height": 0.04, "fill": "#00ff00"},
                chain=[entry("transform", {"x": ref("x"), "y": ref("y")})])
    px = H / (2 * 5 * math.tan(math.radians(20)))
    for p, deg in (({"animation": "bend", "animation_time": 1.0}, 70),
                   ({"animation": "bend", "animation_time": 1.0, "parts": [{"name": "elbow", "rotation": [0, 0, 20]}]}, 90),
                   ({}, 0)):
        img = frames(tube_scene(tube(**p), extra=[dot]), [0], resolver=resolver)[0]
        g = bbox(near(img, (0, 255, 0), 40))
        a = math.radians(deg)
        x, y = -math.sin(a), 1 + math.cos(a) - 1.1
        assert g and abs((g[0] + g[2]) / 2 - (W / 2 + x * px)) < 2.5 and abs((g[1] + g[3]) / 2 - (H / 2 - y * px)) < 2.5, (deg, g)


def test_anchor_on_a_scene_with_a_mirror_floor(resolver):
    F3.skinned_glb(resolver.roots["input"] / "tube.glb")
    ref = lambda m: {"v": 1, "kind": "ref", "params": {"layer": "s", "measure": m, "anchor": "tube/tip"}}  # noqa: E731
    dot = layer("shape", {"shape": "rect", "width": 0.02, "height": 0.04, "fill": "#00ff00"},
                chain=[entry("transform", {"x": ref("x"), "y": ref("y")})])
    plain = tube_scene(tube(), extra=[dot])
    s = {k: v for k, v in plain["layers"][1].items() if k != "id"}
    other = {**s, "name": "reflection", "params": {**s["params"], "objects": [tube(rotation=[0, 0, 60]), *s["params"]["objects"][1:]]}}
    mirrored = {**plain, "layers": [plain["layers"][0], layer("group", {}, id="s", children=[other, s]), dot]}
    at = [bbox(near(frames(c, [0], resolver=resolver)[0], (0, 255, 0), 40)) for c in (plain, mirrored)]
    assert at[0] and at[0] == at[1]


def test_clip_crossfade(resolver):
    F3.skinned_glb(resolver.roots["input"] / "tube.glb")
    def shot(t=1.0, **p):
        return frames(tube_scene(tube(animation="bend", **p)), [t], resolver=resolver)[0]
    bind = frames(tube_scene(tube()), [0], resolver=resolver)[0]
    bend, lean = shot(), frames(tube_scene(tube(animation="lean")), [1.0], resolver=resolver)[0]
    d = lambda a, b: np.abs(a.astype(int) - b.astype(int)).mean()  # noqa: E731
    assert d(shot(animation2="lean", animation_mix=0.0), bend) < 0.5
    assert d(shot(animation2="lean", animation_mix=1.0), lean) < 0.5
    assert d(shot(animation2="lean", animation_mix=0.5), bind) < 0.5, "halfway between +70 and -70 is straight"
    assert d(shot(animation2="lean", animation_mix=keyframes((0, 0.0), (2, 1.0)), t=1.5), bend) > 2
    off = shot(t=0.5, animation2="lean", animation2_offset=0.5, animation_mix=1.0)
    assert d(off, lean) < 0.5, "the second clip's time is animation2_offset + layer time x speed"


def test_model_formats(resolver):
    inp = resolver.roots["input"]
    (inp / "sub").mkdir()
    F3.write_gltf(inp / "sub" / "bar.gltf", [F3.pointer()])
    F3.write_obj(inp / "box.obj")
    F3.write_stl(inp / "box.stl")
    F3.write_ply(inp / "box.ply")
    F3.write_fbx(inp / "box.fbx")
    for src in ("input:sub/bar.gltf", "input:box.obj", "input:box.stl", "input:box.ply", "input:box.fbx"):
        img = frames(scene(obj("model", src=src, rotation=[20, 30, 0]), cam()), [0], resolver=resolver)[0]
        assert lit(img, 40).sum() > 1500, src
    ply = frames(scene(obj("model", src="input:box.ply"), cam(), tone_mapping="none"), [0], resolver=resolver)[0]
    c = ply[H // 2, W // 2, :3].astype(int)
    assert c[1] > c[0] + 40 and c[1] > c[2] + 40, f"PLY vertex colours are used: {c}"

import av
import numpy as np
import pytest
from PIL import Image

from code2video.render import check_determinism, prepare, render_frames
from code2video.render.native.three_d import environment, radiance
from code2video.render.native.three_d.scene import linear
from code2video.schema.build import entry, keyframes
from code2video.schema.validate import validate
from tests import fixtures_3d as F3
from tests.media_fixtures import make_video, read_code
from tests.scene_3d import H, W, cam, frames, near, obj, scene

BOTH_BACKENDS = True


def test_lights_shadows_and_environment(resolver):
    ball = obj("primitive", shape="sphere", size=[2, 2, 2], color="#ffffff", roughness=0.8)
    key = lambda i: obj("lights", lights=[{"type": "directional", "intensity": i, "position": {"x": -5, "y": 0, "z": 1}}])  # noqa: E731
    img = frames(scene(ball, key(3), cam()), [0])[0]
    left, right = img[H // 2, W // 2 - 30, 0], img[H // 2, W // 2 + 30, 0]
    assert left > right + 60, (left, right)
    ramp = scene(ball, cam(), obj("lights", lights=[{"type": "point", "intensity": keyframes((0, 0), (2, 40)),
                                                    "position": {"x": 0, "y": 0, "z": 3}}]))
    a, b = frames(ramp, [0, 1.95])
    assert a[..., :3].max() < 10 and b[H // 2, W // 2, 0] > 120, "animated point light intensity"
    spot = frames(scene(obj("primitive", shape="plane", size=[8, 8, 1], color="#ffffff", roughness=1),
                        obj("lights", lights=[{"type": "spot", "intensity": 60, "position": {"x": 0, "y": 0, "z": 3},
                                               "target": {"x": 0, "y": 0, "z": 0}, "outer_cone_angle": 15,
                                               "inner_cone_angle": 10}]), cam()), [0])[0]
    assert spot[H // 2, W // 2, 0] > 150 and spot[H // 2, 10, 0] < 20, "spot cone"
    ground = obj("primitive", shape="plane", size=[8, 8, 1], rotation=[-90, 0, 0], position=[0, -0.5, 0], color="#ffffff")
    cube = obj("primitive", size=[1, 1, 1], position=[0, 0.5, 0], color="#ffffff")
    sun = obj("lights", lights=[{"type": "directional", "intensity": 2, "position": {"x": -3, "y": 6, "z": 1}}])
    view = cam(position=[0, 4, 5])
    dark = {s: int((frames(scene(ground, cube, sun, view, shadows=s), [0])[0][..., 0] < 40).sum())
            for s in ("off", "basic", "pcf", "vsm")}
    assert all(dark[s] > dark["off"] + 300 for s in ("basic", "pcf", "vsm")), f"the cube casts a shadow: {dark}"
    F3.equirect(resolver.roots["input"] / "sky.png")
    env = scene(obj("primitive", shape="sphere", size=[2, 2, 2], metalness=1, roughness=0.05),
                obj("lights", env_map="input:sky.png", env_background=True), cam(), bg=None)
    img = frames(env, [0], resolver=resolver)[0]
    assert img[5, W // 2, 0] > img[5, W // 2, 2] and img[H - 5, W // 2, 2] > img[H - 5, W // 2, 0], "sky above, floor below"
    assert img[H // 2 - 20, W // 2, :3].mean() > 60, "the mirror ball reflects the environment"


@pytest.mark.parametrize("engine", ["pygfx", "raycast"])
def test_the_surroundings_go_over_from_one_map_to_the_next_as_light(resolver, engine):
    folder, light = resolver.roots["input"], lambda img: linear(img[..., :3] / 255)
    y = np.linspace(1, 0, 64)[:, None, None]
    Image.fromarray(np.broadcast_to((y * [200, 80, 20]).astype(np.uint8), (64, 128, 3))).save(folder / "warm.png")
    (folder / "cool.hdr").write_bytes(radiance.encoded(np.broadcast_to(y * [0.05, 0.2, 0.7], (64, 128, 3))))
    balls = [obj("primitive", shape="sphere", size=[1.6] * 3, position=[x, 0, 0], metalness=m, roughness=r) for x, m, r in ((-1, 0, 1), (1, 1, 0.1))]
    drawn = lambda t, **kw: light(frames(scene(*balls, obj("lights", env_background=True, **kw), cam(), bg=None, engine=engine, tone_mapping="none"),  # noqa: E731
                                         [t], resolver=resolver)[0])
    keys = [{"t": 0.5, "src": "input:warm.png"}, {"t": 1.5, "src": "input:cool.hdr"}]
    a, b = (drawn(0, env_map=k["src"]) for k in keys)
    for t, share in ((0, 0), (0.75, 0.25), (1.25, 0.75), (1.75, 1)):
        assert np.abs(drawn(t, env_maps=keys) - (a * (1 - share) + b * share)).max() < 0.02, t


@pytest.mark.parametrize("engine", ["pygfx", "raycast"])
def test_metal_reflects_the_built_in_studio(engine):
    ball = obj("primitive", shape="sphere", size=[3, 3, 3], metalness=1, roughness=0.05, color="#ffffff")
    plain, studio, turned, room = (frames(scene(ball, obj("lights", **p), cam(), bg=None, engine=engine), [0])[0] for p in (
        {}, {"env_preset": "studio"}, {"env_preset": "studio", "env_rotation": 90}, {"env_preset": "studio", "env_background": True}))
    face = (slice(H // 2 - 40, H // 2 + 40), slice(W // 2 - 40, W // 2 + 40), 0)
    assert plain[face].mean() < 20 and studio[face].mean() > 90 and studio[face].std() > 30
    assert (studio[face] >= 250).mean() > 0.03, "the soft boxes are brighter than white"
    assert np.abs(studio[face].astype(int) - turned[face]).mean() > 10
    assert room[5, 5, :3].min() > 60 and studio[5, 5, :3].max() < 10


@pytest.mark.neutral
def test_the_studio_is_chosen_on_the_lights_node_and_a_picture_wins():
    import torch

    from code2video.catalogue import _comfy_on_path
    _comfy_on_path()
    from code2video.nodes.three_d import Lights3D
    assert Lights3D.execute("none", env_preset="studio", env_intensity=0.5).result[0]["params"] == {
        "lights": [], "environment": {"color": "#ffffff", "ground_color": "#606060", "intensity": 0.6}, "env_preset": "studio", "env_intensity": 0.5}
    both = Lights3D.execute("none", env_preset="studio", environment=torch.zeros(1, 8, 16, 3)).result[0]["params"]
    assert "env_map" in both and "env_preset" not in both


@pytest.mark.neutral
def test_every_input_of_the_surroundings_keeps_the_light_above_white(monkeypatch, resolver):
    import torch

    from code2video.catalogue import _comfy_on_path
    _comfy_on_path()
    from code2video.nodes import common, three_d
    for m in (common, three_d):
        monkeypatch.setattr(m, "resolver", lambda: resolver)
    light = np.random.default_rng(1).random((8, 16, 3)).astype(np.float32)
    light[2, 3] = [60000, 900, 3]
    (resolver.roots["input"] / "sun.hdr").write_bytes(radiance.encoded(light))
    with av.open(str(resolver.roots["input"] / "sun.exr"), "w", format="image2", options={"update": "1"}) as f:
        s = f.add_stream("exr", rate=1)
        s.width, s.height, s.pix_fmt = 16, 8, "gbrpf32le"
        f.mux([*s.encode(av.VideoFrame.from_ndarray(light, format="gbrpf32le")), *s.encode(None)])
    two, dull = torch.from_numpy(np.stack([light, light / 1e5])), torch.rand(1, 8, 16, 3)
    given = lambda **kw: three_d.Lights3D.execute("none", **kw).result[0]  # noqa: E731
    light_itself = {"environment_color_space": "linear"}
    keys = '[{"t": 2, "src": "sun.exr"}, {"t": 0, "src": "sun.hdr", "easing": "hold"}]'
    lamps = {k: given(**kw) for k, kw in {"picture": {"environment": two, **light_itself}, "file": {"environment_src": "sun.hdr"}, "exr": {"environment_src": "sun.exr"},
                                          "times": {"environment": two, "env_times": "0, 5", **light_itself}, "keys": {"env_maps_json": keys}}.items()}
    assert [k["t"] for k in lamps["times"]["params"]["env_maps"]] == [0, 5] and [k["t"] for k in lamps["keys"]["params"]["env_maps"]] == [0, 2]
    for name, lamp in lamps.items():
        p = prepare(scene(lamp, cam()), resolver=resolver).composition["layers"][-1]["params"]["objects"][0]["params"]
        maps = [k["src"] for k in p.get("env_maps") or [{"src": p["env_map"]}]]
        got = [radiance.load(str(resolver.resolve(m))) for m in maps]
        assert np.allclose(got[0], light, rtol=0.004, atol=light.max(-1, keepdims=True) / 200), name
        assert name != "times" or got[1].max() < 0.61
    assert given(environment=dull)["params"]["env_map"] == resolver.store_image(dull[0].numpy())
    with pytest.raises(ValueError, match="env_times has 3 entries and environment 2"):
        given(environment=two, env_times="0, 1, 2")


@pytest.mark.neutral
def test_a_picture_of_the_surroundings_is_what_its_color_space_says_at_any_brightness(monkeypatch, resolver):
    import torch

    from code2video.catalogue import _comfy_on_path
    _comfy_on_path()
    from code2video.nodes import common, three_d
    for m in (common, three_d):
        monkeypatch.setattr(m, "resolver", lambda: resolver)
    shade = np.random.default_rng(2).random((8, 16, 3)).astype(np.float32)

    def lit(peak, space):
        ref = three_d.Lights3D.execute("none", environment=torch.from_numpy(shade * peak)[None], environment_color_space=space).result[0]["params"]["env_map"]
        return linear(environment.load_env(str(resolver.resolve(ref)))[..., :3] / 255)
    for peak in (0.3, 0.999, 1.02, 4.0):
        for space, want in {"linear": shade * peak, "sRGB": linear(shade * peak)}.items():
            assert np.allclose(lit(peak, space), want, atol=0.006 * max(1, want.max())), (peak, space)


@pytest.mark.neutral
@pytest.mark.parametrize("peak, space, times, warned", [(4.0, "sRGB", "", True), (4.0, "sRGB", "0, 1", True), (4.0, "linear", "", False), (0.9, "sRGB", "", False)])
def test_the_check_tells_of_an_srgb_picture_with_values_above_white(monkeypatch, resolver, peak, space, times, warned):
    import torch

    from code2video.catalogue import _comfy_on_path
    _comfy_on_path()
    from code2video.nodes import common, render, three_d
    for m in (common, render, three_d):
        monkeypatch.setattr(m, "resolver", lambda: resolver)
    light = torch.full((2, 8, 16, 3), 0.4)
    light[1, 2, 3] = peak
    lamp = three_d.Lights3D.execute("none", environment=light if times else light[1:], environment_color_space=space, env_times=times).result[0]
    text, ok = render.CheckComposition.execute(scene(lamp, obj("primitive"), cam())).result
    assert ok and ("Set environment_color_space to linear for an .hdr or .exr file." in text) == warned, text


@pytest.mark.neutral
@pytest.mark.parametrize("keys, said", [([{"t": 1, "src": "input:sky.png"}, {"t": 0, "src": "input:sky.png"}], "must not decrease"), ([{"src": "input:sky.png"}], "t (seconds)"),
                                        ([{"t": 0, "src": "input:gone.hdr"}], "not found"), ([{"t": 0}], "must be a media reference"),
                                        ([{"t": 0, "src": "input:sky.png", "easing": "wobble"}], "easing")])
def test_a_list_of_surroundings_is_checked(resolver, keys, said):
    F3.equirect(resolver.roots["input"] / "sky.png")
    issues = validate(scene(obj("lights", env_maps=keys), cam()), media_exists=resolver.exists).issues
    assert len(issues) == 1 and said in issues[0].message, issues


def test_ambient_occlusion_darkens_contacts_of_still_and_moving_objects():
    ground = obj("primitive", shape="plane", size=[8, 8, 1], rotation=[-90, 0, 0], color="#ffffff", roughness=1)
    still = obj("primitive", size=[0.8, 0.8, 0.8], position=[-1, 0.4, 0], color="#ffffff", roughness=1)
    mover = obj("primitive", size=[0.8, 0.8, 0.8], position=[1, 0.4, 0], color="#ffffff", roughness=1,
                chain=[entry("animate", {"property": "z", "value": keyframes((0, 0), (2, -1.5))})])
    light = obj("lights", lights=[{"type": "ambient", "intensity": 1.5}])
    view = cam(position=[0, 3, 4], target=[0, 0.3, 0])
    off, on = (frames(scene(ground, still, mover, light, view, bg="#000000", ambient_occlusion=a, ao_radius=0.5),
                      [0, 1.9]) for a in (0.0, 1.0))
    for t, a, b in zip((0, 1.9), off, on):
        d = a[..., :3].astype(int) - b[..., :3]
        assert d.min() >= -3, t
        assert (d.max(-1) > 20).sum() > 300, f"contacts darken at t={t}"
        assert np.abs(d[:25]).max() <= 3, f"open floor and sky stay at t={t}"
    moved = [np.nonzero((a[..., 0].astype(int) - b[..., 0] > 20)[:, W // 2:].any(0))[0].size for a, b in zip(off, on)]
    assert all(m > 10 for m in moved)


def test_glass_thickness_refracts_what_is_behind():
    bars = [obj("primitive", size=[0.12, 3, 0.1], position=[-1.6 + i * 0.4, 0, -1.5], color="#ff4040", material="basic")
            for i in range(9)]
    glass = lambda **kw: obj("primitive", shape="cylinder", size=[1.8, 0.4, 1.8], color="#ffffff", roughness=0.05,  # noqa: E731
                             transmission=1.0, rotation=[90, 35, 0], segments=96, **kw)
    plain, thin, thick = (frames(scene(*bars, g, cam()), [0])[0] for g in (glass(), glass(thickness=0.0),
                                                                            glass(thickness=0.4, ior=1.5)))
    assert np.array_equal(plain, thin)
    d = np.abs(plain[..., :3].astype(int) - thick[..., :3]).max(-1) > 60
    assert d[:, W // 2 - 30:W // 2 + 30].sum() > 300, "the bars move inside the glass"
    assert d[:, :W // 2 - 70].sum() == 0 and d[:, W // 2 + 70:].sum() == 0, "outside the glass nothing changes"


def test_depth_of_field_blurs_out_of_focus():
    stripes = [obj("primitive", size=[0.08, 3, 0.1], position=[-2 + i * 0.2, 0, -6], color="#ffffff", material="basic")
               for i in range(20)]
    sharp, soft = (frames(scene(*stripes, cam(dof=d, focus=5, aperture=0.01, max_blur=0.02)), [0])[0] for d in (False, True))
    row = lambda img: img[H // 2, :, 0].astype(int)  # noqa: E731
    assert np.abs(np.diff(row(soft))).sum() < 0.5 * np.abs(np.diff(row(sharp))).sum()
    ball = obj("primitive", shape="sphere", color="#ff8040", material="basic")
    rgba = render_frames(scene(stripes[0], ball, cam(dof=True, focus=5), bg=None), [0], transparent=True).images[0]
    assert rgba[5, 5, 3] == 0 and rgba[H // 2, W // 2, 3] == 255, "depth of field keeps the transparent background"
    edge = (rgba[..., 3] > 10) & (rgba[..., 3] < 200) & (np.abs(np.arange(W) - W // 2) < 40)[None, :]
    inside = rgba[H // 2, W // 2, :3].astype(int)
    assert edge.sum() > 20 and (np.abs(rgba[edge][:, :3].astype(int) - inside).max(-1) < 40).mean() > 0.9, \
        "edge pixels keep the ball's colour (no bright fringe from the sRGB curve on premultiplied colour)"


def test_depth_of_field_blurs_an_edge_by_its_own_depth():
    box = obj("primitive", shape="box", color="#ffffff", material="basic")
    img = frames(scene(box, cam(position=[0, 0, 9], fov=20, dof=True, focus=9.5, aperture=0.01, max_blur=0.02)), [0])[0]
    step = np.abs(np.diff(img[H // 2, :, 0].astype(int)))
    assert step.max() == pytest.approx(111, abs=6), "both backends blur the box by its exact distance from the focus"


def test_textures_and_video_frames(resolver):
    im = np.zeros((64, 128, 3), np.uint8)
    im[:, :64] = (255, 0, 0)
    im[:, 64:] = (0, 0, 255)
    Image.fromarray(im).save(resolver.roots["input"] / "card.png")
    card = frames(scene(obj("primitive", shape="plane", size=[2, 1, 1], texture="input:card.png", material="basic"),
                        cam()), [0], resolver=resolver)[0]
    assert near(card[H // 2, W // 2 - 20], (255, 0, 0)).all() and near(card[H // 2, W // 2 + 20], (0, 0, 255)).all()
    make_video(resolver.roots["input"] / "clip.mp4", fps=30, seconds=2.0)
    aspect = 640 / 360
    screen = obj("primitive", shape="plane", size=[2 * aspect, 2, 1], video="input:clip.mp4", material="basic")
    comp = scene(screen, cam(projection="orthographic", ortho_height=2), w=640, h=360, antialias=False, duration=2)
    ts = [0, 0.5, 1.0, 1.5, 1.9]
    imgs = frames(comp, ts, resolver=resolver)
    assert [read_code(i) for i in imgs] == [round(t * 30) for t in ts]
    rep = check_determinism(comp, resolver=resolver)
    assert rep["mismatches"] == [], rep


@pytest.mark.parametrize("engine", ["pygfx", "raycast"])
def test_alpha_plate_on_a_plane_sorts_by_depth_unlit_and_frame_exact(resolver, engine):
    import av
    from fractions import Fraction
    yy, xx = np.mgrid[0:128, 0:128] + 0.5
    with av.open(str(resolver.roots["input"] / "plate.mov"), "w") as c:
        s = c.add_stream("png", rate=Fraction(12))
        s.width, s.height, s.pix_fmt = 128, 128, "rgba"
        for i in range(12):
            img = np.zeros((128, 128, 4), np.uint8)
            a = np.clip((40 - np.hypot(xx - 34 - 5 * i, yy - 64)) / 12, 0, 1)
            img[..., 0], img[..., 1], img[..., 3] = 255 * (a > 0), 20 * i * (a > 0), np.rint(a * 255)
            f = av.VideoFrame.from_ndarray(img, format="rgba")
            f.pts = i
            for p in s.encode(f):
                c.mux(p)
        for p in s.encode():
            c.mux(p)
    comp = scene(obj("primitive", shape="plane", size=[2, 2, 1], material="basic", video="input:plate.mov"),
                 obj("primitive", shape="box", size=[1.2, 2.4, 0.2], color="#20c040", position=[0.7, 0, -1]),
                 obj("primitive", shape="box", size=[0.5, 0.5, 0.2], color="#2040ff", position=[-0.5, -0.55, 1]),
                 obj("lights", lights=[{"type": "directional", "intensity": 3, "position": {"x": 2, "y": 3, "z": 4}}]),
                 cam(position=[0, 0, 6], fov=30), bg="#808080", w=240, h=240, engine=engine)
    comp["layers"][1]["start"] = 0.5
    img = frames(comp, [1.0], resolver=resolver)[0].astype(int)
    assert near(img[120, 120], (255, 120, 0), 4).all(), img[120, 120]
    assert near(img[120, 140], (255, 120, 0), 4).all() and near(img[120, 190], (30, 190, 60), 70).all()
    assert img[120, 190, 1] > 120 and img[120, 190, 0] < 90, img[120, 190]
    assert near(img[169, 75], (40, 60, 255), 70).all() and img[169, 75, 2] > 180, img[169, 75]
    assert near(img[30, 120], (128, 128, 128), 3).all(), img[30, 120]
    edge = img[120, 60:95]
    assert (edge.sum(-1) >= 249).all() and (edge[:, 0] >= 125).all(), edge


def test_see_through_instances_show_what_is_inside_them_and_blend_far_to_near(resolver):
    Image.new("RGB", (8, 8), (255, 0, 0)).save(resolver.roots["input"] / "red.png")
    box = [obj("primitive", size=[1, 1, 1], color="#ffffff", material="basic")]
    glass = obj("instances", template=box, layout="list", opacity=0.2,
                list=[{"position": [x, 0, 0]} for x in (-0.8, 0.8)])
    card = obj("primitive", shape="plane", size=[0.5, 0.5, 1], position=[0.8, 0, 0], texture="input:red.png",
               material="basic")
    img = frames(scene(glass, card, cam()), [0], resolver=resolver)[0]
    assert near(img, (255, 51, 51), 4)[H // 2, W // 2 + 40] and near(img, (51, 51, 51), 4)[H // 2, W // 2 - 40]
    rows = [{"position": [0, 0, 0.6], "color": "#00ff00"}, {"position": [0, 0, -0.6], "color": "#ff0000"}]
    for items in (rows, rows[::-1]):
        pair = obj("instances", template=box, layout="list", opacity=0.5, list=items)
        assert near(frames(scene(pair, cam()), [0])[0], (64, 128, 0), 4)[H // 2, W // 2]
    ring = [obj("primitive", shape="torus", size=[2, 2, 2], rotation=[70, 0, 0], color="#ffffff")]
    solid, faded = (frames(scene(obj("instances", template=ring, layout="list", opacity=op, list=[{}]), cam()), [0])[0]
                    .astype(int) for op in (1, 0.99))
    assert np.abs(solid - faded).max() <= 8


@pytest.mark.parametrize("engine", ["pygfx", "raycast"])
def test_instances_multiply_the_opacity_of_their_template(engine):
    box = obj("primitive", size=[1, 1, 1], color="#ffffff", material="basic", opacity=0.5)
    for own, want in ((1, 128), (0.5, 64)):
        inst = obj("instances", template=[box], layout="list", list=[{}], opacity=own)
        assert near(frames(scene(inst, cam(), engine=engine), [0])[0], (want,) * 3, 4)[H // 2, W // 2]


@pytest.mark.parametrize("engine", ["pygfx", "raycast"])
@pytest.mark.parametrize("flag", ["cast_shadow", "receive_shadow"])
def test_group_shadow_switches_reach_its_children(engine, flag):
    ground = lambda **k: obj("primitive", shape="plane", size=[6, 6, 1], rotation=[-90, 0, 0], position=[0, -0.5, 0], **k)  # noqa: E731
    cube = lambda **k: obj("primitive", size=[0.8, 0.8, 0.8], **k)  # noqa: E731
    sun = obj("lights", lights=[{"type": "directional", "intensity": 3, "position": [3, 4, 2]}])
    view = cam(position=[0, 3, 4])

    def draw(on_group, on_child):
        one, rest = (cube, ground) if flag == "cast_shadow" else (ground, cube)
        held = obj("group", objects=[obj("group", objects=[one(**on_child)])], **on_group)
        return frames(scene(held, rest(), sun, view, shadows="pcf", engine=engine), [0])[0]
    on, off, child = draw({}, {}), draw({flag: False}, {}), draw({}, {flag: False})
    assert np.array_equal(off, child)
    assert (off.astype(int) - on)[..., 0].max() > 60, "without the switch the cube shadows the ground"


@pytest.mark.parametrize("engine", ["pygfx", "raycast"])
def test_hemisphere_light_shines_from_above(engine):
    ball = obj("primitive", shape="sphere", size=[2, 2, 2], roughness=1)
    sky = {"color": "#40a0ff", "ground_color": "#ff4000", "intensity": 2}
    view = cam(position=[5, 0, 0])
    light, env = (frames(scene(ball, view, obj("lights", **p), engine=engine), [0])[0].astype(int) for p in
                  ({"lights": [{"type": "hemisphere", **sky}]}, {"lights": [], "environment": sky}))
    assert np.abs(light - env).max() <= 1
    top, bottom = light[H // 2 - 40, W // 2], light[H // 2 + 40, W // 2]
    assert top[2] > top[0] + 40 and bottom[0] > bottom[2] + 40
    assert np.abs(light[H // 2, W // 2 - 40] - light[H // 2, W // 2 + 40]).max() <= 2, "the same towards +z and -z"


@pytest.mark.parametrize("tone", ["none", "neutral"])
@pytest.mark.parametrize("bloom", [0.0, 0.001])
def test_premultiplied_equals_straight_without_a_texture(resolver, tone, bloom):
    F3.write_glb(resolver.roots["input"] / "glass.glb", [
        dict(zip(("pos", "nrm", "idx"), F3.box(s, s, s)), color=c, alphaMode="BLEND")
        for s, c in ((0.7, (0.9, 0.5, 0.2, 0.6)), (1.6, (0.3, 0.6, 0.9, 0.4)))])
    sun = obj("lights", lights=[{"type": "directional", "intensity": 3, "position": [2, 3, 5]}])
    for kind in (dict(kind="model", src="input:glass.glb", rotation=[20, 30, 0], opacity=0.8),
                 dict(kind="primitive", color="#4d99e6", opacity=0.4), dict(kind="primitive", color="#4d99e6", opacity=0.4, material="basic")):
        one, two = (frames(scene(obj(**kind, blend=b), cam(), sun, bg="#30343c", tone_mapping=tone, bloom=bloom,
                                 bloom_threshold=100), [0], resolver=resolver)[0].astype(int) for b in ("straight", "premultiplied"))
        assert np.abs(one - two).max() <= 2, kind


@pytest.mark.parametrize("shape", ["box", "panels", "instances", "cylinder", "text"])
def test_outline_closes_around_hard_edges(resolver, shape):
    from scipy import ndimage
    pos, nrm, idx = F3.box(1.4, 1.4, 1.4)
    F3.write_glb(resolver.roots["input"] / "panels.glb", [
        {"pos": pos[k:k + 4], "nrm": nrm[k:k + 4], "idx": idx[:6]} for k in range(0, 24, 4)])
    width = 0.03

    def draw(w):
        look = dict(outline_width=w, outline_color="#ff0000")
        flat = dict(color="#00ff00", material="basic", **look)
        turn = dict(rotation=[25, 35, 0])
        solid = {"box": lambda: obj("primitive", size=[1.4, 1.4, 1.4], **flat, **turn),
                 "panels": lambda: obj("model", src="input:panels.glb", shading="unlit", tint="#00ff00", **look, **turn),
                 "instances": lambda: obj("instances", template=[obj("primitive", size=[0.7, 0.7, 0.7], **flat)],
                                          layout="list", list=[{"position": [x, 0, 0]} for x in (-0.8, 0.8)], **turn),
                 "cylinder": lambda: obj("primitive", shape="cylinder", size=[1.4, 1.4, 1.4], **flat, **turn),
                 "text": lambda: obj("primitive", shape="text", text="L", weight=700, text_size=2, depth=0.3, **flat,
                                     rotation=[0, -25, 0])}[shape]()
        return frames(scene(solid, cam(), w=640, h=360), [0], resolver=resolver)[0][..., :3].astype(int)
    body = draw(0.0)[..., 1] > 40
    img = draw(width)
    line = (img[..., 0] > 128) & (img[..., 1] < 100)
    away, px = ndimage.distance_transform_edt(~body), width * 360
    near_body = (away >= 1.5) & (away <= 0.5 * px)
    assert near_body.sum() > 1500 and line[near_body].mean() > 0.995, "no gap between the line and the shape"
    assert not line[away > 2.5 * px].any()
    if shape != "text":
        assert not line[ndimage.binary_erosion(body, iterations=2)].any()


@pytest.mark.parametrize("engine", ["pygfx", "raycast"])
@pytest.mark.parametrize("surface", ["marble", "stone"])
def test_stone_surface_has_veins_on_flat_faces(resolver, surface, engine):
    from scipy import ndimage
    F3.write_glb(resolver.roots["input"] / "slab.glb", [dict(zip(("pos", "nrm", "idx"), F3.box(3, 3, 0.4)), color=(1, 1, 1, 1))])
    sky = obj("lights", lights=[], environment={"color": "#ffffff", "intensity": 2.5})
    slab = obj("model", src="input:slab.glb", surface=surface, surface_strength=2.0)
    img = frames(scene(slab, cam(), sky, bg="#ff0000", engine=engine), [0], resolver=resolver)[0].astype(float)
    face = img[H // 2 - 50:H // 2 + 50, W // 2 - 50:W // 2 + 50]
    grey = face[..., 1]
    assert (grey - ndimage.uniform_filter(grey, 15))[8:-8, 8:-8].std() > 6, "veins, not a gradient between the corners"
    assert (face[..., 0] - face[..., 1]).max() < 20, "no cracks between the pieces"


def test_coats_and_presets_light_a_ball(resolver, tmp_path):
    F3.product_glb(tmp_path / "input" / "p.glb")
    ball = lambda **kw: obj("primitive", shape="sphere", size=[2.6, 2.6, 2.6], color="#3a2018", roughness=0.7, **kw)  # noqa: E731
    model = lambda **kw: obj("model", src="input:p.glb", fit=3.0, parts=[{"name": "*", "roughness": 0.7, **kw}])  # noqa: E731
    room = obj("lights", lights=[{"type": "directional", "intensity": 2.5, "position": {"x": 1, "y": 5, "z": 4}}], env_preset="window")
    draw = lambda thing: frames(scene(thing, room, cam()), [0], resolver=resolver)[0].astype(int)[..., :3]  # noqa: E731
    for make in (ball, model):
        plain = draw(make())
        assert plain[H // 2, W // 2].max() > 20
        for kw in ({"clearcoat": 1.0}, {"sheen": 1.0, "sheen_color": "#80a0ff"}, {"anisotropy": 1.0, "metalness": 1.0}):
            assert np.abs(draw(make(**kw)) - plain).mean() > 0.4, kw

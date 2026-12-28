import copy

import numpy as np
import pytest

from code2video.schema.build import entry, keyframes, layer  # noqa: E402
from tests.native import harness as Hn  # noqa: E402
from tests.native.fixtures_3d_gaps import H, W, bbox, box, cam, close_worker, mask, media, obj, scene, shots  # noqa: E402, F401
from tests.native.scenes import resolver_for  # noqa: E402
from tests.native.scenes_3d_gaps import SCENES  # noqa: E402

pytestmark = pytest.mark.native_only


def session(c, media):
    from code2video.render import prepare
    from code2video.render.native import NativeSession
    from code2video.render.native.thread import call
    return call(NativeSession, prepare(c, resolver=resolver_for(media)), False, "auto")


@pytest.mark.parametrize("name", list(SCENES))
def test_matches_chrome(name, media):
    sc = SCENES[name]
    refs = Hn.ref_frames(name)
    assert refs is not None, f"no Chrome references for {name} in tests/refs/chrome"
    times, ref = refs
    assert times == sc.times, "scene times changed: regenerate its references"
    for t, img, r in zip(times, shots(sc.build(media), times, media), ref):
        Hn.assert_close(img, r, sc.cls, where=f"{name} t{t}")


@pytest.mark.parametrize("name", list(SCENES))
def test_golden(name, media):
    from code2video.render.native.thread import call
    sc = SCENES[name]
    s = session(sc.build(media), media)
    bad = []
    for t in sc.times:
        n = min(round(t * s.fps), s.frames - 1)
        r = Hn.golden(name, n, call(s.frame, n))
        if not r.ok:
            bad.append(f"f{n}: {r}")
    assert not bad, bad


def test_model_surface_adds_veins_without_uvs(media, tmp_path):
    from code2video import surface3d
    from code2video.render.native.raycast import api
    A = api()
    SCENES["i3_stone"].build(media)
    src = media / "input" / "c2v_stone.glb"
    out = surface3d.model(src, "marble", 1.0, tmp_path)
    assert surface3d.model(src, "marble", 1.0, tmp_path) == out
    gltf, chunk = A.parse_container(out.read_bytes())
    bufs = A.load_buffers(gltf, chunk, str(out.parent))
    for m in gltf["meshes"]:
        for pr in m["primitives"]:
            c = A.to_float(*A.read_accessor(gltf, bufs, pr["attributes"]["COLOR_0"]))
            assert c.min() < 0.8 and c.max() > 0.95
            assert len(A.to_float(*A.read_accessor(gltf, bufs, pr["attributes"]["TEXCOORD_0"]))) == len(c)
            assert "metallicRoughnessTexture" in gltf["materials"][pr["material"]]["pbrMetallicRoughness"]
    with pytest.raises(ValueError, match="needs a GLB"):
        surface3d.model(media / "input" / "c2v_card.png", "stone", 1.0, tmp_path)


def test_model_surface_draws_in_both_engines(media):
    sc = SCENES["i3_stone"]
    py = shots(sc.build(media), [0.0], media)[0]
    rc = shots(sc.build(media), [0.0], media, engine="raycast")[0]
    g = py[:, : py.shape[1] // 2, :3].astype(float).mean(-1)
    ball = g[g > 60]
    assert len(ball) > 2000 and ball.std() > 6
    assert Hn.ssim(py, rc) > 0.85


@pytest.mark.parametrize("name", ["i3_structure", "i3_materials"])
def test_raycast_engine_draws_the_scenes(name, media):
    sc = SCENES[name]
    py = shots(sc.build(media), sc.times[:1], media)[0]
    rc = shots(sc.build(media), sc.times[:1], media, engine="raycast")[0]
    assert Hn.ssim(py, rc) > 0.85


@pytest.mark.parametrize("engine", ["pygfx", "raycast"])
def test_half_transparent_edge_over_3d_mixes_as_chrome(media, engine):
    plate = obj("primitive", shape="plane", size=[1.2, 1.2, 1], color="#ff0000", material="basic", opacity=0.5)
    back = obj("primitive", shape="box", size=[1.2, 2.4, 0.2], color="#20c040", material="basic", position=[0.6, 0, -1])
    for c, want in ((cam(), (143, 96, 32)), (cam(dof=True, aperture=0.0001), (189, 140, 44))):
        img = shots(scene(back, plate, c, bg="#808080"), [0], media, engine)[0][..., :3].astype(int)
        assert np.abs(img[H // 2, W // 2 + 10] - want).max() <= 3, (engine, img[H // 2, W // 2 + 10])
        assert np.abs(img[H // 2, W // 2 - 20] - (191, 64, 64)).max() <= 3, (engine, img[H // 2, W // 2 - 20])


@pytest.mark.parametrize("inside_first", [True, False])
def test_opaque_object_inside_a_see_through_one_shows_in_either_order(media, inside_first):
    ball = obj("primitive", shape="sphere", size=[0.6, 0.6, 0.6], color="#ff0000", material="basic")
    glass = obj("primitive", shape="box", size=[1.4, 1.4, 1.4], color="#ffffff", material="basic", opacity=0.2)
    img = shots(scene(*((ball, glass) if inside_first else (glass, ball)), cam()), [0], media)[0][..., :3].astype(int)
    assert np.abs(img[H // 2, W // 2] - (255, 51, 51)).max() <= 3, img[H // 2, W // 2]
    assert np.abs(img[H // 2, W // 2 + 22] - (51, 51, 51)).max() <= 3, img[H // 2, W // 2 + 22]


def test_group_moves_turns_and_fades_its_children(media):
    kid = box(position=[0.5, 0, 0])
    grp = obj("group", [entry("transform", {"x": 1.0, "opacity": 0.5})], objects=[kid], rotation=[0, 0, 90])
    a, b = shots(scene(kid, cam()), [0], media)[0], shots(scene(grp, cam()), [0], media)[0]
    ba, bb = bbox(a[..., 0] > 40), bbox(b[..., 0] > 20)
    ca, cb = ((ba[0] + ba[2]) / 2, (ba[1] + ba[3]) / 2), ((bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2)
    px = H / (2 * 5 * np.tan(np.radians(20)))
    assert abs(ca[0] - (W / 2 + 0.5 * px)) < 2
    assert abs(cb[0] - (W / 2 + 1.0 * px)) < 2 and abs(cb[1] - (H / 2 - 0.5 * px)) < 2
    assert 100 < b[int(cb[1]), int(cb[0]), 0] < 160


def test_nested_group_child_keeps_its_own_animation(media):
    spin = obj("primitive", [entry("animate", {"property": "rotation", "value": keyframes((0, 0), (1, 90))})],
               shape="box", size=[1.2, 0.2, 0.2], color="#ffffff", material="basic")
    c = scene(obj("group", objects=[obj("group", objects=[spin])], position=[1, 0, 0]), cam())
    a, b = shots(c, [0, 1], media)
    ba, bb = bbox(a[..., 0] > 100), bbox(b[..., 0] > 100)
    assert ba[2] - ba[0] > 3 * (ba[3] - ba[1])
    assert bb[3] - bb[1] > 3 * (bb[2] - bb[0])
    assert abs((ba[0] + ba[2]) / 2 - (bb[0] + bb[2]) / 2) < 2


def test_cameras_and_lights_are_refused_in_a_group():
    from code2video.schema.validate import validate
    r = validate(scene(obj("group", objects=[cam()]), cam()))
    assert any("holds" in str(e) for e in r.errors)


def moved(inf, st):
    from code2video.render.native.three_d import parts as P
    rel = {k: np.asarray(v).reshape(4, 4) for k, v in st["rel"].items()}
    w = P.worlds(inf, {}, rel)
    return {i: w[i] @ np.linalg.inv(inf["world"][i]) for i in rel}


def test_parts_state_explodes_and_moves_named_parts(media):
    from code2video.render.native.three_d import parts as P
    inf = P.info(media / "input" / "c2v_product.glb")
    fit = P.fit_matrix(inf, 2.0)
    assert P.state(inf, [], 0.0, fit) == {"rel": {}, "mat": {}}
    ex = moved(inf, P.state(inf, [], 1.0, fit))
    lo, hi = inf["bounds"]
    mid = (lo + hi) / 2
    for i, d in ex.items():
        c = (inf["sub"][i][0] + inf["sub"][i][1]) / 2
        m = (d @ np.append(c, 1))[:3]
        assert np.allclose(m - c, c - mid, atol=1e-6)
    one = P.state(inf, [{"name": "mesh1", "position": [0, 1, 0], "visible": False}], 0.0, fit)
    i = inf["names"].index("mesh1")
    assert np.allclose(moved(inf, one)[i][:3, 3], [0, 1 / fit[0, 0], 0])
    assert one["mat"][f"{i}:0"]["vis"] is False


def test_part_hidden_and_recoloured_in_the_render(media):
    base = obj("model", src="input:c2v_product.glb", fit=3)
    hid = obj("model", src="input:c2v_product.glb", fit=3, parts=[{"name": "*", "visible": False}])
    red = obj("model", src="input:c2v_product.glb", fit=3, parts=[{"name": "*", "color": "#ff0000"}],
              metalness=0, roughness=1)
    imgs = [shots(scene(m, cam(), obj("lights", lights=[{"type": "ambient", "intensity": 3}])), [0], media)[0]
            for m in (base, hid, red)]
    assert (imgs[0][..., :3].max(-1) > 30).sum() > 500
    assert (imgs[1][..., :3].max(-1) > 30).sum() == 0
    lit = imgs[2][..., :3].max(-1) > 30
    assert (imgs[2][lit][:, 0] > 2 * imgs[2][lit][:, 1]).mean() > 0.95


def test_part_opacity_fades_in_the_render(media):
    imgs = [shots(scene(obj("model", src="input:c2v_product.glb", fit=3, parts=p), cam(),
                        obj("lights", lights=[{"type": "ambient", "intensity": 3}])), [0], media)[0]
            for p in ([], [{"name": "*", "opacity": 0.3}])]
    assert imgs[1].astype(float).sum() < 0.6 * imgs[0].astype(float).sum()


def test_gltf_transmission_shows_what_is_behind(media):
    from code2video.nodes.script_model import build_glb
    (media / "input" / "c2v_glass.glb").write_bytes(build_glb(
        'back = box(1, 0.1, 1, at=(0, 1, 0)) | mat("red", color=(1, 0, 0), emissive=(1, 0, 0))\n'
        'pane = box(3, 0.1, 3, at=(0, -1, 0)) | mat("glass", color=(0.6, 0.6, 0.6), roughness=0.05, transmission=1)'))
    img = shots(scene(obj("model", src="input:c2v_glass.glb", fit=2), cam(),
                      obj("lights", lights=[{"type": "ambient", "intensity": 3}])), [0], media)[0]
    c = img[H // 2, W // 2, :3].astype(int)
    assert c[0] > 120 and c[1] < 60


def refraction_scene(glass):
    bars = [obj("primitive", shape="box", size=[0.12, 3, 0.1], position=[-1.6 + i * 0.4, 0, -1.5], color="#ff4040",
                material="basic") for i in range(9)]
    return scene(*bars, glass, cam(), obj("lights", lights=[{"type": "ambient", "intensity": 1}]))


@pytest.mark.parametrize("engine", ["pygfx", "raycast"])
def test_glass_thickness_refracts_on_both_engines(engine):
    glass = lambda **kw: obj("primitive", shape="cylinder", size=[1.8, 0.4, 1.8], color="#ffffff",  # noqa: E731
                             roughness=0.05, transmission=1.0, rotation=[90, 35, 0], segments=96, **kw)
    thin, thick = (shots(refraction_scene(glass(**kw)), [0], engine=engine)[0] for kw in ({}, {"thickness": 0.4}))
    d = np.abs(thin[..., :3].astype(int) - thick[..., :3]).max(-1) > 60
    assert d[:, W // 2 - 30:W // 2 + 30].sum() > 300
    assert d[:, :W // 2 - 70].sum() == 0 and d[:, W // 2 + 70:].sum() == 0


def glass_glb(media, name, volume, ior=None):
    import json
    import struct
    from code2video.nodes.script_model import build_glb
    b = build_glb('pane = cyl(0.9, 0.4, segs=96) | mat("glass", color=(1, 1, 1), roughness=0.05, transmission=1)')
    n = struct.unpack_from("<I", b, 12)[0]
    g = json.loads(b[20:20 + n])
    if volume:
        g["materials"][0].setdefault("extensions", {})["KHR_materials_volume"] = {"thicknessFactor": volume}
    if ior:
        g["materials"][0].setdefault("extensions", {})["KHR_materials_ior"] = {"ior": ior}
    js = json.dumps(g).encode()
    js += b" " * (-len(js) % 4)
    rest = b[20 + n:]
    (media / "input" / name).write_bytes(b"glTF" + struct.pack("<III", 2, 20 + len(js) + len(rest), len(js)) + b"JSON"
                                          + js + rest)
    return f"input:{name}"


@pytest.mark.parametrize("engine", ["pygfx", "raycast"])
def test_gltf_volume_refracts(media, engine):
    def model(src):
        return obj("model", src=src, fit=2.6, rotation=[90, 35, 0])
    thin, thick = (shots(refraction_scene(model(glass_glb(media, f"c2v_lens{v}.glb", v))), [0], media, engine)[0]
                   for v in (0, 0.6))
    d = np.abs(thin[..., :3].astype(int) - thick[..., :3]).max(-1) > 60
    assert d[:, W // 2 - 30:W // 2 + 30].sum() > 300
    assert d[:, :W // 2 - 70].sum() == 0 and d[:, W // 2 + 70:].sum() == 0


def test_gltf_glass_with_ior_draws_as_glass(media):
    src = glass_glb(media, "c2v_lens_ior.glb", 0, 1.45)
    img = shots(refraction_scene(obj("model", src=src, fit=2.6, rotation=[90, 35, 0])), [0], media)[0]
    assert mask(img, (255, 64, 64)).sum() > 1000


def test_part_rotation_turns_about_the_node_origin(media):
    from code2video.render.native.three_d import parts as P
    inf = P.info(media / "input" / "c2v_product.glb")
    i = inf["names"].index("mesh1")
    o = inf["origin"][i]
    st = P.state(inf, [{"name": "mesh1", "rotation": [0, 90, 30], "pivot": "origin"}], 0.0, P.fit_matrix(inf, 2.0))
    assert np.allclose((moved(inf, st)[i] @ np.append(o, 1))[:3], o, atol=1e-6)


def ref(measure, anchor):
    return {"v": 1, "kind": "ref", "params": {"layer": "s", "measure": measure, "anchor": anchor}}


def follower(anchor, color="#00ff00"):
    return layer("shape", {"shape": "rect", "width": 0.02, "height": 0.04, "fill": color},
                 chain=[entry("transform", {"x": ref("x", anchor), "y": ref("y", anchor),
                                            "opacity": ref("visible", anchor)})])


def test_label_follows_a_moving_object(media):
    mover = box(name="b", chain=[entry("animate", {"property": "x", "value": keyframes((0, -1.5), (1, 1.5))})])
    c = scene(mover, cam(), extra=[follower("b")], sid="s")
    for img in shots(c, [0, 0.5, 1], media):
        r, g = bbox(mask(img, (255, 64, 64))), bbox(mask(img, (0, 255, 0)))
        assert abs((r[0] + r[2]) / 2 - (g[0] + g[2]) / 2) < 2.5 and abs((r[1] + r[3]) / 2 - (g[1] + g[3]) / 2) < 2.5


def test_label_hides_behind_another_object(media):
    back = box(name="b", position=[0, 0, -2])
    wall = obj("primitive", shape="plane", size=[1.2, 3, 1], color="#4040ff", material="basic",
               chain=[entry("animate", {"property": "x", "value": keyframes((0, -3), (1, 0))})])
    c = scene(back, wall, cam(), extra=[follower("b")], sid="s")
    a, b = shots(c, [0, 1], media)
    assert mask(a, (0, 255, 0)).sum() > 10
    assert mask(b, (0, 255, 0)).sum() == 0


def test_anchor_point_on_an_object(media):
    c = scene(box(name="b", rotation=[0, 0, 45]), cam(), extra=[follower("b@0.3,0.3,0.3")], sid="s")
    img = shots(c, [0], media)[0]
    g = bbox(mask(img, (0, 255, 0)))
    from code2video.render.native.three_d.scene import q_euler, q_mat
    p = q_mat(q_euler(0, 0, 45)) @ np.array([0.3, 0.3, 0.3])
    px = H / (2 * (5 - p[2]) * np.tan(np.radians(20)))
    assert abs((g[0] + g[2]) / 2 - (W / 2 + p[0] * px)) < 2.5
    assert abs((g[1] + g[3]) / 2 - (H / 2 - p[1] * px)) < 2.5


def test_instances_grid_count_reveal_and_tiles(media):
    from code2video.render.native.three_d.instances import count, layout
    p = {"layout": "grid", "grid": [4, 3, 2], "spacing": [1, 1, 1]}
    assert count(p) == 24
    m, cols, regs = layout({**p, "tiles": [4, 3]}, 0, np.eye(4))
    assert np.allclose(m[0, :3, 3], [-1.5, 1.0, 0.5]) and np.allclose(regs[5], [0.25, 1 / 3, 0.5, 2 / 3])
    m0, _, _ = layout({**p, "reveal": 0.0}, 0, np.eye(4))
    assert np.allclose(m0[:, :3, :3], 0)
    half, _, _ = layout({**p, "reveal": 0.5}, 0, np.eye(4))
    shown = np.abs(half[:, 0, 0]) > 1e-6
    assert shown[:12].all() and not shown[-8:].any()


def test_instances_render_thousands_in_one_object(media):
    inst = obj("instances", template=[obj("primitive", shape="box", size=[0.05, 0.05, 0.05], color="#ffffff",
                                          material="basic")],
               layout="grid", grid=[60, 40, 1], spacing=[0.07, 0.07, 1], colors=["#ff0000", "#00ff00"])
    img = shots(scene(inst, cam()), [0], media)[0]
    assert mask(img, (255, 0, 0)).sum() > 1000 and mask(img, (0, 255, 0)).sum() > 1000


def test_extrusion_depth_and_text_animate(media):
    t = obj("primitive", [entry("animate", {"property": "depth", "value": keyframes((0, 1.0), (1, 0.01))}),
                          entry("animate", {"property": "text", "value": keyframes((0, "AB"), (1, "ABCD"))})],
            shape="text", text="AB", text_size=0.8, color="#ffffff", rotation=[0, 60, 0])
    a, b = shots(scene(t, cam(), obj("lights", lights=[{"type": "ambient", "intensity": 3}])), [0, 1], media)
    wa, wb = bbox(a[..., 0] > 40), bbox(b[..., 0] > 40)
    assert wa[2] - wa[0] > 1.3 * (wb[2] - wb[0]) or (wb[3] - wb[1]) != (wa[3] - wa[1])
    assert (a[..., 0] > 40).sum() != (b[..., 0] > 40).sum()


def test_rounded_plane_cuts_its_corners(media):
    sq = obj("primitive", shape="plane", size=[2, 1.2, 1], color="#ffffff", material="basic")
    rd = obj("primitive", shape="plane", size=[2, 1.2, 1], radius=0.4, color="#ffffff", material="basic")
    a, b = shots(scene(sq, cam()), [0], media)[0], shots(scene(rd, cam()), [0], media)[0]
    x0, y0, x1, y1 = bbox(a[..., 0] > 128)
    assert a[y0 + 1, x0 + 1, 0] > 200 and b[y0 + 1, x0 + 1, 0] < 30
    assert b[(y0 + y1) // 2, (x0 + x1) // 2, 0] > 200


def test_shadow_catcher_draws_only_the_shadow(media):
    floor = obj("primitive", shape="plane", size=[8, 8, 1], rotation=[-90, 0, 0], position=[0, -1, 0],
                material="shadow", opacity=0.7)
    caster = obj("primitive", shape="box", size=[0.8, 0.8, 0.8], position=[0, -0.2, 0], color="#ffffff")
    lit = obj("lights", lights=[{"type": "directional", "intensity": 3, "position": {"x": 0.5, "y": 5, "z": 0.5}}])
    view = cam(position=[0, 3, 5])
    alone = shots(scene(floor, view, lit, bg="#ffffff", shadows="pcf"), [0], media)[0]
    both = shots(scene(floor, caster, view, lit, bg="#ffffff", shadows="pcf"), [0], media)[0]
    assert alone[..., :3].min() > 250
    dark = both[..., :3].max(-1) < 120
    assert dark.sum() > 200
    assert np.abs(both[dark][:, 0].astype(int) - both[dark][:, 2]).max() < 8


def test_glass_shows_what_is_behind_and_its_highlights(media):
    glass = obj("primitive", shape="plane", size=[3, 2, 1], color="#ffffff", roughness=0.05, transmission=1.0)
    light = obj("lights", lights=[{"type": "point", "intensity": 30, "position": {"x": 0.3, "y": 0.2, "z": 1.2}}])
    img = shots(scene(glass, cam(), light, bg="#2050c0"), [0], media)[0]
    corner = img[30, 60, :3].astype(int)
    assert np.abs(corner - [32, 80, 192]).max() < 25
    assert img[..., :3].max(-1).max() > 230


def test_fog_fades_far_surfaces(media):
    near = obj("primitive", shape="box", size=[0.6, 0.6, 0.6], position=[-1, 0, 2], color="#ff0000", material="basic")
    far = obj("primitive", shape="box", size=[1.6, 1.6, 1.6], position=[2.5, 0, -12], color="#ff0000", material="basic")
    img = shots(scene(near, far, cam(fov=50), fog="#808080", fog_near=3, fog_far=18), [0], media)[0]
    n = img[mask(img, (255, 0, 0), 60)]
    assert len(n) > 50
    reds = img[..., 0].astype(int) - img[..., 1]
    far_px = (reds > 20) & (reds < 150)
    assert far_px.sum() > 50


def test_spot_volume_lights_the_air(media):
    spot = {"type": "spot", "intensity": 40, "position": {"x": 0, "y": 3, "z": 0}, "target": {"x": 0, "y": -3, "z": 0},
            "outer_cone_angle": 15, "inner_cone_angle": 8, "cast_shadow": False}
    side = box(position=[-2.2, -1.0, 0])
    off = shots(scene(side, cam(), obj("lights", lights=[spot])), [0], media)[0]
    on = shots(scene(side, cam(), obj("lights", lights=[{**spot, "volume": 0.05}])), [0], media)[0]
    assert off[H // 2, W // 2, :3].max() < 5
    assert on[H // 2, W // 2, :3].min() > 40 and on[H // 2, 10, :3].max() < 10


def test_surface_maps_are_seamless_and_fixed():
    from code2video import surface3d
    for kind in ("brushed", "scratched", "concrete", "noise"):
        r1, n1 = surface3d.maps(kind, 1.0, 128)
        r2, n2 = surface3d.maps(kind, 1.0, 128)
        assert (r1 == r2).all() and (n1 == n2).all()
        rows = np.abs(np.diff(n1.astype(int), axis=0)).mean()
        assert np.abs(n1[0].astype(int) - n1[-1]).mean() < 1.5 * rows


def edge(img):
    h = img.shape[0]
    g = img[int(h * 0.42):int(h * 0.58), :, 0].astype(float)
    return float(np.abs(np.diff(g, axis=1)).max(1).mean())


def test_in_focus_subject_stays_sharp(media):
    c = SCENES["i3_sharp_dof"].build(media)
    sharp = copy.deepcopy(c)
    sharp["layers"][1]["params"]["objects"][-1]["params"]["dof"] = False
    for engine in (None, "raycast"):
        a, b = shots(sharp, [0], media, engine)[0], shots(c, [0], media, engine)[0]
        assert edge(b) / edge(a) > 0.95


def test_motion_blur_reaches_3d_objects(media):
    mover = box(color="#ffffff", chain=[entry("animate", {"property": "x", "value": keyframes((0, -3), (1, 3))})])
    c = scene(mover, cam())
    c["canvas"]["motion_blur"] = {"samples": 8, "shutter": 180}
    img = shots(c, [0.5], media)[0]
    row = img[H // 2, :, 0].astype(int)
    assert ((row > 20) & (row < 235)).sum() >= 4


def warned(objects, engine=None, **params):
    from code2video.render import render_frames
    return render_frames(scene(*objects, cam(), **({"engine": engine} if engine else {}), **params), [0, 0.5], backend="native").warnings


def test_what_the_engines_leave_out_is_said():
    rect = {"type": "rectArea", "intensity": 2, "width": 1, "height": 1, "position": {"x": 0, "y": 0, "z": 3}}
    spot = {"type": "spot", "intensity": 2, "position": {"x": 0, "y": 3, "z": 0}, "volume": 0.05}
    ball = obj("primitive", shape="sphere", size=[1, 1, 1])
    for n in (4, 5):
        got = warned([ball, obj("lights", lights=[rect] * n)])
        assert [w for w in got if "rect area" in w] == [f"5 rect area lights: the pygfx engine draws the first 4 (engine raycast "
                                                        "draws all of them)"] * (n > 4)
        got = warned([ball, obj("lights", lights=[spot] * n)])
        assert [w for w in got if "volume" in w] == ["5 spot lights with volume: the first 4 get a light shaft"] * (n > 4)
        pane = [obj("primitive", shape="plane", size=[1, 1, 1], position=[0, 0, -0.1 * i], opacity=0.3, side="double") for i in range(2 * n)]
        assert sum("more than 8 surfaces" in w for w in warned(pane, "raycast")) == (n > 4)


def test_device_mockup_3d_output_is_a_phone_with_thickness(media, monkeypatch):
    import torch
    from code2video.nodes import common
    from code2video.nodes.device import device_3d
    monkeypatch.setattr(common, "resolver", lambda: resolver_for(media))
    img = torch.rand(1, 400, 300, 3)
    g = device_3d("phone", {}, img, 0.1)
    body, face, glass = g["params"]["objects"]
    assert body["params"]["shape"] == "box" and body["params"]["size"][2] == 0.1 and body["params"]["radius"] > 0
    assert face["params"]["texture_region"][0] > 0 and glass["params"]["transmission"] == 1.0
    turned = {**g, "params": {**g["params"], "rotation": [0, 60, 0]}}
    out = shots(scene(turned, cam(), obj("lights", lights=[{"type": "ambient", "intensity": 2}])), [0], media)[0]
    assert (out[..., :3].max(-1) > 20).sum() > 2000

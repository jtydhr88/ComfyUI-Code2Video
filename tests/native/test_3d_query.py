import json
import math

import pytest

from code2video.schema.build import composition, entry, layer
from tests import fixtures_3d as F
from tests.native.scenes import resolver_for

pytestmark = pytest.mark.native_only


def obj(kind, **params):
    o = entry(kind, params)
    o["chain"] = []
    return o


def ground(**kw):
    return obj("primitive", shape="box", size=[4, 0.2, 4], position=[0, -0.1, 0], name="ground", **kw)


def cube(name, x=0.0, y=0.5, z=0.0, size=1.0):
    return obj("primitive", shape="box", size=[size] * 3, position=[x, y, z], name=name)


def camera(pos=(0, 3, 6), target=(0, 0, 0), **kw):
    return obj("camera", position=list(pos), target=list(target), **kw)


def snap(objects, root=None, t=0.0, w=320, h=180):
    from code2video.render.native.three_d.client import Scene3DLayer
    from code2video.render.native.three_d.query import SceneQuery
    from code2video.render.native.values import kind_defaults
    params = {**kind_defaults("layer", "scene3d"), "objects": list(objects)}
    path = (lambda r: root / r.split(":", 1)[1]) if root else (lambda r: r)
    return SceneQuery(Scene3DLayer(params, "t", path, lambda *a: None, {}, "0")).at(t, w, h)


@pytest.fixture(scope="module")
def models(tmp_path_factory):
    root = tmp_path_factory.mktemp("query")
    p, n, i = F.box(1, 1, 1)
    F.write_glb(root / "bust.glb", [{"pos": p, "nrm": n, "idx": i, "name": "body"},
                                    {"pos": p * 0.5, "nrm": n, "idx": i, "name": "head", "translation": [0, 0.75, 0]}])
    return root


def test_gap_above_and_sunk_from_the_mesh():
    s = snap([ground(), cube("above", y=0.502), cube("sunk", x=1.5, z=1.5, y=0.497), camera()])
    up, down = s.support("above"), s.support("sunk")
    assert up["gap"] == pytest.approx(0.002, abs=1e-4) and up["on"] == "ground" and up["under_lowest"]["y"] == \
        pytest.approx(0.0, abs=1e-4)
    assert down["gap"] == pytest.approx(-0.003, abs=1e-4) and down["resting_on"] == ["ground"]
    assert s.gap("above", "ground")["gap"] == pytest.approx(0.002, abs=1e-4)
    g = s.gap("sunk", "ground")
    assert g["depth"] == pytest.approx(0.003, abs=1e-4) and g["side"] == "a over b"


def test_a_file_of_nodes_without_a_mesh_is_an_object_with_nothing_to_draw(tmp_path):
    from code2video.render.native.three_d.raycast_engine import RaycastLayer
    from code2video.render.native.values import kind_defaults
    g = F.Glb()
    g.doc["nodes"].append({"name": "scatter", "translation": [1, 0, 0]})
    g.doc["scenes"][0]["nodes"] = [0]
    bare = obj("model", src=str(g.write(tmp_path / "bare.glb")), name="bare", fit=2.0)
    others = [ground(), cube("box"), camera()]
    s = snap([bare, *others])
    assert [(x["name"], x["triangles"]) for x in s.objects()] == [("bare", 0), ("ground", 12), ("box", 12)]
    assert s.support("box")["resting_on"] == ["ground"] and s.intersections() == [] and s.camera()["nearest"]["on"] == "ground"
    with pytest.raises(ValueError, match="'bare' has no visible geometry"):
        s.facts("bare")

    def drawn(*objects):
        return RaycastLayer({**kind_defaults("layer", "scene3d"), "objects": list(objects)}, "t", lambda r: r, lambda *a: None, {}, "0").frame(0, 160, 90)
    assert (drawn(bare, *others) == drawn(*others)).all() and drawn(*others).any() and not drawn(bare, camera()).any()


def test_overhang_and_tipping_past_an_edge():
    s = snap([ground(), cube("over", x=-1.8), cube("tips", x=-2.1, z=1.2), camera()])
    over = s.support("over")
    assert over["gap"] == pytest.approx(0.0, abs=1e-4) and over["overhang"] == pytest.approx(0.3, abs=1e-3)
    assert over["centre_outside"] == 0.0
    tips = s.support("tips")
    assert tips["centre_outside"] == pytest.approx(0.1, abs=0.02) and tips["overhang"] == pytest.approx(0.6, abs=1e-3)
    inside = s.inside("over", "ground")
    assert not inside["inside"] and inside["overhang"] == pytest.approx(0.3, abs=1e-6)
    assert inside["outside_area"] == pytest.approx(0.3, abs=1e-6)
    assert s.inside("over", "over")["inside"]


def test_intersections_from_the_geometry():
    s = snap([ground(), cube("a"), cube("b", x=0.9), cube("c", x=-1.5, z=-1.5), camera()])
    hits = s.intersections()
    assert [(h["a"], h["b"]) for h in hits] == [("a", "b")]
    assert hits[0]["depth"] == pytest.approx(0.1, abs=3e-3)
    assert s.intersections(tol=0.2) == []


def test_group_children_and_facts():
    kids = [cube("base", y=0.25, size=0.5), cube("top", y=0.75, size=0.5)]
    grp = obj("group", objects=kids, position=[1, 0, 0], rotation=[0, 90, 0], name="stack")
    s = snap([ground(), grp, camera()])
    f = s.facts("stack")
    assert f["triangles"] == 24 and f["bounds"]["min"] == pytest.approx([0.75, 0, -0.25], abs=1e-5)
    assert f["bounds"]["max"] == pytest.approx([1.25, 1, 0.25], abs=1e-5)
    assert f["position"] == pytest.approx([1, 0, 0]) and f["rotation"] == pytest.approx([0, 90, 0], abs=1e-3)
    assert f["footprint"]["area"] == pytest.approx(0.25, abs=1e-6)
    assert s.support("top")["on"] == "base" and s.support("stack")["resting_on"] == ["ground"]
    assert s.intersections() == []
    with pytest.raises(ValueError, match="no 3D object named 'nope'"):
        s.facts("nope")


def test_camera_inside_a_sphere_and_near_plane():
    ball = obj("primitive", shape="sphere", size=[2, 2, 2], segments=96, name="ball")
    inside = snap([ball, camera((0.1, 0, 0.2), (0, 0, -1))]).camera()
    assert inside["inside"] == "ball" and inside["clearance"]["on"] == "ball"
    near = snap([ball, camera((0, 0, 1.05), (0, 0, 0), near=0.1)]).camera()
    assert near["inside"] is None and near["clipped"] > 0.5 and near["clipped_objects"] == ["ball"]
    assert near["nearest"]["depth"] == pytest.approx(0.05, abs=2e-3)
    far = snap([ball, camera((0, 0, 4), (0, 0, 0))]).camera()
    assert far["clipped"] == 0 and far["nearest"]["depth"] == pytest.approx(3.0, abs=5e-3) and far["roll"] == 0


FACE = {"face": {"point": [0, 0, 0.5], "facing": [0, 0, 1], "up": [0, 1, 0], "size": 0.5}}


def bust(rotation=(0, 0, 0), **kw):
    return obj("model", src="input:bust.glb", rotation=list(rotation), name="bust", **{"markers": FACE, **kw})


def test_marked_face_toward_away_rolled_and_hidden(models):
    cam = camera((0, 0, 5), (0, 0, 0), fov=50)
    v = snap([bust(), cam], models).view("bust@face")
    assert v["angle"] == pytest.approx(0, abs=0.01) and v["roll"] == pytest.approx(0, abs=0.01)
    assert (v["x"], v["y"]) == (pytest.approx(0.5), pytest.approx(0.5)) and v["visible"] == 1.0
    assert v["size"] == pytest.approx(0.5 / (2 * 4.5 * math.tan(math.radians(25))), abs=1e-4)
    away = snap([bust((0, 180, 0)), cam], models).view("bust@face")
    assert away["angle"] == pytest.approx(180, abs=0.01) and away["visible"] == 0.0
    rolled = snap([bust((0, 0, 90)), cam], models).view("bust@face")
    assert abs(rolled["roll"]) == pytest.approx(90, abs=0.01) and rolled["angle"] == pytest.approx(0, abs=0.01)
    wall = obj("primitive", shape="plane", size=[3, 3, 1], position=[0, 0, 2], name="wall")
    hidden = snap([bust(), wall, cam], models).view("bust@face")
    assert hidden["visible"] == 0.0 and hidden["angle"] == pytest.approx(0, abs=0.01)
    half = obj("primitive", shape="plane", size=[1.5, 3, 1], position=[-0.75, 0, 2], name="half")
    assert snap([bust(), half, cam], models).view("bust")["visible"] == pytest.approx(0.5, abs=0.06)
    point = snap([bust(), cam], models).view("bust@0,0,0.5")
    assert point["angle"] is None and point["visible"] == 1.0


def test_parts_and_a_marker_on_a_moved_part(models):
    head = {"face": {"point": [0, 0.75, 0.25], "facing": [0, 0, 1], "part": "head", "size": 0.2}}
    s = snap([bust(markers=head, parts=[{"name": "head", "position": [0.25, 0, 0]}]), camera((0, 0, 5))], models)
    f = s.facts("bust/head")
    assert f["bounds"]["min"] == pytest.approx([0, 0.5, -0.25], abs=1e-5) and f["triangles"] == 12
    assert f["position"] == pytest.approx([0.25, 0.75, 0], abs=1e-5)
    assert s.objects()[0]["parts"] == ["body", "head"]
    with pytest.raises(ValueError, match="'bust' has no part 'hat'; parts with a surface: body, head"):
        s.facts("bust/hat")
    m = s.marker(s.select("bust@face"))
    assert m["point"] == pytest.approx([0.25, 0.75, 0.25], abs=1e-5)
    head = s.support("bust/head")
    assert head["on"] == "bust" and head["gap"] == pytest.approx(0, abs=1e-4)


def test_a_bone_says_what_to_ask_instead(models):
    F.skinned_glb(models / "tube.glb")
    s = snap([obj("model", src="input:tube.glb", name="robot"), camera()], models)
    with pytest.raises(ValueError, match="'elbow' of the 3D model 'robot' has no surface to measure: it is a bone.*Ask about 'robot'.*"
                                         "parts with a surface: tube$"):
        s.facts("robot/elbow")
    assert s.facts("robot/tube")["triangles"] > 0


def test_queries_follow_animation():
    keys = [{"t": 0, "position": [0, 0, 5], "target": [0, 0, 0]}, {"t": 2, "position": [0, 0, 1.02], "target": [0, 0, 0]}]
    lift = {"kind": "animate", "params": {"property": "y", "value": {"v": 1, "kind": "keyframes", "params": {
        "keys": [{"t": 0, "value": 0}, {"t": 2, "value": 0.5}]}}}}
    box = cube("box", y=0.5)
    box["chain"] = [lift]
    objs = [ground(), box, obj("camera", position=[0, 0, 5], target=[0, 0, 0], keys=keys)]
    a, b = snap(objs, t=0.0), snap(objs, t=2.0)
    assert a.support("box")["gap"] == pytest.approx(0, abs=1e-4) and b.support("box")["gap"] == pytest.approx(0.5, abs=1e-4)
    assert a.camera()["clipped"] == 0 and b.camera()["clipped"] > 0


@pytest.mark.parametrize("kitchen", [True, False])
def test_camera_lying_on_a_surface(kitchen, no_kitchen):
    if not kitchen:
        no_kitchen()

    def clipped(**kw):
        return snap([ground(), cube("wall", y=1.0), obj("camera", **kw)]).camera()["clipped"]
    assert clipped(position=[0, 0, 1.02], target=[0, 0, 0]) == pytest.approx(0.5, abs=0.02)
    assert clipped(position=[0, 1, 0.5], target=[0, 1, 0]) == 1.0
    assert clipped(position=[0, 1, 0.5], target=[0, 1, 5]) == 0.0


def test_agent_check_reports_names_times_and_values(tmp_path):
    from code2video.agent.scene import check
    from code2video.render.prepare import prepare
    keys = [{"t": 0, "position": [0, 2, 6], "target": [0, 0, 0]}, {"t": 1, "position": [0, 2, 6], "target": [0, 0, 0]},
            {"t": 1.5, "position": [2.05, 0.5, 0], "target": [0, 0.5, 0]}, {"t": 2, "position": [2.05, 0.5, 0],
                                                                         "target": [0, 0.5, 0]}]
    objs = [ground(), cube("crate", x=1.5, y=0.53, size=1.0), cube("block", x=-1.0), cube("other", x=-0.2),
            obj("camera", position=[0, 2, 6], target=[0, 0, 0], keys=keys)]
    comp = composition([layer("scene3d", {"objects": objs}, id="set")], width=320, height=180, duration=2.0)
    prep = prepare(comp, resolver=resolver_for(tmp_path))
    fs, stats = check(comp, prep, list(range(0, 60, 3)))
    text = [f.problem for f in fs]
    assert stats["samples"] == 20 and stats["placement_checks"] == 1
    assert any("'crate' floats 0.03 above 'ground'" in t for t in text), text
    assert any("'block' and 'other' intersect, 0.2 deep" in t for t in text), text
    assert not any("sinks" in t or "'ground'" in t and "floats" not in t for t in text), text
    cut = [f for f in fs if "near plane" in f.problem]
    assert len(cut) == 1 and "'crate'" in cut[0].problem and 1.0 < cut[0].t <= 1.5, text
    assert all(f.level == "warning" and f.where == "3d scene layers[0]" for f in fs)


def test_look_check_includes_the_scene_check(tmp_path):
    from code2video.agent import look
    objs = [ground(), cube("crate", x=1.5, y=0.53), camera()]
    comp = composition([layer("scene3d", {"objects": objs})], width=320, height=180, duration=1.0)
    rep = look.run(comp, resolver_for(tmp_path), step=0.5)
    assert any(f.level == "warning" and "'crate' floats 0.03" in f.problem for f in rep.findings), rep.text()


def test_hidden_skinned_part_has_no_geometry(tmp_path):
    F.skinned_glb(tmp_path / "tube.glb")
    s = snap([obj("model", src="input:tube.glb", name="shown"),
              obj("model", src="input:tube.glb", name="hidden", position=[2, 0, 0],
                  parts=[{"name": "tube", "visible": False}]), camera()], tmp_path)
    assert s.facts("shown")["triangles"] == 2560
    with pytest.raises(ValueError, match="no visible geometry"):
        s.facts("hidden")


def test_scene_command_reads_media_from_the_input_dir(models, tmp_path, capsys):
    from code2video.agent.__main__ import main
    comp = composition([layer("scene3d", {"objects": [obj("model", src="input:bust.glb", name="bust"), camera()]})],
                       width=320, height=180, duration=1.0)
    (tmp_path / "comp.json").write_text(json.dumps(comp))
    assert main(["scene", str(tmp_path / "comp.json"), "facts", "bust", "--at", "0", "--base", str(tmp_path),
                 "--input-dir", str(models)]) == 0
    assert json.loads(capsys.readouterr().out.splitlines()[-1])["result"]["triangles"] == 24


def test_markers_json_on_the_model_node(models, tmp_path, monkeypatch):
    import sys
    from io import BytesIO
    from tests.comfy_server import COMFY
    if str(COMFY) not in sys.path:
        sys.path.insert(0, str(COMFY))
    monkeypatch.setattr("code2video.media._comfy_roots", lambda: {"temp": tmp_path})
    from comfy_api.latest import Types
    from code2video.nodes.three_d_objects import Model3D

    def glb():
        return Types.File3D(BytesIO((models / "bust.glb").read_bytes()), file_format="glb")
    p = Model3D.execute(model_3d=glb(), markers_json=json.dumps(FACE)).result[0]["params"]
    assert p["markers"] == FACE
    assert "markers" not in Model3D.execute(model_3d=glb()).result[0]["params"]
    with pytest.raises(ValueError, match="markers_json"):
        Model3D.execute(model_3d=glb(), markers_json="[1, 2]")


def shell(name, y=0.0, size=(1.0, 1.5, 1.0), **kw):
    return obj("primitive", shape="cylinder", size=list(size), position=[0, y, 0], name=name, **kw)


def issues(*objects):
    from code2video.agent.scene import placement
    return [(kind, who) for kind, who, *_ in placement(snap([*objects, camera((0, 2, 6))]))]


def test_parts_that_interlock_are_one_object_and_objects_that_run_into_each_other_are_not():
    lamp = obj("group", name="lamp", objects=[shell("body", 0.75), shell("ring", 1.5, (1.05, 0.2, 1.05))])
    assert issues(ground(), lamp, shell("shade", 0.75, (1.02, 1.5, 1.02))) == []
    core = obj("group", name="core", objects=[shell("stem", 0.75, (0.3, 1.2, 0.3))])
    assert issues(ground(), obj("group", name="thing", objects=[obj("group", name="skin", objects=[shell("hull", 0.75)]), core])) == []
    assert ("sinks", "cup") in issues(ground(), cube("cup", y=0.45))
    table = obj("primitive", shape="box", size=[3, 0.2, 3], position=[0, 0.9, 0], name="table")
    assert ("sinks", "cup") in issues(ground(), table, cube("cup", y=1.45))
    assert ("intersects", "a|b") in issues(ground(), cube("a", x=-0.4, y=0.5), cube("b", x=0.4, y=0.5))


def test_parts_that_come_apart_during_the_shot_do_not_float(tmp_path):
    from code2video.agent.scene import check
    from code2video.render.prepare import prepare

    def floating(first):
        lid = cube("lid", y=first + 1.5)
        lid["chain"] = [{"v": 1, "kind": "animate", "params": {"property": "y", "value": {"v": 1, "kind": "keyframes", "params": {
            "keys": [{"t": 0, "value": 0}, {"t": 1, "value": 1}]}}}}]
        box = obj("group", name="box", objects=[cube("case"), lid])
        comp = composition([layer("scene3d", {"objects": [ground(), box, camera((0, 2, 8))]})], width=320, height=180, duration=1.0)
        fs, _ = check(comp, prepare(comp, resolver=resolver_for(tmp_path)), [0, 10, 20])
        return [f.problem for f in fs if "'lid' floats" in f.problem]
    assert floating(0.0) == []
    assert floating(0.3)


def room(shape="box", side="double", **kw):
    return obj("primitive", shape=shape, size=[20, 20, 20], position=[0, 9, 0], side=side, **kw)


@pytest.mark.parametrize("shape, name", [("box", {}), ("sphere", {}), ("box", {"name": "walls"})])
def test_a_backdrop_round_the_set_and_the_camera_is_a_room(shape, name):
    walls = room(shape, **name)
    assert issues(ground(), cube("crate", y=0.5), walls) == []
    s = snap([ground(), cube("crate", y=0.5), walls, camera((0, 2, 6))])
    assert s.camera()["inside"] is None and s.support("crate")["on"] == "ground"
    assert ("floats", "crate") in issues(ground(), cube("crate", y=0.6), walls)
    assert ("intersects", "a|b") in issues(ground(), cube("a", x=-0.4, y=0.5), cube("b", x=0.4, y=0.5), walls)


def test_the_floor_and_walls_of_a_room_hold_and_stop_things():
    walls = room(name="walls")
    assert issues(cube("crate", y=-0.5), walls) == []
    assert ("floats", "crate") in issues(cube("crate", y=-0.4), walls)
    assert ("sinks", "crate") in issues(cube("in", x=4, y=-0.5), cube("crate", y=-0.8), walls)
    assert any(kind == "intersects" for kind, _ in issues(cube("in", y=-0.5), obj("group", name="g", objects=[cube("crate", x=9.8, y=-0.5)]), walls))


def test_a_solid_box_round_a_thing_is_no_room():
    near = snap([cube("crate", y=0.5), room(side="front", name="walls"), camera((0, 2, 6))])
    assert not near.rooms and [(h["a"], h["b"]) for h in near.intersections()] == [("crate", "walls")]
    far = snap([cube("crate", y=0.5), room(name="walls"), camera((0, 2, 60))])
    assert not far.rooms and [(h["a"], h["b"]) for h in far.intersections()] == [("crate", "walls")]
    alone = snap([obj("primitive", shape="sphere", size=[2, 2, 2], side="double", name="ball"), camera((0.1, 0, 0.2), (0, 0, -1))])
    assert alone.camera()["inside"] == "ball"


def test_what_stands_on_its_own_ground_does_not_rest_on_what_it_passes():
    yard = obj("group", name="yard", objects=[obj("primitive", shape="plane", size=[8, 8, 1], rotation=[-90, 0, 0]),
                                              obj("primitive", shape="box", size=[2, 0.2, 2], position=[0, 1.1, 0])])
    assert issues(yard, cube("post", y=0.5)) == []


def test_what_is_lifted_during_the_shot_does_not_float(tmp_path):
    from code2video.agent.scene import check
    from code2video.render.prepare import prepare

    def floating(first):
        crate = cube("crate", y=first)
        crate["chain"] = [{"v": 1, "kind": "animate", "params": {"property": "y", "value": {"v": 1, "kind": "keyframes", "params": {
            "keys": [{"t": 0, "value": 0}, {"t": 1, "value": 0.5}]}}}}]
        comp = composition([layer("scene3d", {"objects": [ground(), crate, camera((0, 2, 8))]})], width=320, height=180, duration=1.0)
        fs, _ = check(comp, prepare(comp, resolver=resolver_for(tmp_path)), [0, 10, 20])
        return [f.problem for f in fs if "floats" in f.problem]
    assert floating(0.5) == [] and floating(0.6)


def test_the_check_casts_its_rays_as_the_ray_caster_does():
    import torch
    from code2video.render.native.raycast.mesh import _closest_hit_rays_bvh, _torch_triangle_bvh
    from code2video.render.native.three_d.query import closest
    g = torch.Generator().manual_seed(1)
    tri = torch.rand((900, 1, 3), generator=g) * 4 + torch.rand((900, 3, 3), generator=g) * 0.6
    o, d = torch.rand((4000, 3), generator=g) * 6 - 1, torch.nn.functional.normalize(torch.randn((4000, 3), generator=g), dim=-1)
    bvh = _torch_triangle_bvh(tri)
    t0, f0, h0 = _closest_hit_rays_bvh(o, d, tri, bvh, 0.0, 1e30)
    t1, f1, h1 = closest(o, d, 1 / d, tri, bvh, 0.0, 1e30)
    assert bool(h0.any()) and torch.equal(h0, h1) and torch.equal(t0, t1) and torch.equal(f0, f1)


def test_what_did_not_move_is_not_measured_again(tmp_path):
    from code2video.agent.scene import check
    from code2video.render.native.three_d import query
    from code2video.render.prepare import prepare
    mover = cube("mover", x=1.5, y=0.5, size=0.4)
    mover["chain"] = [{"v": 1, "kind": "animate", "params": {"property": "x", "value": {"v": 1, "kind": "keyframes", "params": {
        "keys": [{"t": 0, "value": 0}, {"t": 1, "value": 0.2}]}}}}]
    comp = composition([layer("scene3d", {"objects": [ground(), cube("a", x=-0.4, y=0.5), cube("b", x=0.4, y=0.5), mover, camera((0, 2, 8))]})],
                       width=320, height=180, duration=1.0)
    pairs, plain = [], query.Snapshot._depth_in
    query.Snapshot._depth_in = lambda self, a, b, pb: pairs.append({self.name(a), self.name(b)}) or plain(self, a, b, pb)
    try:
        fs, stats = check(comp, prepare(comp, resolver=resolver_for(tmp_path)), [0, 10, 20])
    finally:
        query.Snapshot._depth_in = plain
    assert stats["placement_checks"] == 3 and pairs.count({"a", "b"}) == 2 and any("'a' and 'b' intersect" in f.problem for f in fs)


def keyed(o, prop, *keys, **more):
    o["chain"] = [*o["chain"], {"v": 1, "kind": "animate", "params": {"property": prop, "value": {"v": 1, "kind": "keyframes", "params": {
        "keys": [{"t": t, "value": v, **more} for t, v in keys]}}}}]
    return o


def told(tmp_path, *objects, dur=1.0, step=5):
    from code2video.agent.scene import check
    from code2video.render.prepare import prepare
    comp = composition([layer("scene3d", {"objects": [*objects, camera((0, 2, 8))]})], width=320, height=180, duration=dur)
    return [f.problem for f in check(comp, prepare(comp, resolver=resolver_for(tmp_path)), list(range(0, int(dur * 30), step)))[0]]


def test_a_thing_that_floats_is_told_however_it_comes_in(tmp_path):
    for prop, keys in (("opacity", ((0, 0), (0.3, 1))), ("scale", ((0, 0), (0.3, 1))), ("scale", ((0, 0), (0.3, 1.3), (0.6, 1))),
                       ("opacity", ((0, 1), (0.6, 1), (0.8, 0))), ("scale", ((0, 1), (0.5, 1), (0.9, 0))), ("y", ((0, 4), (0.4, 0)))):
        text = told(tmp_path, ground(), keyed(cube("crate", y=0.6), prop, *keys))
        assert any("'crate' floats 0.1 above 'ground'" in t for t in text), (prop, keys, text)
        assert not any("floats" in t for t in told(tmp_path, ground(), keyed(cube("crate", y=0.5), prop, *keys))), (prop, keys)
    slow = keyed(cube("crate", y=0.6), "scale", (0, 0), (2.5, 1))
    assert any("'crate' floats 0.1 above 'ground'" in t for t in told(tmp_path, ground(), slow, dur=4.0))


def test_what_lands_flies_past_or_belongs_to_a_group_that_grows_does_not_float(tmp_path):
    lands = keyed(cube("ball", y=0.5), "y", (0, 0.9), (2.5, 0))
    flies = keyed(keyed(cube("bird", y=0.5), "y", (0, 3), (0.5, 0.6), (1, 3)), "x", (0, -1), (1, 1))
    assert not any("floats" in t for t in told(tmp_path, ground(), lands, dur=3.0) + told(tmp_path, ground(), flies))
    case = [cube("case"), cube("lid", y=1.6)]
    grows = keyed(obj("group", name="box", objects=case), "scale", (0, 0), (0.6, 1))
    assert any("'lid' floats 0.1 above 'case'" in t for t in told(tmp_path, ground(), grows))
    case[1] = keyed(cube("lid", y=1.6), "opacity", (0, 0), (0.5, 1))
    assert any("'lid' floats 0.1 above 'case'" in t for t in told(tmp_path, ground(), obj("group", name="box", objects=case)))


def test_a_thing_scaled_flat_is_measured_like_any_other(tmp_path):
    card = cube("card", y=0.6)
    card["chain"] = [entry("transform", {"scale": [0, 1]})]
    assert any("'card' floats 0.1 above 'ground'" in t for t in told(tmp_path, ground(), card))


def ell(**kw):
    return obj("group", name="ell", objects=[obj("primitive", shape="box", size=[1, 0.2, 0.6], position=[-2, 0.1, 0]),
                                             obj("primitive", shape="box", size=[0.2, 2, 0.6], position=[-2.6, -0.8, 0])], **kw)


def test_what_lies_on_an_edge_with_a_part_beside_it_reaches_past_and_tips():
    assert issues(ground(), ell()) == [("overhangs", "ell"), ("tips", "ell")]


def test_what_hangs_in_balance_or_carries_what_touches_it_does_not_tip():
    hook = obj("primitive", shape="box", size=[1, 0.1, 0.1], position=[0, 2, 0], name="rail")
    coat = obj("group", name="coat", objects=[obj("primitive", shape="box", size=[0.1, 0.05, 0.4], position=[0, 2.075, 0]),
                                              obj("primitive", shape="box", size=[0.1, 1, 0.05], position=[0, 1.55, 0.2]),
                                              obj("primitive", shape="box", size=[0.1, 1, 0.05], position=[0, 1.55, -0.2])])
    assert not any(who == "coat" for _, who in issues(ground(), hook, coat))
    tray = [obj("primitive", shape="box", size=[4, 0.2, 2], position=[0, 0.1, 0]), obj("primitive", shape="box", size=[1.5, 0.1, 1], position=[-1.2, 1.25, 0]),
            obj("primitive", shape="box", size=[0.1, 1.1, 1], position=[-1.9, 0.75, 0])]
    assert issues(obj("group", name="shelf", objects=tray), cube("post", x=-1.2, y=0.7)) == []
    desk = obj("group", name="desk", objects=[obj("primitive", shape="box", size=[3, 0.1, 1], position=[0, 1.05, 0]),
                                              obj("primitive", shape="box", size=[0.1, 1, 1], position=[1.4, 0.5, 0])])
    assert issues(desk, cube("chair", x=-1, y=0.5)) == []


def test_a_model_whose_faces_look_inward_is_a_room(tmp_path):
    p, n, i = F.box(20, 20, 20)
    F.write_glb(tmp_path / "in.glb", [{"pos": p, "nrm": -n, "idx": i.reshape(-1, 3)[:, ::-1].reshape(i.shape), "name": "walls"}])
    F.write_glb(tmp_path / "out.glb", [{"pos": p, "nrm": n, "idx": i, "name": "walls"}])

    def seen(file, *objects):
        from code2video.agent.scene import camera_issues, placement
        s = snap([*objects, obj("model", src=f"input:{file}", name="walls", position=[0, 9, 0]), camera((0, 2, 6))], tmp_path)
        return [(kind, who) for kind, who, *_ in placement(s) + camera_issues(s)]
    assert seen("in.glb", ground(), cube("crate")) == [] and seen("in.glb", cube("crate", y=-0.5)) == []
    assert seen("in.glb", ground(), cube("crate", y=0.6)) == [("floats", "crate")]
    assert ("inside", "walls") in seen("out.glb", ground(), cube("crate"))


def test_a_scene_of_many_objects_is_checked_in_steps_that_grow_with_their_number():
    from torch.utils._python_dispatch import TorchDispatchMode

    from code2video.agent.scene import placement

    class Steps(TorchDispatchMode):
        taken = 0

        def __torch_dispatch__(self, func, types, args=(), kwargs=None):
            self.taken += 1
            return func(*args, **(kwargs or {}))

    def steps(n):
        with Steps() as s:
            assert placement(snap([*[cube("", x=2 * i) for i in range(n)], camera(pos=(0, 3, 60))])) == []
        return s.taken
    assert steps(160) < 5 * steps(40)

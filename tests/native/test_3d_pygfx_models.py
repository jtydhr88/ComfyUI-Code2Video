import numpy as np
import pytest

from code2video.schema.build import entry
from tests import fixtures_3d as F3
from tests.native.fixtures_3d_pygfx import H, W, bbox, cam, close_worker, lit, near, obj, scene, shots  # noqa: F401
from tests.native.scenes import resolver_for

pytestmark = pytest.mark.native_only


def test_model_clip_is_seek_exact(resolver):
    F3.animated_glb(resolver.roots["input"] / "arm.glb")

    def comp(**p):
        return scene(obj("model", src="input:arm.glb", **p), cam(position=[0, 3, 5]),
                     obj("lights", lights=[{"type": "directional", "intensity": 3, "position": {"x": 2, "y": 4, "z": 3}}],
                         environment={"color": "#ffffff", "ground_color": "#555555", "intensity": 1}), duration=3)

    def width(img):
        b = bbox(lit(img, 40))
        return b[2] - b[0]
    spin = shots(comp(animation="spin"), [0, 0.5, 1.0, 2.0], resolver)
    w = [width(i) for i in spin]
    assert w[0] > 2.5 * w[1] and abs(w[2] - w[0]) < 8 and np.array_equal(spin[0], spin[3]), w
    assert np.array_equal(shots(comp(animation="0"), [0.5], resolver)[0], spin[1]), "by index == by name"
    held = shots(comp(animation="spin", animation_time=0.5), [0, 2.5], resolver)
    assert np.array_equal(held[0], held[1]) and np.array_equal(held[0], spin[1])
    assert np.array_equal(shots(comp(animation="spin"), [1.0], resolver)[0], spin[2]), "a frame alone"
    lift = shots(comp(animation="lift", animation_loop=False), [0, 2.5], resolver)
    assert bbox(lit(lift[1], 40))[1] < bbox(lit(lift[0], 40))[1] - 15, "lift holds its last pose"
    with pytest.raises(Exception, match=r"no animation clip 'dance'; the file has 0: spin, 1: lift"):
        shots(comp(animation="dance"), [0], resolver)
    assert width(shots(comp(fit=1.0), [0], resolver)[0]) < width(spin[0]) * 0.75


def test_model_formats(resolver):
    from code2video.render.native.errors import NotCovered
    inp = resolver.roots["input"]
    (inp / "sub").mkdir()
    F3.write_gltf(inp / "sub" / "bar.gltf", [F3.pointer()])
    F3.write_obj(inp / "box.obj")
    F3.write_stl(inp / "box.stl")
    F3.write_ply(inp / "box.ply")
    F3.write_fbx(inp / "box.fbx")
    for src in ("input:sub/bar.gltf", "input:box.obj", "input:box.stl", "input:box.ply"):
        img = shots(scene(obj("model", src=src, rotation=[20, 30, 0]), cam()), [0], resolver)[0]
        assert lit(img, 40).sum() > 1500, src
    c = shots(scene(obj("model", src="input:box.ply"), cam()), [0], resolver)[0][H // 2, W // 2, :3].astype(int)
    assert c[1] > c[0] + 40 and c[1] > c[2] + 40, f"PLY vertex colours are used: {c}"
    with pytest.raises(NotCovered, match="FBX model input:box.fbx.*convert it to GLB"):
        shots(scene(obj("model", src="input:box.fbx"), cam()), [0], resolver)


def test_pivot_turns_parts_together():
    def centre(**kw):
        slab = obj("primitive", shape="box", size=[0.6, 0.6, 0.2], position=[0, 0, 0.8], color="#ff4040",
                   material="basic", chain=[entry("transform", {"rotation_y": 90})], **kw)
        b = bbox(near(shots(scene(slab, cam(position=[0, 0, 6])), [0])[0], (255, 64, 64)))
        return (b[0] + b[2]) / 2 - W / 2
    turned, plain = centre(pivot=[0, 0, -0.8]), centre()
    assert turned > 15 and abs(plain) < 3, f"x of the slab after a quarter turn: {turned} about the pivot, {plain} " \
                                           "about its own centre (px from the middle)"


def test_skinned_shadow_warning_and_tone_mappings(resolver):
    from code2video.render import render_frames
    F3.skinned_glb(resolver.roots["input"] / "tube.glb")
    c = scene(obj("model", src="input:tube.glb", animation="bend"), cam(), shadows="vsm")
    r = render_frames(c, [0.5], backend="native", resolver=resolver)
    assert not any("bind pose" in w for w in r.warnings), "ray-traced shadows of skinned meshes (package I2)"
    c["layers"][-1]["params"]["ray_traced_shadows"] = "off"
    r = render_frames(c, [0.5], backend="native", resolver=resolver)
    assert any("skinned or morphed mesh casts its shadow in the bind pose" in w for w in r.warnings), r.warnings
    assert any("'vsm' are drawn as 'pcf'" in w for w in r.warnings), r.warnings
    ball = obj("primitive", shape="sphere", size=[2, 2, 2], color="#ffffff", roughness=0.6)
    key = obj("lights", lights=[{"type": "directional", "intensity": 8, "position": {"x": 1, "y": 2, "z": 4}}])
    out = {t: shots(scene(ball, key, cam(), tone_mapping=t), [0])[0][H // 2, W // 2, 0]
           for t in ("none", "linear", "reinhard", "cineon", "aces", "agx", "neutral")}
    assert out["none"] == 255 and all(out[t] < 255 for t in ("reinhard", "aces", "agx", "neutral")), out
    assert len({int(v) for v in out.values()}) >= 5, out


def test_fit_sizes_a_skinned_model_under_a_scaled_rig_by_its_drawn_vertices(resolver):
    F3.skinned_glb(resolver.roots["input"] / "tube.glb")
    F3.skinned_glb(resolver.roots["input"] / "rig.glb", rig=0.01)

    def rows(src, engine):
        img = shots(scene(obj("model", src=src, fit=1.5), cam(),
                          obj("lights", lights=[{"type": "ambient", "intensity": 3}]), engine=engine), [0], resolver)[0]
        ys = np.nonzero((img[..., :3].max(-1) > 30).any(1))[0]
        return int(ys.min()), int(ys.max())
    plain = rows("input:tube.glb", "pygfx")
    assert 50 < plain[1] - plain[0] < 120, plain
    for engine in ("pygfx", "raycast"):
        got = rows("input:rig.glb", engine)
        assert abs(got[0] - plain[0]) <= 2 and abs(got[1] - plain[1]) <= 2, (engine, got, plain)


def test_bones_are_posed_as_pygfx_poses_them(tmp_path):
    from code2video.render.workers import Worker
    path = F3.skinned_glb(tmp_path / "rig.glb", rig=0.01)
    at = [[[0.5, 0.0], [1.0, 0.0]], [[1.7, 0.4], [0.6, 0.4]], [[0.3, 1.2], [0.0, 1.0]], [[2.5, 0.0], [0.5, 0.0]],
          [[0.5, 0.0], [1.0, 0.0]]]
    with Worker("tests.native.worker_3d_handlers:Bones", start_timeout=120, call_timeout=120) as w:
        got = w.call("pose", {"path": str(path), "at": at})[0]["at"]
    assert max(d for d, _ in got) < 1e-6, got
    bend = [b for _, b in got]
    assert bend[0] == bend[4] > 0.3 and len(set(bend)) == 4, bend


def test_check_reports_fbx():
    from code2video.render.native.check import uncovered
    c = scene(obj("model", src="input:x.fbx"), cam())
    assert [i["what"] for i in uncovered(c)] == ["objects[0] FBX model input:x.fbx"]


@pytest.mark.parametrize("engine", ["pygfx", "raycast"])
def test_textured_material_on_a_mesh_without_uvs(tmp_path, engine):
    from code2video.agent import look
    pos, nrm, _, idx = F3.uv_sphere(32, 16)
    g = F3.Glb()
    attrs = {"POSITION": g.acc(pos, "VEC3", 34962, True), "NORMAL": g.acc(nrm, "VEC3", 34962)}
    g.doc["materials"].append({"pbrMetallicRoughness": {"baseColorTexture": {"index": g.image(F3.checker(64, 4))},
                                                        "baseColorFactor": [0.2, 0.8, 0.2, 1], "metallicFactor": 0.0}})
    g.doc["meshes"].append({"name": "hat", "primitives": [{"attributes": attrs, "indices": g.acc(idx.reshape(-1), "SCALAR", 34963), "material": 0}]})
    g.doc["nodes"].append({"mesh": 0, "name": "hat"})
    g.doc["scenes"][0]["nodes"] = [0]
    (tmp_path / "input").mkdir()
    g.write(tmp_path / "input" / "nouv.glb")
    c = scene(obj("model", src="input:nouv.glb", fit=1.6), cam(), obj("lights", lights=[{"type": "ambient", "intensity": 3}]),
              engine=engine, w=160, h=90, duration=0.5)
    img = shots(c, [0.0], resolver_for(tmp_path))[0]
    r, gr, b = (int(v) for v in img[45, 80, :3])
    assert gr > 180 and gr - r > 80 and abs(r - b) < 12, (r, gr, b)
    rep = look.run(c, resolver_for(tmp_path), step=0.25)
    assert any(f.where == "renderer" and "nouv.glb: mesh 'hat' has textures but no UVs" in f.problem
               for f in rep.findings), rep.text()


@pytest.mark.parametrize("engine", ["pygfx", "raycast"])
@pytest.mark.parametrize("extra", [{}, {"shading": "toon"}, {"shading": "unlit"}, {"parts": [{"name": "*", "color": "#ff0000"}]}])
def test_base_color_factor_alpha(tmp_path, engine, extra):
    cases = [("MASK", 0.0), ("BLEND", 0.0), ("BLEND", 0.5), ("OPAQUE", 0.0), ("MASK", 0.8)]
    (tmp_path / "input").mkdir()
    pos = np.array([[-0.5, -0.5, 0], [0.5, -0.5, 0], [0.5, 0.5, 0], [-0.5, 0.5, 0]], np.float32)
    objs = []
    for i, (mode, a) in enumerate(cases):
        g = F3.Glb()
        attrs = {"POSITION": g.acc(pos, "VEC3", 34962, True), "NORMAL": g.acc(np.tile(np.float32([0, 0, 1]), (4, 1)), "VEC3", 34962)}
        g.doc["materials"].append({"pbrMetallicRoughness": {"baseColorFactor": [1, 0, 0, a], "metallicFactor": 0.0},
                                   "alphaMode": mode, "alphaCutoff": 0.5, "doubleSided": True})
        g.doc["meshes"].append({"primitives": [{"attributes": attrs, "indices": g.acc(np.uint16([0, 1, 2, 0, 2, 3]), "SCALAR", 34963), "material": 0}]})
        g.doc["nodes"].append({"mesh": 0, "name": "quad"})
        g.doc["scenes"][0]["nodes"] = [0]
        g.write(tmp_path / "input" / f"q{i}.glb")
        objs.append(obj("model", src=f"input:q{i}.glb", position=[i - 2, 0, 0], **extra))
    c = scene(*objs, cam(projection="orthographic", ortho_height=3), obj("lights", lights=[{"type": "ambient", "intensity": 3}]),
              bg="#ffffff", engine=engine, duration=0.5)
    img = shots(c, [0.0], resolver_for(tmp_path))[0][..., :3].astype(int)
    got = [tuple(img[90, 40 + 60 * i]) for i in range(len(cases))]
    want = [(255, 255, 255), (255, 255, 255), (255, 128, 128), (255, 0, 0), (255, 0, 0)]
    assert all(np.abs(np.array(g) - w).max() < 12 for g, w in zip(got, want)), got

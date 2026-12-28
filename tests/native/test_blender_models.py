import json
import subprocess
from pathlib import Path

import numpy as np
import pytest
from scipy.spatial import cKDTree

from code2video.render.backend import blender_available
from code2video.render.blender import find
from code2video.render.blender.convert import converted
from code2video.render.blender.pool import BLENDER
from tests import fixtures_3d as F3
from tests.native import fixtures_raycast as FR
from tests.native.harness import content_bbox
from tests.native.test_blender_scene import DARK, DAY, drawn, layer, o

pytestmark = pytest.mark.native_only
needs_blender = pytest.mark.skipif(not blender_available(), reason="no Blender 4.5 or newer on this machine")
HERE = Path(__file__).parent
PLACED = dict(position=[0.3, -0.2, 0.5], rotation=[20, 35, 10], scale_xyz=[1.2, 0.8, 1.0])
VIEW = o("camera", position=[1.5, 2.2, 6], target=[0, 0, 0], fov=36)


@pytest.fixture(scope="module", autouse=True)
def close_workers():
    from code2video.render.native.three_d.client import POOL3D
    yield
    BLENDER.stop()
    POOL3D.stop()


def blender(script: str, *args) -> None:
    subprocess.run([find.find_blender().path, "--background", "--factory-startup", "--python-exit-code", "1", "--python",
                    str(HERE / script), "--", *map(str, args)], check=True, timeout=300)


@pytest.fixture(scope="module")
def case(tmp_path_factory):
    folder = tmp_path_factory.mktemp("case")
    blender("blender_case.py", folder / "case.blend")
    glb, blend, _ = converted(folder / "case.blend", folder / "made")
    return {"src": str(glb), "blend_file": str(blend)}


def packs_points(lay, i: int, state: dict) -> np.ndarray:
    from code2video.render.native.three_d.rc_gltf import GltfModel
    g, p, st = GltfModel(lay.srcs[i], "cpu"), lay.objects[i]["params"], state["objects"][i]
    mix = st.get("mix", 0.0)
    picks = [(g.clip_index(p.get("animation")), st["ct"], 1 - mix), (g.clip_index(p.get("animation2")), st.get("ct2", 0.0), mix)]
    rel = {int(k): np.reshape(v, (4, 4)) for k, v in ((st.get("parts") or {}).get("rel") or {}).items()}
    pos = g.pose(picks, rel)["pos"].numpy()
    m = np.reshape(st["m"], (4, 4)) @ lay.fits[i]
    return pos @ m[:3, :3].T + m[:3, 3]


def compared(tmp_path, times, **params) -> list[np.ndarray]:
    lay = layer("blender", [o("model", **PLACED, **params), VIEW, DARK])
    lay.loaded = {"durations": lay.durations("animation"), "durations2": lay.durations("animation2")}
    states = [lay.state(t, 64, 64) for t in times]
    (tmp_path / "job.json").write_text(json.dumps({"desc": lay.desc, "states": states}), encoding="utf-8")
    blender("blender_points.py", tmp_path / "job.json", tmp_path / "points.npz")
    made, own = np.load(tmp_path / "points.npz"), []
    for n, st in enumerate(states):
        a, b = made[f"s{n}"], packs_points(lay, 0, st)
        assert len(a) > 20
        far = max(cKDTree(a).query(b)[0].max(), cKDTree(b).query(a)[0].max())
        assert far < 2e-4, (n, far)
        own.append(b)
    return own


def moved(points: list[np.ndarray]) -> float:
    return float(np.linalg.norm(points[0] - points[1], axis=1).max())


GLBS = {"node": (F3.animated_glb, dict(animation="spin"), (0.3, 1.1)),
        "two clips": (F3.animated_glb, dict(animation="spin", animation2="lift", animation_mix=0.4), (0.3, 0.8)),
        "skin": (F3.skinned_glb, dict(animation="bend"), (0.2, 0.9)),
        "skin under a small rig": (lambda p: F3.skinned_glb(p, rig=0.01), dict(animation="bend", animation2="lean", animation_mix=0.3), (0.2, 0.9)),
        "turned joint": (F3.skinned_glb, dict(animation="bend", parts=[{"name": "elbow", "rotation": [20, 0, 30], "scale": 1.3}]), (0.2, 0.9)),
        "shape key": (FR.morph_glb, dict(animation="lean"), (0.3, 0.9))}


@needs_blender
@pytest.mark.parametrize("name", GLBS)
def test_a_glb_is_posed_as_the_pack_poses_it(tmp_path, name):
    make, params, times = GLBS[name]
    assert moved(compared(tmp_path, times, src=str(make(tmp_path / "m.glb")), fit=2.0, **params)) > 0.1


@needs_blender
@pytest.mark.parametrize("clip", ("open", "bend", "grow"))
def test_a_blend_file_is_posed_as_its_glb(tmp_path, case, clip):
    assert moved(compared(tmp_path, (0.4, 1.0), animation=clip, fit=3.0, **case)) > 0.1


@needs_blender
def test_parts_and_explode_move_a_blend_file_as_its_glb(tmp_path, case):
    parts = [{"name": "lid", "position": [0, 0.4, 0], "rotation": [0, 30, 0]}, {"name": "high", "rotation": [0, 0, 40]}]
    assert len(compared(tmp_path, (0.4,), animation="open", parts=parts, explode=0.6, **case)[0])


def mask(img: np.ndarray) -> np.ndarray:
    return img[..., 3] > 127


@needs_blender
def test_parts_change_place_and_material(tmp_path):
    src = str(F3.product_glb(tmp_path / "m.glb"))
    view = o("camera", position=[0, 0, 5], target=[0, 0, 0], fov=35)
    parts = [{"name": "mesh0", "color": "#ff0000", "metalness": 0.0, "roughness": 1.0}, {"name": "mesh1", "visible": False},
             {"name": "mesh3", "opacity": 0.4, "position": [0, 0.3, 0]}]
    objects = [o("model", src=src, fit=3.0, parts=parts), view, DAY]
    a, b = (drawn(e, objects) for e in ("pygfx", "blender"))
    assert (mask(a) == mask(b)).mean() > 0.99
    for y in (12, 90):
        assert np.abs(a[y, 120].astype(int) - b[y, 120]).max() < 40, y
    assert b[90, 120, 0] > 150 > 60 > b[90, 120, 1]


@needs_blender
def test_explode_spreads_the_parts_as_on_pygfx(tmp_path):
    src = str(F3.product_glb(tmp_path / "m.glb"))
    view = o("camera", position=[0, 0, 5], target=[0, 0, 0], fov=60)
    whole, a, b = (drawn(e, [o("model", src=src, fit=2.0, explode=k), view, DAY]) for e, k in (("blender", 0), ("pygfx", 0.8), ("blender", 0.8)))
    assert (mask(a) == mask(b)).mean() > 0.998 > 0.995 > (mask(whole) == mask(b)).mean()


@needs_blender
def test_tint_opacity_and_visibility_of_a_whole_model(tmp_path):
    src = str(FR.cutout_glb(tmp_path / "m.glb"))
    view = o("camera", position=[0, 0, 5], target=[0, 0, 0], fov=35)
    a, b = (drawn(e, [o("model", src=src, tint="#8080ff", opacity=0.5), view, DAY]).astype(int) for e in ("pygfx", "blender"))
    assert np.abs(a - b)[(a[..., 3] > 120) & (b[..., 3] > 120)].max() < 25
    assert np.abs(a[..., 3] - b[..., 3]).mean() < 4
    assert not drawn("blender", [o("model", src=src, visible=False), view, DAY]).any()


@needs_blender
def test_plain_meshes_and_gltf_with_files_beside_it(tmp_path):
    (tmp_path / "a b").mkdir()
    pos, nrm, idx = F3.box(1, 1, 1)
    F3.write_gltf(tmp_path / "a b" / "box.gltf", [{"pos": pos, "nrm": nrm, "idx": idx}])
    files = [tmp_path / "a b" / "box.gltf", F3.write_obj(tmp_path / "box.obj"), F3.write_stl(tmp_path / "box.stl"), F3.write_ply(tmp_path / "box.ply")]
    for f in files:
        objects = [o("model", src=str(f), rotation=[20, 30, 0], fit=2.5), VIEW, DAY]
        a, b = (drawn(e, objects) for e in ("pygfx", "blender"))
        edges = [content_bbox(np.repeat(mask(i)[..., None] * np.uint8(255), 3, 2), 0) for i in (a, b)]
        assert np.abs(np.subtract(*edges)).max() <= 1, f
    middle = b[68, 120, :3].astype(int)
    assert middle[1] > middle[0] + 40 and middle[1] > middle[2] + 20


@needs_blender
def test_a_blend_file_keeps_its_procedural_material_and_its_outline(case):
    objects = [o("model", fit=4.0, animation="open", animation_time=0.6, **case), VIEW, DAY]
    a, b = (drawn(e, objects, 480, 270) for e in ("pygfx", "blender"))
    assert (mask(a) == mask(b)).mean() > 0.995
    a, b = (i[145:172, 195:255].astype(int) for i in (a, b))
    assert np.std(a[..., 0] - a[..., 2]) < 3 and np.std(b[..., 0] - b[..., 2]) > 40


@needs_blender
def test_the_back_of_a_single_sided_surface_is_open(tmp_path):
    card = {"pos": np.array([[-1, -1, 0], [1, -1, 0], [1, 1, 0], [-1, 1, 0]], np.float32),
            "nrm": np.tile(np.array([[0, 0, 1]], np.float32), (4, 1)), "idx": np.array([0, 1, 2, 0, 2, 3], np.uint32)}
    src = str(F3.write_glb(tmp_path / "card.glb", [card]))
    view = o("camera", position=[0, 0, 5], target=[0, 0, 0], fov=35)
    for turn, alpha in ((0, 255), (180, 0)):
        made = [drawn(e, [o("model", src=src, rotation=[0, turn, 0]), view, DAY])[68, 120, 3] for e in ("pygfx", "blender")]
        assert made == [alpha, alpha]


@needs_blender
def test_a_blend_file_in_a_composition(case, tmp_path):
    from code2video.media import MediaResolver
    from code2video.render import render_frames
    from code2video.schema.build import composition, layer as entry
    src = Path(case["src"]).parents[1] / "case.blend"
    r = MediaResolver(roots={"input": src.parent}, store=tmp_path / "media")
    looks = {}
    for engine in ("raycast", "blender"):
        scene = entry("scene3d", {"engine": engine, "samples": 16, "objects": [o("model", src="input:case.blend", fit=4.0), VIEW, DAY]})
        res = render_frames(composition([scene], width=320, height=180, fps=30, duration=1.0, background="#000000"), [0.0], backend="native", resolver=r)
        looks[engine] = np.asarray(res.images[0])[..., :3].max(-1) > 20
    assert (looks["raycast"] == looks["blender"]).mean() > 0.97


@needs_blender
def test_a_clip_the_file_lacks_is_named(tmp_path):
    lay = layer("blender", [o("model", src=str(F3.animated_glb(tmp_path / "m.glb")), animation="jump"), VIEW, DAY])
    with pytest.raises(ValueError, match="no animation clip 'jump'; the file has 0: spin, 1: lift"):
        lay.frame(0, 32, 32)


@needs_blender
def test_a_damaged_blend_file_is_named(tmp_path):
    (tmp_path / "bad.blend").write_bytes(b"nothing")
    with pytest.raises(ValueError, match="bad.blend: Blender could not convert it to GLB: .*Error"):
        converted(tmp_path / "bad.blend", tmp_path / "made")


def test_a_blend_file_without_blender_says_what_to_do(tmp_path, monkeypatch):
    monkeypatch.setattr(find, "candidates", lambda: [])
    (tmp_path / "a.blend").write_bytes(b"x")
    with pytest.raises(FileNotFoundError, match="a.blend is opened with Blender; without it, use a GLB model.*C2V_BLENDER"):
        converted(tmp_path / "a.blend", tmp_path)

import copy
import os
import subprocess
import sys

import numpy as np
import pytest

from code2video.schema.build import composition, entry, keyframes, layer  # noqa: E402
from tests import fixtures_3d as F3  # noqa: E402
from tests.comfy_server import COMFY  # noqa: E402
from tests.native import harness as Hn  # noqa: E402
from tests.native.scenes import media_dir, resolver_for  # noqa: E402
from tests.native import scenes_3d as S1  # noqa: E402
from tests.native import scenes_3d_raycast as S2  # noqa: E402

pytestmark = pytest.mark.native_only
W, H = 320, 180
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


@pytest.fixture(autouse=True)
def close_worker():
    yield
    from code2video.render.native.three_d.client import POOL3D
    POOL3D.stop()


@pytest.fixture(scope="module")
def media(tmp_path_factory):
    root = tmp_path_factory.mktemp("media")
    media_dir(root)
    S2.files(root)
    return root


def raycast(c: dict) -> dict:
    c = copy.deepcopy(c)

    def walk(layers):
        for lyr in layers:
            if lyr.get("kind") == "scene3d":
                lyr["params"]["engine"] = "raycast"
            walk(lyr.get("children") or [])
    walk(c["layers"])
    return c


RC_SCENES = {f"rc_{n}": (lambda m, b=s.build: raycast(b(m)), s.times, n) for n, s in S1.SCENES.items()}


def build(name, media):
    if name in RC_SCENES:
        return RC_SCENES[name][0](media)
    return S2.SCENES[name].build(media)


def times_of(name):
    return RC_SCENES[name][1] if name in RC_SCENES else S2.SCENES[name].times


def session(c, media):
    from code2video.render import prepare
    from code2video.render.native import NativeSession
    from code2video.render.native.thread import call
    return call(NativeSession, prepare(c, resolver=resolver_for(media)), False, "auto")


def frame(s, n):
    from code2video.render.native.thread import call
    return call(s.frame, n)


def shots(c, ts, media, **kw):
    from code2video.render import render_frames
    return render_frames(c, ts, backend="native", resolver=resolver_for(media), **kw)


def obj(kind, chain=None, **params):
    o = entry(kind, params)
    o["chain"] = chain or []
    return o


@pytest.mark.parametrize("name", list(RC_SCENES))
def test_raycast_engine_matches_chrome(name, media):
    i1 = RC_SCENES[name][2]
    times, ref = Hn.ref_frames(i1)
    for t, img, r in zip(times, shots(build(name, media), times, media).images, ref):
        Hn.assert_close(img, r, "3d", where=f"{name} t{t}")


@pytest.mark.parametrize("name", list(S2.SCENES))
def test_matches_chrome(name, media):
    refs = Hn.ref_frames(name)
    assert refs is not None, f"no Chrome references for {name} in tests/refs/chrome"
    times, ref = refs
    assert times == S2.SCENES[name].times, "scene times changed: regenerate its references"
    for t, img, r in zip(times, shots(build(name, media), times, media).images, ref):
        Hn.assert_close(img, r, S2.SCENES[name].cls, where=f"{name} t{t}")


@pytest.mark.parametrize("name", [*S2.SCENES, *RC_SCENES])
def test_golden(name, media):
    s = session(build(name, media), media)
    bad = []
    for t in times_of(name):
        n = min(round(t * s.fps), s.frames - 1)
        r = Hn.golden(name, n, frame(s, n))
        if not r.ok:
            bad.append(f"f{n}: {r}")
    assert not bad, bad


@pytest.mark.parametrize("name", ["i2_skinned_shadow", "i2_morph_shadow", "i2_rc_alpha", "rc_i1_model",
                                  "rc_i1_textures", "rc_i1_layered"])
def test_order_independent(name, media):
    s = session(build(name, media), media)
    n = s.frames
    picks = sorted({0, n // 5, n // 3, n // 2, (2 * n) // 3, n - 1})
    bad = Hn.order_independent(lambda f: frame(s, f), picks,
                               lambda: (lambda f, s2=session(build(name, media), media): frame(s2, f)))
    assert bad == []


def tube_scene(engine="pygfx", rays="auto"):
    return composition([layer("background", {"fill": "#000000"}), layer("scene3d", {"objects": [
        obj("model", src="input:c2v_skinned.glb", animation="bend", position=[0, -1.1, 0], rotation=[0, 90, 0]),
        obj("primitive", shape="plane", size=[12, 12, 1], rotation=[-90, 0, 0], position=[0, -1.1, 0], color="#808080",
            roughness=1),
        obj("camera", position=[-1, 7, 3], target=[-1.2, -1.1, 0], fov=50),
        obj("lights", lights=[{"type": "directional", "intensity": 2, "position": {"x": 5, "y": 4, "z": 0.3}}],
            environment={"color": "#ffffff", "ground_color": "#444444", "intensity": 0.3})],
        "shadows": "pcf", "tone_mapping": "none", "engine": engine, "ray_traced_shadows": rays})], width=W, height=H,
        duration=2)


def test_raycast_joint_parts_and_crossfade_match_pygfx(media):
    def comp(engine, **p):
        return composition([layer("background", {"fill": "#000000"}), layer("scene3d", {"objects": [
            obj("model", src="input:c2v_skinned.glb", position=[0, -1.1, 0], **p),
            obj("camera", position=[0, 0, 5], target=[0, 0, 0], fov=40),
            obj("lights", lights=[{"type": "ambient", "intensity": 3}])], "tone_mapping": "none", "engine": engine})],
            width=W, height=H, duration=2)
    lit = lambda img: img[..., :3].max(-1) > 30  # noqa: E731
    cases = [{"parts": [{"name": "elbow", "rotation": [0, 0, 70]}]},
             {"animation": "bend", "animation_time": 1.0, "parts": [{"name": "elbow", "rotation": [0, 0, -40]}]},
             {"animation": "bend", "animation2": "lean", "animation_mix": 0.25}]
    for p in cases:
        a, b = (shots(comp(e, **p), [1.0], media).images[0] for e in ("pygfx", "raycast"))
        assert iou(lit(a), lit(b)) > 0.95, p


def shadow_mask(img):
    f = img[..., :3].astype(int)
    grey = (np.abs(f[..., 0] - f[..., 2]) < 12) & (f.sum(-1) > 30)
    inner = grey.copy()
    for dy in (-2, 0, 2):
        for dx in (-2, 0, 2):
            inner &= np.roll(np.roll(grey, dy, 0), dx, 1)
    lum = Hn.luma(img)
    return inner & (lum < 0.6 * np.median(lum[grey]))


def iou(a, b):
    return (a & b).sum() / max((a | b).sum(), 1)


def test_skinned_shadow_is_bent(media):
    hybrid = shots(tube_scene(), [0.0, 1.0], media)
    assert not any("bind pose" in w for w in hybrid.warnings), hybrid.warnings
    rc = shots(tube_scene("raycast"), [0.0, 1.0], media).images
    off = shots(tube_scene(rays="off"), [0.0, 1.0], media)
    assert any("bind pose" in w for w in off.warnings), off.warnings
    m = {k: [shadow_mask(i) for i in v] for k, v in (("hy", hybrid.images), ("rc", rc), ("off", off.images))}
    assert m["hy"][1].sum() > 300 and m["off"][1].sum() > 300
    assert iou(m["hy"][0], m["off"][0]) > 0.75, "straight tube: the same shadow both ways"
    assert iou(m["hy"][1], m["rc"][1]) > 0.8, "bent: the hybrid's shadow is the ray caster's"
    assert iou(m["hy"][1], m["off"][1]) < 0.6, "bent: not the bind pose's shadow"
    moved = m["hy"][1] & ~m["hy"][0]
    assert moved.sum() > 150, "the bent part's shadow lies where the straight tube cast none"


def test_hybrid_on_rigid_scene_matches_shadow_maps(media):
    c = S1.SCENES["i1_primitives"].build(media)
    maps = shots(c, [1.0], media).images[0]
    for lyr in c["layers"]:
        if lyr["kind"] == "scene3d":
            lyr["params"] = {**lyr["params"], "ray_traced_shadows": "on"}
    rays = shots(c, [1.0], media).images[0]
    m = Hn.metrics(maps, rays)
    assert m["ssim"] > 0.99 and m["mean"] < 0.5 and m["px32"] < 0.005, m


def test_worker_shadows_off_and_light_contribution(media):
    from code2video.render.native.three_d.client import Scene3DLayer
    from code2video.render.native.values import kind_defaults
    inp = media / "input"
    params = {**kind_defaults("layer", "scene3d"), "shadows": "pcf", "tone_mapping": "none", "objects": [
        obj("primitive", shape="plane", size=[8, 8, 1], rotation=[-90, 0, 0], position=[0, -0.5, 0], color="#ffffff"),
        obj("primitive", shape="box", size=[1, 1, 1], position=[0, 0.3, 0]),
        obj("camera", position=[0, 4, 4], target=[0, 0, 0], fov=45),
        obj("lights", lights=[{"type": "directional", "intensity": 2, "position": {"x": -3, "y": 5, "z": 0}},
                              {"type": "point", "intensity": 0, "position": {"x": 3, "y": 3, "z": 0}}])]}
    lay = Scene3DLayer(params, "t", lambda r: inp / r.split(":", 1)[1], lambda *a: None, {}, "0")
    full = lay.frame(0, W, H).astype(int)
    off = lay.frame(0, W, H, shadows_off=[0]).astype(int)
    dark = full[..., :3].sum(-1) < off[..., :3].sum(-1) - 60
    assert dark.sum() > 500, "the shadow is gone with light 0's shadow map off"
    d = lay.light(0, W, H, 0)
    assert d.shape == (H, W, 3) and d.dtype == np.float32
    assert d[H - 10, W // 2].min() > 0.05 and np.abs(lay.light(0, W, H, 1)).max() < 1e-3


def test_passes_against_analytic_values():
    from code2video.render.native.three_d.raycast_engine import RaycastLayer
    from code2video.render.native.values import kind_defaults
    fov = 40
    params = {**kind_defaults("layer", "scene3d"), "objects": [
        obj("primitive", shape="sphere", size=[1.2, 1.2, 1.2], segments=256, position=[-1, 0, 0]),
        obj("primitive", shape="box", size=[1, 1, 0.8], position=[1.1, 0, 0]),
        obj("camera", position=[0, 0, 6], target=[0, 0, 0], fov=fov)]}
    lay = RaycastLayer(params, "t", lambda r: r, lambda *a: None, {}, "0")
    p = lay.passes(0, W, H, ("depth", "normal", "object_id"), normal_space="view")
    d, n, ids = p["depth"], p["normal"], p["object_id"]
    th = np.tan(np.radians(fov) / 2)
    ys, xs = np.mgrid[0:H, 0:W]
    dx, dy = ((xs + 0.5) / W * 2 - 1) * th * W / H, (1 - (ys + 0.5) / H * 2) * th
    dirs = np.stack([dx, dy, -np.ones_like(dx)], -1)
    dirs /= np.linalg.norm(dirs, axis=-1, keepdims=True)
    oc = np.array([0, 0, 6.0]) - [-1, 0, 0]
    b = (dirs * oc).sum(-1)
    disc = b * b - (oc @ oc - 0.36)
    t = -b - np.sqrt(np.maximum(disc, 0))
    sphere = (disc > 1e-3) & (ids == 0)
    view_z = t * -dirs[..., 2]
    assert sphere.sum() > 1500 and np.abs(d[sphere] - view_z[sphere]).max() < 2e-3
    assert np.abs(np.median(d[ids == 1]) - 5.6) < 1e-3 and (np.abs(d[ids == 1] - 5.6) < 1e-3).mean() > 0.8
    assert (d[ids == 1] > 5.6 - 1e-3).all() and (d[ids == 1] < 6.4).all(), "side faces lie behind the front face"
    assert ids[2, 2] == -1 and np.isinf(d[2, 2]) and (n[2, 2] == 0).all()
    front = (ids == 1) & (np.abs(d - 5.6) < 1e-3)
    assert np.abs(n[front] - [0, 0, 1]).max() < 1e-3
    assert np.abs(np.linalg.norm(n[sphere], axis=-1) - 1).max() < 1e-3 and (n[sphere][:, 2] > 0).all()


def test_ao_and_shadow_passes():
    from code2video.render.native.three_d.raycast_engine import RaycastLayer
    from code2video.render.native.values import kind_defaults
    params = {**kind_defaults("layer", "scene3d"), "shadows": "off", "objects": [
        obj("primitive", shape="plane", size=[8, 8, 1], rotation=[-90, 0, 0], position=[0, -0.5, 0]),
        obj("primitive", shape="box", size=[1, 1, 1], position=[0, 0, 0]),
        obj("primitive", shape="sphere", size=[0.6, 0.6, 0.6], position=[-2, -0.2, 0], receive_shadow=False),
        obj("camera", position=[0, 5, 0.01], target=[0, 0, 0], fov=60),
        obj("lights", lights=[{"type": "directional", "intensity": 2, "position": {"x": 4, "y": 4, "z": 0}}])]}
    lay = RaycastLayer(params, "t", lambda r: r, lambda *a: None, {}, "0")
    p = lay.passes(0, W, H, ("object_id", "ao", "shadow"), ao_radius=0.5)
    ids, ao, sh = p["object_id"], p["ao"], p["shadow"]
    ground, x = ids == 0, np.arange(W)[None]
    ppu = H / 2 / (5.5 * np.tan(np.radians(30)))
    band = (np.abs(np.arange(H)[:, None] - H / 2) < 0.4 * ppu)
    under = ground & band & (x > W / 2 - 1.4 * ppu) & (x < W / 2 - 0.6 * ppu)
    lit = ground & band & (x > W / 2 + 0.8 * ppu)
    assert under.sum() > 200 and sh[under].mean() > 0.95 and sh[lit].max() < 0.01, "the box shadows -x of it"
    assert sh[ids == 2].max() == 0, "receive_shadow false"
    start = int(np.nonzero(ids[H // 2] == 1)[0].min())
    edge = ground & band & (x >= start - 3) & (x < start)
    assert ao[edge].mean() < ao[lit].mean() - 0.15 and ao[lit].mean() > 0.95, "occluded where ground meets box"


def test_passes_from_a_composition(media):
    from code2video.render.native.three_d.passes import scene_passes
    spin = [entry("animate", {"property": "rotation_y", "value": keyframes((0, 0), (1, 90))})]
    s3 = layer("scene3d", {"objects": [obj("model", src="input:c2v_arm.glb", fit=2, chain=spin),
                                       obj("camera", position=[0, 0, 4])], "width": 0.5}, start=0.5, id="scene")
    other = layer("spectrum", {})
    c = composition([layer("background", {"fill": "#000"}), other, s3], width=W, height=H, duration=2)
    out, warn = scene_passes(c, [0.5, 1.5], ("depth", "object_id"), layer="scene", resolver=resolver_for(media))
    assert out[0]["depth"].shape == (H, W // 2)
    a, b = ((o["object_id"] == 0).sum() for o in out)
    assert a > 500 and b > 0 and a != b, "layer time 0 and 1: the arm has turned"
    with pytest.raises(ValueError, match="no 3D scene layer 'nope'"):
        scene_passes(c, [0.5], ("depth",), layer="nope", resolver=resolver_for(media))


def test_object_index_of_a_group_selects_what_it_holds():
    if str(COMFY) not in sys.path:
        sys.path.insert(0, str(COMFY))
    from code2video.nodes.three_d_passes import Passes3D
    balls = [obj("primitive", shape="sphere", size=[0.5, 0.5, 0.5], position=[x, 0, 0]) for x in (-1.5, -0.5, 0.5, 1.5)]
    held = obj("group", objects=[balls[1], obj("group", objects=[balls[2]])])
    c = composition([layer("scene3d", {"objects": [balls[0], held, balls[3], obj("camera", position=[0, 0, 5])]})],
                    width=W, height=H, duration=1)
    for i, want in {-1: "1111", 0: "1000", 1: "0110", 2: "0100", 3: "0010", 4: "0010", 5: "0001"}.items():
        m = Passes3D.execute(c, object_index=i).result[2][0].numpy()
        assert "".join(str(int(m[H // 2, round(W / 2 + x * H / 10 / np.tan(np.radians(25)))])) for x in
                       (-1.5, -0.5, 0.5, 1.5)) == want, i


def test_double_sided_card_casts_its_shadow_by_rays(media):
    def scene(engine):
        return composition([layer("scene3d", {"objects": [
            obj("primitive", shape="plane", size=[8, 8, 1], rotation=[-90, 0, 0], position=[0, -1, 0]),
            obj("model", src="input:c2v_cutout.glb", rotation=[-90, 0, 0], position=[0, 0.3, 0]),
            obj("camera", position=[0, 5, 3], target=[0, -1, 0]),
            obj("lights", lights=[{"type": "directional", "intensity": 3, "position": {"x": 0.5, "y": 6, "z": 1}}])],
            "shadows": "pcf", "tone_mapping": "none", "engine": engine, "ray_traced_shadows": "on"})], width=W,
            height=H, duration=1)
    for engine in ("pygfx", "raycast"):
        img = shots(scene(engine), [0], media).images[0].astype(int)
        grey = np.abs(img[..., 0] - img[..., 2]) < 12
        dark = grey & (img.sum(-1) < 0.5 * np.median(img[grey].sum(-1)))
        assert dark.sum() > 300, f"{engine}: the card's shadow with its holes"


def test_worker_casts_rays_on_the_device_comfyui_chose(media, monkeypatch):
    import torch

    from code2video.render.native.three_d import client
    client.POOL3D.stop()
    monkeypatch.setattr(client, "comfy_device", lambda: torch.device("cpu"))
    monkeypatch.setattr(client.POOL3D, "handler", "tests.native.worker_3d_handlers:Counted")
    F3.skinned_glb(media / "input" / "tube.glb")
    F3.hair_cards_glb(media / "input" / "cards.glb", True)
    c = composition([layer("scene3d", {"objects": [
        obj("model", src="input:tube.glb", animation="bend"), obj("model", src="input:cards.glb", position=[1.2, 0, 0]),
        obj("primitive", shape="plane", size=[10, 10, 1], rotation=[-90, 0, 0], position=[0, -1.1, 0]),
        obj("camera", position=[0, 1.2, 5], target=[0, 0, 0], fov=45),
        obj("lights", lights=[{"type": "directional", "intensity": 3, "position": {"x": 3, "y": 5, "z": 4}}])],
        "shadows": "pcf"})], width=W, height=H, duration=1)
    shots(c, [0.5], media)
    n = client.ask("counts", {})[0]
    assert n["torch"] and not n["cuda"], n


def test_without_comfy_kitchen(media, no_kitchen):
    import torch

    from code2video.render.native import raycast as rc
    c = raycast(S1.SCENES["i1_primitives"].build(media))
    with_k = shots(c, [1.0], media)
    cuda = torch.cuda.is_available()
    assert rc.api().kitchen == cuda and any("comfy-kitchen" in w for w in with_k.warnings) != cuda
    no_kitchen()
    without = shots(c, [1.0], media)
    assert not rc.api().kitchen
    assert any("comfy-kitchen" in w and "much slower" in w for w in without.warnings), without.warnings
    m = Hn.metrics(with_k.images[0], without.images[0])
    assert m["mean"] < 0.05 and m["ssim"] > 0.999, m


def test_hybrid_shadow_without_comfy_kitchen(media, no_kitchen):
    a = shots(tube_scene(), [1.0], media)
    no_kitchen()
    b = shots(tube_scene(), [1.0], media)
    assert any("comfy-kitchen" in w for w in b.warnings), b.warnings
    m = Hn.metrics(a.images[0], b.images[0])
    assert m["mean"] < 0.05, m


BLOCK = """
import importlib.abc, sys
class Block(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path=None, target=None):
        if name.split('.')[0] in ('comfy', 'comfy_extras', 'comfy_api'):
            raise ImportError(f'blocked {name}')
sys.meta_path.insert(0, Block())
sys.path.insert(0, ROOT_PATH)
import numpy as np
from code2video.render.native import raycast
from code2video.render.native.three_d.raycast_engine import RaycastLayer
from code2video.render.native.values import kind_defaults
from code2video.schema.build import entry
def obj(kind, **p):
    o = entry(kind, p); o['chain'] = []; return o
params = {**kind_defaults('layer', 'scene3d'), 'shadows': 'pcf', 'objects': [
    obj('primitive', shape='plane', size=[6, 6, 1], rotation=[-90, 0, 0], position=[0, -0.5, 0]),
    obj('primitive', shape='torus', size=[1.4, 1.4, 1], color='#4cc9f0'),
    obj('camera', position=[0, 2, 4], target=[0, 0, 0]),
    obj('lights', lights=[{'type': 'directional', 'intensity': 3, 'position': {'x': 2, 'y': 4, 'z': 1}}])]}
img = RaycastLayer(params, 't', lambda r: r, lambda *a: None, {}, '0').frame(0, 160, 90)
print(int(img[..., 3].sum() > 0), int((img[45, 80, :3] > 60).any()))
print(sorted(m for m in sys.modules if m.split('.')[0] in ('comfy', 'comfy_extras', 'comfy_api')))
"""


def test_runs_without_core_render_mesh(tmp_path):
    script = tmp_path / "block.py"
    script.write_text(BLOCK.replace("ROOT_PATH", repr(ROOT)), "utf-8")
    r = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, timeout=300, cwd=str(tmp_path))
    assert r.returncode == 0, r.stderr[-3000:]
    first, mods = r.stdout.strip().splitlines()[-2:]
    assert first == "1 1" and mods == "[]"


def test_objects_of_one_file_share_its_model_and_textures(tmp_path):
    from code2video.render.native.three_d.rc_scene import RCScene
    pos, nrm, uv, idx = F3.uv_sphere(16, 8)
    g = F3.Glb()
    attrs = {"POSITION": g.acc(pos, "VEC3", 34962, True), "NORMAL": g.acc(nrm, "VEC3", 34962), "TEXCOORD_0": g.acc(uv, "VEC2", 34962)}
    prim = {"attributes": attrs, "indices": g.acc(idx.reshape(-1), "SCALAR", 34963)}
    tex = {"index": g.image(F3.checker(64, 4))}
    g.doc["materials"] += [{"pbrMetallicRoughness": {"baseColorTexture": tex, "roughnessFactor": r}} for r in (0.2, 0.8)]
    g.doc["meshes"].append({"primitives": [{**prim, "material": i % 2} for i in range(4)]})
    g.doc["nodes"].append({"mesh": 0, "name": "ball"})
    g.doc["scenes"][0]["nodes"] = [0]
    path = str(g.write(tmp_path / "ball.glb"))
    a, b = RCScene({"objects": [{"kind": "model", "path": path, "parts": p} for p in (True, False)]}).items
    assert a["gltf"] is b["gltf"] and (len(a["slots"]), len(b["slots"])) == (4, 2)
    assert len({id(s["texture"]) for s in a["slots"] + b["slots"]}) == 1 and not a["slots"][0]["texture"].mips


def test_raycast_draws_where_the_3d_worker_finds_no_adapter(media, monkeypatch):
    from code2video.render import render_frames
    from code2video.render.native.three_d.client import POOL3D

    def start(**kw):
        raise RuntimeError("no adapter")
    monkeypatch.setattr(POOL3D, "start", start)
    c = S1.SCENES["i1_primitives"].build(media)
    with pytest.raises(RuntimeError, match="no adapter"):
        render_frames(c, [0.5], backend="native", resolver=resolver_for(media))
    img = np.asarray(render_frames(raycast(c), [0.5], backend="native", resolver=resolver_for(media)).images[0])
    assert img[..., :3].std() > 10

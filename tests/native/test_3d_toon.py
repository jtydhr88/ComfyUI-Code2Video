
import numpy as np
import pytest

from tests.native import harness as Hn  # noqa: E402
from tests.native.scenes import bg, comp, media_dir, resolver_for  # noqa: E402
from tests.native.scenes_3d import o, s3d  # noqa: E402
from tests.native.scenes_3d_toon import SCENES, toon_files  # noqa: E402

pytestmark = pytest.mark.native_only
W, H = 480, 270


@pytest.fixture(autouse=True)
def close_worker():
    yield
    from code2video.render.native.three_d.client import POOL3D
    POOL3D.stop()


@pytest.fixture(scope="module")
def media(tmp_path_factory):
    root = tmp_path_factory.mktemp("media")
    media_dir(root)
    toon_files(root)
    return root


def render(c, media, engine=None, t=0.0):
    from code2video.render import render_frames
    if engine:
        c["layers"][1]["params"]["engine"] = engine
    r = render_frames(c, [t], backend="native", resolver=resolver_for(media))
    return r.images[0][..., :3].astype(np.float64), r.warnings


def lin(img):
    c = img / 255
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def scene(*objects, background="#000000", **params):
    cam = o("camera", position=[0, 0, 5], target=[0, 0, 0], projection="orthographic", ortho_height=3)
    return comp([bg(background), s3d([*objects, cam], tone_mapping="none", **params)], duration=1.0, w=W, h=H)


def side_light(x=1.0, z=0.0, cast=False):
    return o("lights", lights=[{"type": "directional", "intensity": 3.0, "position": {"x": 5 * x, "y": 0, "z": 5 * z},
                                "cast_shadow": cast}])


@pytest.mark.parametrize("name", list(SCENES))
def test_matches_chrome(name, media):
    from code2video.render import render_frames
    sc = SCENES[name]
    refs = Hn.ref_frames(name)
    assert refs is not None, f"no Chrome references for {name} in tests/refs/chrome"
    times, ref = refs
    assert times == sc.times, "scene times changed: regenerate its references"
    for t, img, r in zip(times, render_frames(sc.build(media), times, backend="native",
                                              resolver=resolver_for(media)).images, ref):
        Hn.assert_close(img, r, sc.cls, where=f"{name} t{t}")


@pytest.mark.parametrize("name", list(SCENES))
def test_golden(name, media):
    from code2video.render import prepare
    from code2video.render.native import NativeSession
    from code2video.render.native.thread import call
    sc = SCENES[name]
    s = call(NativeSession, prepare(sc.build(media), resolver=resolver_for(media)), False, "auto")
    bad = []
    for t in sc.times:
        n = min(round(t * s.fps), s.frames - 1)
        r = Hn.golden(name, n, call(s.frame, n))
        if not r.ok:
            bad.append(f"f{n}: {r}")
    assert not bad, bad


@pytest.mark.parametrize("threshold", [-0.4, 0.0, 0.5])
def test_ramp_steps_at_the_threshold_to_the_shade_colour(media, threshold):
    ball = o("primitive", shape="sphere", size=[2, 2, 2], segments=128, color="#ffffff", material="toon",
             shade_color="#808080", shade_threshold=threshold, shade_softness=0.01)
    img, _ = render(scene(ball, side_light()), media)
    row = lin(img[H // 2]).mean(-1)
    xs = (np.arange(W) + 0.5 - W / 2) / (H / 3)
    on = np.abs(xs) < 0.95
    lit, shade = np.percentile(row[on], 95), np.percentile(row[on], 5)
    assert shade / lit == pytest.approx(lin(np.array([128.0]))[0], rel=0.03)
    edge = xs[on][np.argmax(row[on] > (lit + shade) / 2)]
    assert edge == pytest.approx(threshold, abs=0.03)
    band = row[on & (np.abs(xs - threshold) > 0.05)]
    assert np.all((np.abs(band - lit) < 0.02 * lit) | (np.abs(band - shade) < 0.02 * lit))


def test_received_shadow_tints_towards_the_shade_colour(media):
    def floor(material):
        return o("primitive", shape="plane", size=[6, 6, 1], color="#ffffff", material=material,
                 shade_color="#4060c0", shade_softness=0.01)
    blocker = o("primitive", shape="box", size=[0.8, 0.8, 0.8], position=[0, 0, 1.5], color="#202020")
    light = o("lights", lights=[{"type": "directional", "intensity": 3.0, "position": {"x": 3, "y": 0, "z": 5},
                                 "cast_shadow": True, "shadow_area": 8}])
    toon, _ = render(scene(floor("toon"), blocker, light, shadows="pcf"), media)
    pbr, _ = render(scene(floor("standard"), blocker, light, shadows="pcf"), media)
    shadow, lit = lin(toon[H // 2, W // 2 - 80]), lin(toon[H // 2, W // 2 + 150])
    assert shadow / lit == pytest.approx(lin(np.array([64.0, 96.0, 192.0])), rel=0.06)
    assert pbr[H // 2, W // 2 - 80].max() < 10


def test_rim_lights_the_silhouette_only(media):
    def ball(strength):
        return o("primitive", shape="sphere", size=[2, 2, 2], segments=128, color="#404040", material="toon",
                 rim_color="#00ff00", rim_strength=strength, rim_width=0.3)
    with_rim, _ = render(scene(ball(1.0), side_light(0, 1)), media)
    without, _ = render(scene(ball(0.0), side_light(0, 1)), media)
    g = with_rim[..., 1] - without[..., 1]
    c, r = (H // 2, W // 2), H / 3
    assert g[c] < 2
    assert g[H // 2, int(W // 2 + 0.985 * r)] > 60
    assert np.all(np.abs(with_rim[..., 0] - without[..., 0]) < 2)


def test_outline_rings_the_silhouette(media):
    def ball(width):
        return o("primitive", shape="sphere", size=[2, 2, 2], segments=128, color="#ffffff", material="toon",
                 outline_width=width, outline_color="#ff0000")
    lit = side_light(0, 1)
    plain, _ = render(scene(ball(0.0), lit), media)
    ringed, _ = render(scene(ball(0.02), lit), media)
    ring = (ringed[..., 0] > 200) & (ringed[..., 1] < 60)
    ys, xs = np.nonzero(ring)
    rad = np.hypot(xs + 0.5 - W / 2, ys + 0.5 - H / 2)
    assert rad.min() > H / 3 - 2 and rad.max() < H / 3 + 0.02 * H + 2
    assert (plain[..., 0] > 200).sum() == pytest.approx((plain.max(-1) > 200).sum(), rel=0.01)


def cards(**kw):
    return scene(o("model", src="input:c2v_cards_premul.glb", fit=2.6, **kw),
                 o("lights", lights=[], environment={"color": "#ffffff", "intensity": 3.14159}),
                 background="#ffffff")


def test_layered_cards_draw_front_strands_over_back_ones(media):
    file_, _ = render(cards(), media)
    two, _ = render(cards(blend="premultiplied"), media)
    core = (slice(H // 2 - 20, H // 2 + 20), slice(W // 2 - 45, W // 2 - 5))
    red_file = (file_[core][..., 0] > file_[core][..., 2]).mean()
    red_two = (two[core][..., 0] > two[core][..., 2]).mean()
    assert red_file < 0.3 and red_two > red_file + 0.3, (red_file, red_two)


def test_premultiplied_keeps_soft_edges_without_dark_halos(media):
    def card(blend):
        return scene(o("primitive", shape="plane", size=[3, 3, 1], material="basic", texture="input:c2v_strands.png",
                       blend=blend), background="#ffffff")
    auto, _ = render(card("auto"), media)
    premul, _ = render(card("premultiplied"), media)
    row = slice(W // 2 - 120, W // 2 - 20)
    core = premul[H // 2, row, 0].min()
    assert core == pytest.approx(200, abs=10)
    assert auto[H // 2, row, 0].min() < core - 15


def test_gltf_unlit_and_mtoon_materials(media):
    def model(**kw):
        return scene(o("model", src="input:c2v_toon.glb", fit=2.6, **kw), side_light(1, 0.3))
    img, _ = render(model(), media)
    fx, tx, y = int(W / 2 + 0.6 * H / 3), int(W / 2 - 0.6 * H / 3), H // 2
    assert np.allclose(img[y - 20:y + 20, fx], [124, 219, 149], atol=2)
    shade, lit = lin(img[y, tx - 27]), lin(img[y, tx + 27])
    assert shade / lit == pytest.approx([0.5, 1 / 3, 0.5], rel=0.05)
    lit_all, _ = render(model(shading="toon"), media)
    assert lit_all[y, fx + 27].sum() - lit_all[y, fx - 27].sum() > 100
    pbr, _ = render(model(shading="pbr"), media)
    assert lin(pbr[y, tx - 27]).max() < 0.01


def test_raycast_engine_warns_and_draws(media):
    ball = o("primitive", shape="sphere", size=[2, 2, 2], color="#e05050", material="toon", outline_width=0.01)
    img, warn = render(scene(ball, side_light()), media, engine="raycast")
    assert any("drawn by the pygfx engine; raycast draws those materials" in w for w in warn), warn
    assert img[H // 2, W // 2 + 45, 0] > 100

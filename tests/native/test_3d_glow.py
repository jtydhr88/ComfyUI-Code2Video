
import numpy as np
import pytest

from tests.native import harness as Hn  # noqa: E402
from tests.native.scenes import media_dir, resolver_for  # noqa: E402
from tests.native.scenes_3d import files  # noqa: E402
from tests.native.scenes_3d_glow import SCENES  # noqa: E402

pytestmark = pytest.mark.native_only


@pytest.fixture(autouse=True)
def close_worker():
    yield
    from code2video.render.native.three_d.client import POOL3D
    POOL3D.stop()


@pytest.fixture(scope="module")
def media(tmp_path_factory):
    root = tmp_path_factory.mktemp("media")
    media_dir(root)
    files(root)
    return root


def session(c, media):
    from code2video.render import prepare
    from code2video.render.native import NativeSession
    from code2video.render.native.thread import call
    return call(NativeSession, prepare(c, resolver=resolver_for(media)), False, "auto")


@pytest.mark.parametrize("name", list(SCENES))
def test_matches_chrome(name, media):
    from code2video.render import render_frames
    sc = SCENES[name]
    refs = Hn.ref_frames(name)
    assert refs is not None, f"no Chrome references for {name} in tests/refs/chrome"
    times, ref = refs
    assert times == sc.times, "scene times changed: regenerate its references"
    imgs = render_frames(sc.build(media), times, backend="native", resolver=resolver_for(media)).images
    for t, img, r in zip(times, imgs, ref):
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


@pytest.mark.parametrize("name", ["i3_ember_field", "i3_ember_dof"])
def test_any_frame_renders_alone(name, media):
    from code2video.render.native.thread import call
    c = SCENES[name].build(media)
    s = session(c, media)
    picks = [0, 7, 23, 31, 46, 59]
    assert Hn.order_independent(lambda f: call(s.frame, f), picks,
                                lambda: (lambda f, s2=session(c, media): call(s2.frame, f))) == []
    played = [call(s.frame, f) for f in range(0, 47)]
    assert np.array_equal(played[46], call(session(c, media).frame, 46)), "frame 46 played to equals frame 46 alone"
    assert Hn.flicker(played) > 0.2, "the embers move from frame to frame"


def test_emitter_closed_form():
    from code2video.render.native.three_d.emitter import simulate
    from code2video.render.native.values import kind_defaults
    p = {**kind_defaults("object3d", "emitter"), "shape": "point", "rate": 100, "prewarm": 3, "lifetime": 2,
         "lifetime_var": 0, "velocity": [0, 1, 0], "spread": 0, "speed_var": 0, "size": 0.1, "size_end": 0.02, "size_var": 0,
         "color": "#ffffff", "color_end": "#ff0000", "intensity": 4, "fade_in": 0, "fade_out": 0}
    pos, diam, col = simulate(p, 2.0)
    age = pos[:, 1]
    assert len(pos) == 200 and age.min() >= 0 and age.max() < 2, "rate x lifetime alive, born at the point"
    assert np.allclose(diam, 0.1 - 0.08 * age / 2) and np.allclose(col[:, 1], 4 * (1 - age / 2))
    lift = simulate({**p, "gravity": [0, 0.5, 0]}, 2.0)[0][:, 1]
    assert np.allclose(lift, age + 0.25 * age * age), "buoyancy accelerates them upwards"
    dragged = simulate({**p, "drag": 1.0}, 2.0)[0][:, 1]
    assert np.allclose(dragged, 1 - np.exp(-age))
    swirl = simulate({**p, "turbulence": 0.3}, 2.0)[0]
    assert np.abs(swirl[:, [0, 2]]).max() > 0.05 and np.abs(swirl[:, [0, 2]][age < 0.01]).max() < 0.01
    flick = simulate({**p, "flicker": 1.0, "color_end": ""}, 2.0)[2][:, 0]
    assert flick.min() < 1 and flick.max() > 3, "each particle flickers at its own phase"
    fade = simulate({**p, "fade_in": 0.2, "fade_out": 0.4}, 2.0)[2][:, 0]
    assert fade[np.argmin(age)] < 0.1 and fade[np.argmax(age)] < 0.1 and fade.max() == pytest.approx(4)
    a, b = simulate(p, 1.234), simulate(p, 1.234)
    assert all(np.array_equal(x, y) for x, y in zip(a, b))
    a, b = simulate({**p, "time_offset": 7.5, "turbulence": 0.3}, 1.25), simulate({**p, "turbulence": 0.3}, 8.75)
    assert all(np.array_equal(x, y) for x, y in zip(a, b)), "time_offset shifts the emitter's clock"


def test_raycast_engine_warns(media):
    from code2video.render import render_frames
    c = SCENES["i3_ember_glow"].build(media)
    c["layers"][1]["params"]["engine"] = "raycast"
    r = render_frames(c, [0.0], backend="native", resolver=resolver_for(media))
    assert any("particle emitters and bloom are drawn by the pygfx engine" in w for w in r.warnings), r.warnings

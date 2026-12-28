import numpy as np
import pytest

from tests.native import harness as Hn
from tests.native.scenes import OWN_TESTS, SCENES, anim, comp, kf, media_dir, resolver_for, shape, text, tr

pytestmark = pytest.mark.native_only


@pytest.fixture(scope="module")
def media(tmp_path_factory):
    root = tmp_path_factory.mktemp("media")
    media_dir(root)
    return root


def session(name, media, transparent=False, raster="auto"):
    from code2video.render import prepare
    from code2video.render.native import NativeSession
    from code2video.render.native.thread import call
    prep = prepare(SCENES[name].build(media), resolver=resolver_for(media))
    return call(NativeSession, prep, transparent, raster)


def frames_of(s, ns):
    from code2video.render.native.thread import call
    return [call(s.frame, n) for n in ns]


@pytest.mark.parametrize("name", [n for n in SCENES if n not in OWN_TESTS])
def test_golden(name, media):
    sc = SCENES[name]
    if sc.cross_skip and Hn.golden_cross():
        pytest.skip(sc.cross_skip)
    s = session(name, media)
    ns = [min(round(t * s.fps), s.frames - 1) for t in sc.times]
    bad = []
    for n, img in zip(ns, frames_of(s, ns)):
        r = Hn.golden(name, n, img)
        if not r.ok:
            bad.append(f"f{n}: {r}")
    assert not bad, bad


@pytest.mark.parametrize("name", ["transform", "presets", "groups", "sequence_gl", "effects_basic", "media",
                                  "blends_extra", "text_perspective"])
def test_order_independent(name, media):
    from code2video.render.native.thread import call
    s = session(name, media)
    n = s.frames
    picks = sorted({0, n // 5, n // 3, n // 2, (2 * n) // 3, n - 1})
    bad = Hn.order_independent(lambda f: call(s.frame, f), picks,
                               lambda: (lambda f, s2=session(name, media): call(s2.frame, f)))
    assert bad == []


def test_hold_has_no_flicker_and_static_layer_stays(media):
    s = session("hold", media)
    hold = frames_of(s, range(31, 45))
    assert Hn.flicker(hold) == 0
    moving = frames_of(s, range(0, 30, 3))
    assert Hn.static_region_changes(moving, (40, 140, 280, 220)) == 0


def test_cpu_and_gpu_raster_agree(media):
    try:
        gpu = session("transform", media, raster="gpu")
    except RuntimeError as e:
        pytest.skip(f"no GPU raster here: {e}")
    cpu = session("transform", media, raster="cpu")
    for a, b in zip(frames_of(gpu, [0, 30]), frames_of(cpu, [0, 30])):
        assert Hn.compare(a, b, "geometry", size=None).metrics["mean"] < 1.0


def test_transparent_frames_are_straight_alpha():
    from code2video.render import render_range
    c = comp([shape([tr(x=0.5, y=0.5, opacity=0.5)], shape="rect", width=0.5, height=0.5, fill="#ffffff")],
             w=64, h=64, duration=0.2)
    img = render_range(c, [0], backend="native", transparent=True).images[0]
    assert img.shape == (64, 64, 4)
    assert tuple(img[32, 32, :3]) == (255, 255, 255) and img[32, 32, 3] in (127, 128)
    assert img[2, 2, 3] == 0


def test_render_video_native(tmp_path, media):
    import av
    from code2video.render import render_video
    r = render_video(SCENES["transform"].build(media), tmp_path / "n.mp4", backend="native")
    assert r.frames == 60 and r.capture.startswith("native") and r.chrome == "native"
    assert r.determinism["mismatches"] == []
    with av.open(str(tmp_path / "n.mp4")) as c:
        assert sum(1 for _ in c.decode(video=0)) == 60


@pytest.mark.chrome_only
def test_motion_blur_native_matches_chrome():
    from code2video.render import render_frames
    c = comp([shape([tr(y=0.5), anim("x", kf((0, 0.1, None), (1, 0.9, None)))], shape="rect", width=0.1,
                    height=0.3, fill="#ffffff")], duration=1.0)
    c["canvas"]["motion_blur"] = {"samples": 4}
    nat = render_frames(c, [0.5], backend="native").images[0]
    chrome = render_frames(c, [0.5], backend="chrome").images[0]
    edge = nat[180, :, 0]
    assert ((edge > 20) & (edge < 235)).sum() > 10, "no blurred edge"
    Hn.assert_close(nat, chrome, "geometry", where="motion blur")


@pytest.mark.parametrize("raster", ["auto", "cpu"])
def test_layer_motion_blur_keeps_flat_colours_at_any_sample_count(raster):
    from code2video.render import render_frames
    for samples in (8, 12, 24, 48, 64):
        c = comp([shape([tr(motion_blur=True), anim("rotation", kf((0, 0, None), (0.2, 20, None)))], shape="rect", width=0.5,
                        height=0.5, fill="#ecc44b")], w=320, h=180, duration=0.2)
        c["canvas"]["motion_blur"] = {"samples": samples, "shutter": 360, "phase": 0}
        px = render_frames(c, [0.1], backend="native", raster=raster).images[0][90, 160]
        assert np.abs(px.astype(int) - (236, 196, 75)).max() <= 1, (samples, px)


def test_a_package_that_does_not_load_says_why(monkeypatch):
    import builtins

    from code2video.render import native
    real = builtins.__import__
    monkeypatch.setattr("importlib.import_module", lambda n: (_ for _ in ()).throw(ImportError("libGL.so.1: cannot open"))
                        if n == "skia" else real(n))
    assert native.missing() == ["skia-python (it is installed but does not load: libGL.so.1: cannot open)"]
    assert "apt install libgl1 libegl1 libexpat1" in native.install_help(native.missing())
    assert "pip install -r requirements.txt" in native.install_help(["regex"])


def test_explicit_native_refuses_uncovered_layers():
    from code2video.render import render_frames
    from code2video.render.native import NotCovered
    c = comp([{"v": 1, "kind": "code", "name": "Total", "params": {"code": "new THREE.Scene()"}},
              text("ok")], w=64, h=64, duration=0.2)
    with pytest.raises(NotCovered) as e:
        render_frames(c, [0], backend="native")
    assert "layers[0] (code 'Total')" in str(e.value) and "code that uses three.js" in str(e.value)


def test_auto_is_native_first_and_falls_back_to_chrome(monkeypatch):
    from code2video.render.backend import choose
    monkeypatch.setattr("code2video.render.backend.chrome_available", lambda: True)
    c = comp([{"v": 1, "kind": "code", "params": {"code": "new THREE.Scene()"}}], w=64, h=64, duration=0.2)
    w = []
    assert choose("auto", c, w) == "chrome" and "rendered with Chrome" in w[0]
    assert choose("auto", comp([text("x")], w=64, h=64), []) == "native"
    assert choose("chrome", comp([text("x")], w=64, h=64), []) == "chrome"
    assert choose("native", comp([text("x")], w=64, h=64), []) == "native"


def test_check_determinism_native(media):
    from code2video.render import check_determinism
    rep = check_determinism(SCENES["groups"].build(media), backend="native", resolver=resolver_for(media))
    assert rep["mismatches"] == [] and rep["noise"] == []


def test_render_thread_is_one_thread():
    import threading
    from code2video.render.native import thread
    names = {thread.call(lambda: threading.current_thread().name) for _ in range(3)}
    assert len(names) == 1 and next(iter(names)).startswith("c2v-render")


def test_shader_blend_matches_core_formula():
    from code2video.render import render_frames
    c = comp([{"v": 1, "kind": "background", "params": {"fill": "#bfbfbf"}},
              shape([tr(blend="linear-burn")], shape="rect", width=1, height=1, fill="#808080")],
             w=32, h=32, duration=0.2)
    px = render_frames(c, [0], backend="native").images[0][16, 16]
    assert np.abs(px.astype(int) - round(255 * (191 / 255 + 128 / 255 - 1))).max() <= 1, px


EXIT_SCRIPT = """
import sys
from code2video.render import prepare, render_frames
from code2video.render.native import session as S
from code2video.render.native.thread import call
from tests.native.scenes import comp, shape, text, tr
c = comp([shape([tr(x=0.5, y=0.5)], shape="rect", width=0.5, height=0.5, fill="#ff0000"),
          text("Hello", [tr(x=0.5, y=0.3)], font="Inter", size=0.1)], w=320, h=180, duration=0.5)
if sys.argv[1] == "error":
    draw = S.NativeSession.draw
    def bad(self, *at):
        draw(self, *at)
        raise RuntimeError("boom")
    S.NativeSession.draw = bad
    render_frames(c, [0.1], backend="native", raster="gpu")
s = call(S.NativeSession, prepare(c), False, "gpu")
call(s.frame, 3)
print("left open")
"""


@pytest.mark.parametrize("case", ["open", "error"])
def test_script_exits_with_gpu_surfaces_alive(case):
    import subprocess
    import sys
    from pathlib import Path
    try:
        from code2video.render.native.surfaces import gpu_context
        from code2video.render.native.thread import call
        call(gpu_context)
    except RuntimeError as e:
        pytest.skip(f"no GPU raster here: {e}")
    root = Path(__file__).resolve().parents[2]
    r = subprocess.run([sys.executable, "-c", EXIT_SCRIPT, case], cwd=root, capture_output=True, text=True, timeout=20)
    assert r.returncode == (1 if case == "error" else 0), r.stderr[-2000:]
    assert ("boom" in r.stderr) if case == "error" else ("left open" in r.stdout)


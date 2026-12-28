import asyncio
import json
import tempfile
import threading
import time
from pathlib import Path

import av
import numpy as np
import psutil
import pytest

from tests.avcheck import beep_times, flash_comp, flash_times, probe, write_beeps
from tests.compositions import demo
from code2video.media import decoded, probe_video
from code2video.render import (DeterminismError, Session, check_determinism, render_frames, render_range, render_video)
from code2video.render.encode import VideoWriter
from code2video.render.page import RUNTIME_DIR, Page, PageError
from code2video.render.renderer import edge_noise
from code2video.schema import ValidationError
from code2video.schema.build import append, audio_track, composition, layer
from tests import conftest

FPS = 30


def test_render_clip(tmp_path):
    out = tmp_path / "clip.mp4"
    seen = []
    r = render_video(demo(320, 180, FPS, 1.0), out, progress=lambda i, n: seen.append((i, n)))
    p = probe(out)
    assert r.frames == 30 and seen[-1] == (30, 30)
    assert p["video"]["codec"] == "h264" and p["video"]["pix_fmt"] == "yuv420p"
    assert (p["video"]["width"], p["video"]["height"]) == (320, 180)
    assert p["video"]["frames"] == 30
    assert abs(p["video"]["fps"] - 30) < 1e-6
    assert p["faststart"]
    assert "audio" not in p
    assert r.page_errors == [] and r.blocked_urls == []
    assert r.determinism["mismatches"] == []


@pytest.mark.parametrize("audio_len,beeps,rate,channels", [(3.0, [0.5, 1.5, 2.5], 44100, 1),
                                                           (1.2, [0.5], 22050, 2)])
def test_audio_mux(tmp_path, resolver, audio_len, beeps, rate, channels):
    video_len = 2.0
    write_beeps(resolver.roots["input"] / "a.wav", audio_len, beeps, rate=rate, channels=channels)
    out = tmp_path / "av.mp4"
    comp = flash_comp(video_len, [t for t in beeps if t < video_len])
    render_video({**comp, "audio": [audio_track("input:a.wav")]}, out, resolver=resolver)
    p = probe(out)
    assert p["audio"]["codec"] == "aac" and p["audio"]["rate"] == 48000 and p["audio"]["channels"] == 2
    assert abs(p["audio"]["duration"] - video_len) <= 1 / FPS
    flashes = flash_times(out)
    sounds, decoded = beep_times(out)
    assert len(flashes) == len([t for t in beeps if t < video_len]) == len(sounds)
    for f, s in zip(flashes, sounds):
        assert abs(f - s) < 1 / FPS, (flashes, sounds)
    assert abs(decoded - video_len) <= 1 / FPS


def test_audio_track_mixed(tmp_path, resolver):
    wav = resolver.roots["input"] / "beeps.wav"
    write_beeps(wav, 1.0, [0.2], rate=44100)
    comp = flash_comp(2.0, [0.7, 1.2])
    comp["audio"] = [audio_track("input:beeps.wav", start=0.5), audio_track("input:beeps.wav", start=1.0,
                                                                              volume=0.9)]
    out = tmp_path / "mix.mp4"
    r = render_video(comp, out, resolver=resolver)
    assert r.audio
    flashes = flash_times(out)
    sounds, decoded = beep_times(out)
    assert [round(t, 2) for t in flashes] == [0.7, 1.2]
    assert len(sounds) == 2 and all(abs(f - s) < 1 / FPS for f, s in zip(flashes, sounds)), sounds
    assert abs(decoded - 2.0) <= 1 / FPS


def test_request_blocking():
    async def go():
        async with Session(demo(320, 180, FPS, 0.5)) as s:
            csp = await s.page.evaluate(
                "fetch('https://example.com/a.js').then(() => 'loaded', () => 'blocked')")
            assert csp == "blocked" and s.page.blocked == []
            await s.page.send("Page.setBypassCSP", {"enabled": True})
            await s.page.open(320, 180)
            r = await s.page.evaluate("""Promise.all([
                fetch('https://example.com/x.js').then(() => 'loaded', () => 'blocked'),
                fetch('http://127.0.0.1:8188/').then(() => 'loaded', () => 'blocked'),
                fetch('https://c2v.invalid/runtime/..%2f..%2fLICENSE').then(() => 'loaded', () => 'blocked'),
                fetch('https://c2v.invalid/elsewhere/a.txt').then(() => 'loaded', () => 'blocked'),
                fetch('runtime.css').then(r => r.ok ? 'loaded' : 'bad', () => 'blocked'),
            ])""")
            return r, list(s.page.blocked)
    r, blocked = asyncio.run(go())
    assert r == ["blocked", "blocked", "blocked", "blocked", "loaded"]
    assert "https://example.com/x.js" in blocked
    assert any(u.startswith("http://127.0.0.1:8188") for u in blocked)
    assert any("LICENSE" in u for u in blocked)


RANDOM = """c2v.registerLayer('rnd', {update(el, p, ctx) {
  el.style.width = '20px'; el.style.height = '20px'; el.style.background = '#fff';
  el.style.marginLeft = Math.random() * 200 + 'px'; el.style.marginTop = Math.random() * 100 + 'px';
}});"""
LEAKY = """c2v.registerLayer('leaky', {update(el, p, ctx) {
  window.__n = (window.__n || 0) + 1; el.textContent = 'n' + window.__n; el.style.color = '#fff'; el.style.fontSize = '40px';
}});"""


HAIRLINE = """c2v.registerLayer('hair', {update(el) {
  window.__n = (window.__n || 0) + 1;
  el.innerHTML = `<div style="position:absolute;left:${window.__n * 7 - 100}px;top:-50px;width:1px;height:90px;background:#fff"></div>`;
}});"""


def _with(kind):
    comp = demo(320, 180, FPS, 1.0)
    comp["layers"].append({"v": 1, "kind": kind, "params": {}, "chain": []})
    return comp


def test_determinism_ok_with_seeded_random(page_script):
    page_script(RANDOM)
    rep = check_determinism(_with("rnd"), validate=False, backend="chrome")
    assert rep["mismatches"] == [] and len(rep["frames"]) >= 4


def test_determinism_catches_stateful_layer(page_script):
    page_script(LEAKY)
    comp = _with("leaky")

    async def go():
        async with Session(comp) as s:
            return await s.check_determinism()
    rep = asyncio.run(go())
    assert rep["mismatches"]
    assert rep["layers"] == [len(comp["layers"]) - 1]


def test_render_video_refuses_nondeterministic(tmp_path, page_script):
    page_script(LEAKY)
    comp = _with("leaky")
    with pytest.raises(DeterminismError) as e:
        render_video(comp, tmp_path / "bad.mp4", validate=False, backend="chrome")
    assert e.value.report["layers"] == [len(comp["layers"]) - 1]
    assert not (tmp_path / "bad.mp4").exists()


def test_page_errors_collected(page_script):
    page_script("console.error('boom from console'); setTimeout(() => { throw new Error('uncaught boom'); }, 0);")

    async def go():
        async with Session(demo(160, 90, FPS, 0.5)) as s:
            await s.frame(0)
            await asyncio.sleep(0.2)
            return list(s.page.errors)
    errs = asyncio.run(go())
    texts = " ".join(e["text"] or "" for e in errs)
    assert "boom from console" in texts and "uncaught boom" in texts


def test_render_frames_and_contact_sheet():
    r = render_frames(demo(320, 180, FPS, 2.0), [0, 0.5, 1.0, 1.99, 5.0])
    assert r.frames == [0, 15, 30, 59, 59]
    assert all(i.shape == (180, 320, 3) for i in r.images)
    assert r.contact_sheet.ndim == 3 and r.contact_sheet.shape[1] > 384
    assert (r.images[0] != r.images[2]).any()
    assert r.page_errors == []


def test_transparent_frames():
    comp = demo(320, 180, FPS, 1.0, background=False)
    r = render_frames(comp, [0.5], transparent=True)
    a = r.images[0][..., 3]
    assert a[0, 0] == 0 and a.max() == 255


def test_unknown_kind_is_a_validation_error():
    comp = demo(160, 90, FPS, 0.5)
    comp["layers"].append({"v": 1, "kind": "nope", "params": {}, "chain": []})
    with pytest.raises(ValidationError, match="unknown layer kind 'nope'"):
        render_frames(comp, [0])


@pytest.mark.neutral
def test_profile_of_a_reused_pid_is_not_a_leftover(tmp_path, monkeypatch):
    folder = tmp_path / "c2v-chrome-4242-old"
    folder.mkdir()
    with monkeypatch.context() as m:
        m.setattr(tempfile, "tempdir", str(tmp_path))
        m.setattr(conftest, "_family", lambda: {4242: time.time() + 60})
        assert conftest.leftover_profiles() == []
        m.setattr(conftest, "_family", lambda: {4242: time.time() - 60})
        assert conftest.leftover_profiles() == [folder]


def test_cleanup_after_page_error():
    comp = demo(160, 90, FPS, 0.5)
    comp["layers"].append({"v": 1, "kind": "nope", "params": {}, "chain": []})
    with pytest.raises(PageError, match="unknown layer kind"):
        render_frames(comp, [0], validate=False)


@pytest.mark.neutral
def test_a_new_chrome_profile_keeps_chrome_from_trying_a_windows_logon(monkeypatch):
    from code2video.render import chrome as chrome_mod
    seen = []

    def popen(args, **kw):
        profile = next(a.split("=", 1)[1] for a in args if a.startswith("--user-data-dir="))
        seen.append(json.loads((Path(profile) / "Local State").read_text(encoding="utf-8"))["password_manager"])
        raise OSError("not started")
    monkeypatch.setattr(chrome_mod, "find_chrome", lambda: "chrome")
    monkeypatch.setattr(chrome_mod.subprocess, "Popen", popen)
    c = chrome_mod.Chrome()
    try:
        with pytest.raises(OSError, match="not started"):
            asyncio.run(c.start())
    finally:
        c.kill()
        c.cleanup()
    assert seen == [{"os_password_blank": False, "os_password_last_changed": str(2 ** 62)}]


def test_chrome_keeps_out_of_the_keyring():
    async def go():
        async with Session(demo(160, 90, FPS, 0.5)) as s:
            return psutil.Process(s.page.chrome.proc.pid).cmdline()
    assert {"--password-store=basic", "--use-mock-keychain"} <= set(asyncio.run(go()))


CANVASES = {
    "2d": {"kind": "code", "params": {"code": "function renderAt(t) { const g = stage.getContext('2d'); g.fillStyle = '#00c800'; g.fillRect(0, 0, stage.width, stage.height); }"}},
    "webgl": {"kind": "shader", "params": {"width": 1, "height": 1, "code": "void mainImage(out vec4 f, in vec2 p) { f = vec4(0.0, 200.0 / 255.0, 0.0, 1.0); }"}},
    "effect": {"kind": "background", "params": {"fill": "#00c800"}, "chain": [{"v": 1, "kind": "effect", "params": {"name": "pixelate"}}]},
}


@pytest.mark.parametrize("name", CANVASES)
def test_canvases_reach_the_picture(name):
    comp = composition([{"v": 1, "chain": [], **CANVASES[name]}], width=160, height=90, duration=0.5)
    img = render_frames(comp, [0], backend="chrome").images[0][..., :3].astype(int)
    assert np.abs(img - [0, 200, 0]).max() <= 3, img[45, 80]


def test_a_chrome_that_shows_canvases_blank_stops_the_render(tmp_path, monkeypatch):
    page = (RUNTIME_DIR / "index.html").read_text("utf-8").replace("</head>", "<style>canvas { visibility: hidden }</style></head>")
    (tmp_path / "index.html").write_text(page, "utf-8")
    monkeypatch.setattr("code2video.render.page._shows_canvases", set())
    inside = Page._resolve
    monkeypatch.setattr(Page, "_resolve", lambda self, url: tmp_path / "index.html" if url.endswith("/runtime/index.html") else inside(self, url))
    with pytest.raises(PageError, match="Chrome shows its canvases blank"):
        render_frames(demo(160, 90, FPS, 0.5), [0], backend="chrome")


def test_cancel_stops_the_frames_and_chrome(monkeypatch):
    begun = time.monotonic()

    def cancel():
        if time.monotonic() - begun > 2:
            raise InterruptedError("cancelled")
    monkeypatch.setattr("code2video.render.renderer._interrupted", cancel)
    with pytest.raises(InterruptedError):
        render_frames(demo(1280, 720, FPS, 60), [t / 30 for t in range(1800)])


def test_odd_size_refused(tmp_path):
    with pytest.raises(ValueError, match="even"):
        render_video(demo(161, 90, FPS, 0.5), tmp_path / "odd.mp4")


def _row_bands(path):
    with av.open(str(path)) as c:
        f = list(c.decode(video=0))[2].reformat(format="rgb24", src_colorspace="ITU709", src_color_range="MPEG")
    rows = np.rint(f.to_ndarray().astype(np.float32).mean(axis=1)).astype(int)
    edges = np.flatnonzero((np.diff(rows, axis=0) != 0).any(axis=1))
    return int(np.diff(np.concatenate([[-1], edges, [len(rows) - 1]])).max()), rows


def test_dither_removes_gradient_banding(tmp_path):
    t = np.linspace(0, 1, 960, dtype=np.float32)[:, None, None]
    rgb = np.rint(np.array([231, 179, 189], np.float32) * (1 - t) + np.array([143, 207, 192], np.float32) * t)
    rgb = np.ascontiguousarray(np.broadcast_to(rgb, (960, 512, 3)).astype(np.uint8))
    bands = {}
    for name, kw in {"plain": {}, "dither": {"crf": 12, "dither": True}}.items():
        w = VideoWriter(tmp_path / f"{name}.mp4", 512, 960, 24, **kw)
        for _ in range(5):
            w.write(rgb)
        w.close()
        bands[name] = _row_bands(tmp_path / f"{name}.mp4")
    assert bands["plain"][0] >= 25 and bands["dither"][0] <= 16, (bands["plain"][0], bands["dither"][0])
    assert np.abs(bands["dither"][1] - rgb.mean(axis=1)).max() <= 2


def test_one_render_at_a_time(monkeypatch):
    from code2video.render import chrome as chrome_mod
    peak, live, lock = [0], [0], threading.Lock()
    orig_start, orig_kill = chrome_mod.Chrome.start, chrome_mod.Chrome.kill

    async def start(self, *a, **k):
        with lock:
            live[0] += 1
            peak[0] = max(peak[0], live[0])
        return await orig_start(self, *a, **k)

    def kill(self):
        orig_kill(self)
        with lock:
            live[0] -= 1

    monkeypatch.setattr(chrome_mod.Chrome, "start", start)
    monkeypatch.setattr(chrome_mod.Chrome, "kill", kill)
    errors = []

    def job():
        try:
            render_frames(demo(160, 90, FPS, 0.5), [0, 0.2])
        except Exception as e:
            errors.append(e)
    ts = [threading.Thread(target=job) for _ in range(3)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert errors == [] and peak[0] == 1


@pytest.mark.neutral
def test_edge_noise_is_thin_and_state_is_not():
    a = np.full((200, 300, 3), 90, np.uint8)

    def changed(*cuts):
        b = a.copy()
        for ys, xs, by in cuts:
            b[ys, xs] += by
        return b
    all_ = slice(None)
    assert edge_noise(a, a)
    assert edge_noise(a, changed((slice(0, 200, 8), all_, 1), (all_, slice(0, 300, 8), 1)))
    assert edge_noise(a, changed((120, 40, 43)))
    assert not edge_noise(a, changed((slice(50, 90), slice(50, 90), 1)))
    assert not edge_noise(a, changed((all_, 40, 43)))
    assert not edge_noise(a, changed((120, slice(40, 42), 43)))


def test_state_in_a_hairline_is_refused(page_script):
    page_script(HAIRLINE)
    comp = _with("hair")
    rep = check_determinism(comp, validate=False, backend="chrome")
    assert len(rep["mismatches"]) >= 4 and rep["layers"] == [len(comp["layers"]) - 1]


def test_a_transparent_render_lays_over_any_colour(tmp_path):
    comp = composition([append(layer("text", {"text": "Ada", "size": 0.4, "color": "#ff2020", "weight": 300}), "transform", {"x": 0.5, "y": 0.5})],
                       width=640, height=360, fps=FPS, duration=0.2)
    r = render_video(comp, tmp_path / "over.webm", transparent=True)
    assert probe_video(r.path)["alpha"]
    with av.open(r.path) as c:
        frame = list(decoded(c, c.streams.video[0]))[3]
    got = frame.reformat(format="rgba", src_colorspace="ITU709", src_color_range="MPEG").to_ndarray().astype(np.float32)
    want = render_range(comp, [3]).images[0].astype(np.float32)
    edge = (want[..., 3] > 0) & (want[..., 3] < 255)
    assert edge.any() and want[0, 0, 3] == got[0, 0, 3] == 0
    for below in (0, 255):
        over = [x[..., :3] * x[..., 3:] / 255 + below * (1 - x[..., 3:] / 255) for x in (got, want)]
        assert np.percentile(np.abs(over[0] - over[1])[edge], 99) < 16

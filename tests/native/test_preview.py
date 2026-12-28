from __future__ import annotations

import asyncio
import concurrent.futures as cf
import io
import json
import math
import struct
import threading
import time
import wave

import numpy as np
import pytest
from PIL import Image

from code2video.schema.build import composition, layer
from tests.native.preview_client import comfy, describe, example, jreq, png, req  # noqa: F401

pytestmark = [pytest.mark.native_only, pytest.mark.api]


def test_a_small_preview_keeps_an_unscaled_precomp_in_place():
    from code2video.preview import engine as E
    inner = composition([layer("shape", {"shape": "rect", "width": 0.5, "height": 0.5, "fill": "#ffffff"})], width=1280,
                        height=720, duration=1)
    c = E.register(composition([layer("precomp", {"composition": inner, "fit": "none"})], width=1280, height=720,
                               duration=1))

    def lit(w, h):
        img = asyncio.run(E.frame_array(c, E.Spec(0, w, h, "png", 80, False, None, False)))
        return (img[..., :3].mean(-1) > 128).mean()
    assert lit(320, 180) == pytest.approx(lit(1280, 720), abs=0.01) == pytest.approx(0.25, abs=0.01)


SIZED_IN_PIXELS = {
    "image": layer("image", {"src": "input:p.png", "fit": "none"}),
    "video": layer("video", {"src": "input:v.mp4", "fit": "none"}),
    "video larger than the preview": layer("video", {"src": "input:big.mp4", "fit": "none"}),
    "route": layer("route", {"map": "input:p.png", "fit": "none", "points": [[-90, 0], [90, 0]], "draw_duration": 0,
                             "bounds": [-180, -90, 180, 90]}),
    "code": layer("code", {"code": "const c = document.getElementById('stage'), g = c.getContext('2d');"
                                   "function renderAt(t) { g.fillStyle = '#fff'; g.fillRect(300, 200, 300, 150); }"}),
    "shader": layer("shader", {"code": "void mainImage(out vec4 c, in vec2 p) { c = vec4(vec3(mod(floor(p.x / 160.0), 2.0)), 1.0); }"}),
    "image in a device": layer("device", {"device": "window"}, children=[layer("image", {"src": "input:p.png", "fit": "none"})]),
}


@pytest.mark.parametrize("name", SIZED_IN_PIXELS)
def test_a_small_preview_scales_what_is_sized_in_pixels(name, resolver, monkeypatch):
    from code2video.preview import engine as E
    from code2video.render.native import thread
    from tests.media_fixtures import make_video
    monkeypatch.setattr(E, "MediaResolver", lambda **kw: resolver)
    folder = resolver.roots["input"]
    Image.new("RGB", (400, 300), "white").save(folder / "p.png")
    make_video(folder / "v.mp4", w=400, h=300, seconds=0.5)
    make_video(folder / "big.mp4", w=1000, h=600, seconds=0.2)
    c = E.register(composition([layer("background", {"fill": "#000000"}), SIZED_IN_PIXELS[name]], width=1280, height=720,
                               duration=0.1))

    def shot(w, h):
        return Image.fromarray(asyncio.run(E.frame_array(c, E.Spec(0, w, h, "png", 80, False, None, False)))[..., :3])
    small, full = shot(640, 360), shot(1280, 720).resize((640, 360), Image.Resampling.BOX)
    thread.call(E.close_idle, math.inf)
    d = np.abs(np.asarray(small, np.int16) - np.asarray(full, np.int16)).max(-1)
    assert np.asarray(full).max() > 100 and (d > 60).mean() < 0.005


@pytest.mark.parametrize("code", [
    "void mainImage(out vec4 c, in vec2 p) {\n  c = vec4(p / iResolution.xy, mod(floor(p.x / 160.0), 2.0), 1.0);\n}",
    "#version 300 es\nprecision highp float;\nuniform vec2 u_resolution;\nout vec4 fragColor0;\nvoid main() {\n"
    "  vec2 p = gl_FragCoord.xy; fragColor0 = vec4(p / u_resolution, mod(floor(p.x / 160.0), 2.0), 1.0);\n}"])
def test_a_small_preview_draws_a_shader_at_its_own_size_with_canvas_coordinates(code):
    from code2video.preview import engine as E
    from code2video.render.native import thread
    from code2video.render.native.gl.context import context

    def shot(code, w, h):
        c = E.register(composition([layer("shader", {"code": code})], width=1280, height=720, duration=0.1))
        img = asyncio.run(E.frame_array(c, E.Spec(0, w, h, "png", 80, False, None, False)))[..., :3]
        return img.astype(int), thread.call(lambda: context().tsize["shader"])
    (small, drawn), (full, _) = shot(code, 640, 360), shot(code, 1280, 720)
    scaled = full.reshape(360, 2, 640, 2, 3).mean((1, 3))
    assert drawn == (640, 360) and np.abs(small - scaled).max() <= 1.5
    line = code[:code.index("160.0")].count("\n") + 1
    with pytest.raises(Exception, match=f"line {line}: .*oops"):
        shot(code.replace("160.0", "oops"), 640, 360)
    thread.call(E.close_idle, math.inf)


def _roundtrip(img: np.ndarray) -> np.ndarray:
    f = img.astype(np.float32) / np.float32(255.0)
    return np.clip(np.float32(255.0) * f, 0, 255).astype(np.uint8)


@pytest.mark.parametrize("name,times", [("title_intro", [3.0, 0.0, 1.5]), ("effects_stack", [2.0, 0.5]),
                                        ("media_mix", [1.0, 2.5, 0.0]), ("3d_primitive", [1.0, 0.0])])
def test_frames_equal_render_frames(comfy, tmp_path, name, times):
    from tests.native.api_frames import frames_via_prompt, prompt_with_frames
    d = describe(comfy, prompt_with_frames(name, times, "native")[0])
    ref = frames_via_prompt(comfy, name, times, "native", tmp_path)
    for t, r in zip(times, ref):
        st, h, data = req(comfy, "GET", f"/code2video/preview/{d['id']}/frame?t={t}&scale=1&fmt=png")
        assert st == 200, data[:300]
        img = png(data)[..., :3]
        assert img.shape == r.shape
        diff = np.abs(_roundtrip(img).astype(np.int16) - r.astype(np.int16))
        assert diff.max() == 0, f"{name} t={t}: {int((diff > 0).sum())} px differ, max {diff.max()}"


def test_frame_formats_caching_and_solo(comfy):
    d = describe(comfy, example("title_intro"))
    base = f"/code2video/preview/{d['id']}/frame"
    st, h, data = req(comfy, "GET", base + "?f=30&max_side=640")
    assert st == 200 and h["Content-Type"] == "image/jpeg" and h["X-C2V-Frame"] == "30"
    assert Image.open(io.BytesIO(data)).size == (640, 360)
    assert "immutable" in h["Cache-Control"]
    st, h2, _ = req(comfy, "GET", base + "?f=30&max_side=640", headers={"If-None-Match": h["ETag"]})
    assert st == 304
    st, h, data = req(comfy, "GET", base + "?t=1&w=320&fmt=webp&q=60")
    assert st == 200 and h["Content-Type"] == "image/webp" and Image.open(io.BytesIO(data)).size == (320, 180)
    st, h, data = req(comfy, "GET", base + "?f=60&max_side=640&fmt=png&alpha=1&solo=4")
    a = png(data)
    assert a.shape[2] == 4 and (a[..., 3] == 0).mean() > 0.5 and (a[..., 3] == 255).any()
    st, h, data = req(comfy, "GET", base + "?f=100000&h=90")
    assert st == 200 and h["X-C2V-Frame"] == str(d["frames"] - 1)
    full = png(req(comfy, "GET", base + "?f=45&scale=1&fmt=png")[2])
    small = png(req(comfy, "GET", base + "?f=45&max_side=640&fmt=png")[2])
    down = np.asarray(Image.fromarray(full).resize((640, 360), Image.BILINEAR)).astype(np.int16)
    assert np.abs(down - small.astype(np.int16)).mean() < 6, "a smaller preview is the same picture"


def test_inline_frame_route(comfy):
    comp = describe(comfy, example("title_intro"))["composition"]
    st, h, data = req(comfy, "POST", "/code2video/preview/frame", {"composition": comp, "t": 2, "max_side": 320})
    assert st == 200 and h["Cache-Control"] == "no-store" and Image.open(io.BytesIO(data)).size == (320, 180)


@pytest.mark.parametrize("query,status,code", [
    ("f=0&fmt=gif", 400, "bad_format"), ("f=0&alpha=1", 400, "bad_format"), ("f=0&solo=1/2", 400, "bad_solo"),
    ("f=0&solo=99", 400, "bad_solo"), ("f=0&scale=0", 400, "bad_size"), ("f=x", 400, "bad_param"),
    ("f=0&q=0", 400, "bad_quality")])
def test_bad_frame_requests(comfy, query, status, code):
    d = describe(comfy, example("title_intro"))
    st, out = jreq(comfy, "GET", f"/code2video/preview/{d['id']}/frame?{query}")
    assert (st, out["error"]) == (status, code), out


def _comp(**canvas) -> dict:
    from code2video.schema.build import composition, layer
    return composition([layer("background", {"fill": "#224"})], **{"width": 320, "height": 180, "fps": 30,
                                                                     "duration": 1.0, **canvas})


def test_limits_and_media_safety(comfy):
    from code2video.schema.build import composition, layer
    st, out = jreq(comfy, "GET", "/code2video/preview/0123456789abcdef01234567/frame?f=0")
    assert (st, out["error"]) == (404, "unknown_composition")
    for src in ("input:../../outside.png", "file:C:/Windows/win.ini", "input:c2v_test_image.png/../../x.png"):
        bad = composition([layer("image", {"src": src})], width=320, height=180, fps=30, duration=1.0)
        st, out = jreq(comfy, "POST", "/code2video/preview/session", {"composition": bad})
        assert (st, out["error"]) == (422, "invalid"), (src, out)
    st, out = jreq(comfy, "POST", "/code2video/preview/session", {"composition": _comp(duration=4000.0)})
    assert st == 200 and out["frames"] == 120000
    st, out = jreq(comfy, "POST", "/code2video/preview/session", {"composition": _comp(width=9000, height=180)})
    assert st in (413, 422) and out["error"] in ("too_large", "invalid")
    st, h, body = req(comfy, "POST", "/code2video/preview/session", b"{not json")
    assert st == 400 and json.loads(body)["error"] == "bad_json"
    st, out = jreq(comfy, "POST", "/code2video/preview/session", {"composition": {"kind": "layer"}})
    assert (st, out["error"]) == (400, "bad_composition")


def test_kind_the_native_backend_does_not_draw(comfy):
    d = describe(comfy, example("code_layer"))
    assert not d["native"]["covered"] and "layers[" in d["native"]["message"]
    st, out = jreq(comfy, "GET", f"/code2video/preview/{d['id']}/frame?t=1&max_side=320")
    assert (st, out["error"]) == (422, "not_covered") and out["layers"] and "code" in out["message"]
    from code2video.render.chrome import find_chrome
    try:
        find_chrome()
    except Exception:
        pytest.skip("no Chrome here for the fallback")
    st, h, data = req(comfy, "GET", f"/code2video/preview/{d['id']}/frame?t=1&max_side=320&fallback=chrome")
    assert st == 200 and h["Cache-Control"] == "no-store"
    assert Image.open(io.BytesIO(data)).size == (320, 180)


def _ws(srv):
    import aiohttp
    return aiohttp.ClientSession(), srv.url + "/code2video/preview/ws"


def _unpack(b: bytes):
    n = struct.unpack(">I", b[:4])[0]
    return json.loads(b[4:4 + n]), b[4 + n:]


def test_ws_scrub_latest_wins(comfy):
    import asyncio

    import aiohttp
    d = describe(comfy, example("effects_stack"))

    async def run():
        async with aiohttp.ClientSession() as s, s.ws_connect(comfy.url + "/code2video/preview/ws") as ws:
            for i in range(40):
                await ws.send_str(json.dumps({"op": "seek", "id": d["id"], "f": i, "scale": 1, "q": 77, "seq": i}))
            got = []
            while not got or got[-1][0] != 39:
                m = await ws.receive(timeout=30)
                assert m.type == aiohttp.WSMsgType.BINARY, m.data
                h, data = _unpack(m.data)
                got.append((h["seq"], h["f"]))
            return got
    got = asyncio.run(run())
    assert len(got) < 40 and got[-1] == (39, 39), got
    assert [g[0] for g in got] == sorted(g[0] for g in got)


def test_http_channel_supersedes(comfy):
    d = describe(comfy, example("effects_stack"))
    url = f"/code2video/preview/{d['id']}/frame?scale=1&q=71&channel=t1&f="
    with cf.ThreadPoolExecutor(24) as ex:
        res = list(ex.map(lambda i: req(comfy, "GET", url + str(i))[0], range(24)))
    assert set(res) <= {200, 409} and res.count(200) >= 1
    print("http channel: 200 x", res.count(200), ", 409 x", res.count(409))


def test_ws_play(comfy):
    import asyncio

    import aiohttp
    d = describe(comfy, example("title_intro"))
    assert req(comfy, "GET", f"/code2video/preview/{d['id']}/frame?f=30&max_side=480")[0] == 200

    async def run():
        async with aiohttp.ClientSession() as s, s.ws_connect(comfy.url + "/code2video/preview/ws") as ws:
            await ws.send_str(json.dumps({"op": "play", "id": d["id"], "from": 1.0, "to": 2.0, "max_side": 480,
                                          "seq": 7, "ahead": 0.2}))
            frames, t0 = [], time.perf_counter()
            while True:
                m = await ws.receive(timeout=30)
                if m.type == aiohttp.WSMsgType.TEXT:
                    return frames, json.loads(m.data), time.perf_counter() - t0
                h, data = _unpack(m.data)
                assert Image.open(io.BytesIO(data)).size == (480, 270)
                frames.append(h["f"])
                await ws.send_str(json.dumps({"op": "ack", "seq": 7}))
    frames, end, wall = asyncio.run(run())
    assert end["type"] == "ended" and frames == sorted(frames) and frames[0] == 30 and 50 <= frames[-1] <= 60
    assert len(frames) + end["dropped"] >= 31 and 0.6 < wall < 3.0, (len(frames), end, wall)


def test_audio_is_the_render_mix(comfy):
    from code2video.media import MediaResolver
    from code2video.render.audio import RATE, mix
    from code2video.render.prepare import prepare
    d = describe(comfy, example("audio_track"))
    assert d["audio"]
    st, h, data = req(comfy, "GET", f"/code2video/preview/{d['id']}/audio")
    assert st == 200 and h["Content-Type"] == "audio/wav"
    with wave.open(io.BytesIO(data)) as w:
        assert (w.getnchannels(), w.getframerate()) == (2, RATE)
        got = np.frombuffer(w.readframes(w.getnframes()), "<i2").reshape(-1, 2).T
    base = comfy.base
    r = MediaResolver({"input": base / "input", "output": base / "output", "temp": base / "temp" / "temp"})
    prep = prepare(d["composition"], resolver=r, check=False)
    ref, _ = mix(prep.audio, d["frames"] / d["fps"])
    want = (np.clip(ref, -1, 1) * 32767).astype("<i2")
    assert got.shape == want.shape and np.array_equal(got, want)
    st, h, part = req(comfy, "GET", f"/code2video/preview/{d['id']}/audio", headers={"Range": "bytes=0-99"})
    assert st == 206 and len(part) == 100
    st, h, data = req(comfy, "GET", f"/code2video/preview/{d['id']}/audio?start=1&end=2")
    with wave.open(io.BytesIO(data)) as w:
        assert w.getnframes() == RATE
    st, h, data = req(comfy, "GET", f"/code2video/preview/{d['id']}/audio?fmt=opus")
    assert st == 200 and h["Content-Type"] == "audio/ogg" and data[:4] == b"OggS"
    st, out = jreq(comfy, "GET", f"/code2video/preview/{describe(comfy, example('title_intro'))['id']}/audio")
    assert (st, out["error"]) == (404, "no_audio")


def test_audio_track_alone(comfy):
    from code2video.media import MediaResolver
    from code2video.render.audio import track_signal
    d = describe(comfy, example("audio_track"))
    st, h, data = req(comfy, "GET", f"/code2video/preview/{d['id']}/audio?track=0")
    assert st == 200 and h["Content-Type"] == "audio/wav"
    with wave.open(io.BytesIO(data)) as w:
        got = np.frombuffer(w.readframes(w.getnframes()), "<i2").reshape(-1, 2).T
    base = comfy.base
    r = MediaResolver({"input": base / "input", "output": base / "output", "temp": base / "temp" / "temp"})
    ref, start = track_signal(d["composition"]["audio"][0], r, d["frames"] / d["fps"])
    assert start == d["audio_tracks"][0]["start"]
    assert np.array_equal(got, (np.clip(ref, -1, 1) * 32767).astype("<i2"))
    st, out = jreq(comfy, "GET", f"/code2video/preview/{d['id']}/audio?track=9")
    assert (st, out["error"]) == (400, "bad_param")


def test_filmstrip_and_sheet(comfy):
    d = describe(comfy, example("title_intro"))
    st, h, data = req(comfy, "GET", f"/code2video/preview/{d['id']}/filmstrip?n=6&h=72")
    frames = json.loads(h["X-C2V-Frames"])
    assert st == 200 and len(frames) == 6 and frames[0] == 0 and frames[-1] == d["frames"] - 1
    assert Image.open(io.BytesIO(data)).size == (6 * 128, 72) and h["X-C2V-Thumb"] == "128x72"
    st, h, data = req(comfy, "GET", f"/code2video/preview/{d['id']}/sheet?times=0,1,2&cols=3&thumb=200")
    assert st == 200 and json.loads(h["X-C2V-Frames"]) == [0, 30, 60]
    st, out = jreq(comfy, "GET", f"/code2video/preview/{d['id']}/filmstrip?n=65&from=0&to=1")
    assert (st, out["error"]) == (400, "too_many")


def test_catalogue(comfy):
    st, cat = jreq(comfy, "GET", "/code2video/catalogue")
    assert st == 200
    p = cat["presets"]
    assert "glow" in p["effects"] and p["effects"]["blur"]["params"]["radius"]["type"] == "number"
    assert "fade" in p["enter_exit"] and "crossfade" in p["transitions"] and "easeInOutCubic" in p["easings"]
    assert any(f["family"] == "Inter" for f in p["fonts"])
    assert cat["particles"] and cat["transitions"]
    st, cat2 = jreq(comfy, "GET", "/code2video/catalogue?nodes=1")
    assert any(n["id"] == "C2V_Composition" for n in cat2["nodes"])


def test_preview_while_rendering(comfy, tmp_path):
    from tests import test_api_workflows as A
    prompt = example("title_intro")
    rid = next(k for k, n in prompt.items() if n["class_type"] == "C2V_RenderComposition")
    prompt[rid]["inputs"].update(backend="native", filename_prefix="c2v-test/preview_render")
    d = describe(comfy, example("effects_stack"))
    box = {}

    def render(key, p):
        t = time.perf_counter()
        box[key] = comfy.run(p)
        box[key + "_s"] = time.perf_counter() - t
        box[key + "_end"] = time.monotonic()

    render("quiet", json.loads(json.dumps(prompt)))
    p2 = json.loads(json.dumps(prompt))
    p2[rid]["inputs"].update(filename_prefix="c2v-test/preview_render_busy", determinism_check=False)
    th = threading.Thread(target=render, args=("busy", p2))
    th.start()
    time.sleep(1.0)
    lat, done = [], []
    i = 0
    while th.is_alive() and i < 400:
        t = time.perf_counter()
        st, h, _ = req(comfy, "GET", f"/code2video/preview/{d['id']}/frame?f={i % 90}&max_side=1280&q={50 + i % 40}")
        assert st == 200
        lat.append((time.perf_counter() - t) * 1000)
        done.append(time.monotonic())
        i += 1
    th.join()
    during = [x for x, t in zip(lat, done) if t < box["busy_end"]]
    lat_s = sorted(during)
    print(f"preview during render: {len(during)} frames, median {np.median(lat_s):.1f} ms, p95 "
          f"{lat_s[int(0.95 * (len(lat_s) - 1))]:.1f} ms; render alone {box['quiet_s']:.1f} s, with preview "
          f"{box['busy_s']:.1f} s")
    assert len(during) >= 10 and lat_s[len(lat_s) // 2] < 500
    a = [comfy.download(box[k]["outputs"][rid]["images"][0], tmp_path / f"{k}.mp4") for k in ("quiet", "busy")]
    fa, fb = A.decode(a[0])[1], A.decode(a[1])[1]
    assert len(fa) == len(fb) and all(np.array_equal(x, y) for x, y in zip(fa, fb)), \
        "frames of a render must not depend on preview frames drawn in between"


def test_render_thread_runs_urgent_jobs_between_frames():
    from code2video.render.native import thread
    log = []

    def long_job():
        for k in range(5):
            log.append(f"frame{k}")
            time.sleep(0.02)
            thread.yield_point()
        return "done"

    f = thread.submit(long_job)
    time.sleep(0.01)
    u = [thread.submit(log.append, f"urgent{k}", urgent=True) for k in range(3)]
    gone = thread.submit(log.append, "cancelled", urgent=True)
    assert gone.cancel()
    assert f.result(5) == "done" and all(x.result(5) is None for x in u)
    assert "cancelled" not in log
    assert log.index("urgent0") < log.index("frame4") and log.index("urgent2") < log.index("frame4") + 1
    k = [i for i, x in enumerate(log) if x.startswith("urgent")]
    assert all(log[i - 1].startswith("frame") for i in k), log

    other = cf.ThreadPoolExecutor(1)
    log.clear()

    def waits():
        enc = other.submit(time.sleep, 0.3)
        thread.wait(enc)
        log.append("encoded")

    f = thread.submit(waits)
    time.sleep(0.05)
    u = thread.submit(log.append, "urgent", urgent=True)
    u.result(5)
    assert log == ["urgent"], "an urgent job runs while the render thread waits"
    f.result(5)
    assert log == ["urgent", "encoded"]
    other.shutdown()


def test_nodes_that_show_a_composition_are_found_by_their_schema():
    from tests.prompts import register_nodes
    register_nodes()
    from code2video.preview.prompt import _shows
    assert _shows() == {"C2V_RenderComposition": "composition", "C2V_RenderFrames": "composition",
                        "C2V_RenderLayer": "source", "C2V_CheckComposition": "composition",
                        "C2V_CompositionToJSON": "composition", "C2V_3DPasses": "source"}

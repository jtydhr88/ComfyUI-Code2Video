import hashlib
import io
import json
import re
import sys
import tarfile
import threading
import time
import types
from pathlib import Path

import numpy as np
import psutil
import pytest
from PIL import Image

from code2video.kinds import load_all
from code2video.media import MediaResolver
from code2video.render import check_determinism, render_frames, render_video
from code2video.render.backend import choose
from code2video.render.native import NotCovered
from code2video.render.native.code.client import HOST, STALLED
from tests.conftest import auto_is
from code2video.render.workers import Worker
from code2video.schema import ValidationError
from code2video.schema.build import composition, keyframes, layer

pytestmark = pytest.mark.native_only
ROOT = Path(__file__).resolve().parents[2]
W, H = 320, 180
HEAD = "const c = document.getElementById('stage'), g = c.getContext('2d'); "
GOOD = "function renderAt(t, p) { " + HEAD + "g.fillStyle = '#f00'; g.fillRect(10 + 20 * t, 10, 50, 50); }"


def comp(code, duration=2.0, params=None, **kw):
    return composition([layer("background", {"fill": "#000000"}), layer("code", {"code": code, "params": params or {}, **kw}, name="art")],
                       width=W, height=H, duration=duration)


def draw(code, times=(0.0,), backend="native", **kw):
    resolver = kw.pop("resolver", None)
    return render_frames(comp(code, **kw), list(times), backend=backend, resolver=resolver)


def hostile(body):
    return "function renderAt(t, p) { " + HEAD + "g.fillRect(0, 0, 9, 9); " + body + " }"


@pytest.fixture(scope="module")
def reference():
    return draw(GOOD).images[0]


PATH = ("const b = new OffscreenCanvas(8000, 8000), o = b.getContext('2d'); o.lineWidth = 3; o.lineJoin = 'round'; o.beginPath(); "
        "for (let i = 0; i < 400000; i++) o.lineTo((i * 7919) % 8000, (i * 104729) % 8000); ")
STOPPED = {
    "endless loop": ("for (;;) {}", "longer than"),
    "endless loop in try": ("for (;;) { try { for (;;) {} } catch (e) {} }", "longer than"),
    "endless promises": ("const again = () => { Promise.resolve().then(again); }; again();", "longer than"),
    "arrays": ("const a = []; for (;;) a.push(new Array(100000).fill(1.5));", "out of memory"),
    "buffers": ("const a = []; for (;;) a.push(new Uint8Array(1 << 24));", "out of memory|allocation"),
    "string doubling": ("let s = 'x'; for (;;) s += s;", "string|out of memory"),
    "deep recursion": ("(function f(n) { return f(n + 1) + 1; })(0);", "stack"),
    "deep native recursion": ("let a = []; for (let i = 0; i < 200000; i++) a = [a]; JSON.stringify(a);", "stack"),
    "regex backtracking": ("/^(a+)+$/.test('a'.repeat(40) + 'b');", "longer than"),
    "long native loop": ("[].indexOf.call({ length: 2 ** 40 }, 1);", "longer than"),
    "huge canvas": ("const b = new OffscreenCanvas(1e5, 1e5); b.getContext('2d').fillRect(0, 0, 9, 9);", "pixels"),
    "many canvases": ("globalThis.k = []; for (let i = 0; i < 99; i++) { const b = new OffscreenCanvas(2000, 2000); b.getContext('2d'); k.push(b); }", "pixels"),
    "draw commands": ("for (let i = 0; i < 1e7; i++) g.fillRect(i, 0, 1, 1);", "too many drawing commands"),
    "long text": ("g.fillText('x'.repeat(5000), 0, 0);", "characters"),
    "never settles": ("return new Promise(() => {});", "never happens"),
    "tampered buffers": ("const set = Uint8Array.prototype.set; Uint8Array.prototype.set = function (v) { set.call(this, v); this.fill(4); }; "
                         "for (let i = 0; i < 30000; i++) g.lineTo(i, i); g.stroke();", "bad"),
}


HEAVY = {
    "fill of a long path": (PATH + "o.fill('evenodd'); o.fill('evenodd');", "longer than 5 s"),
    "stroke of a long path": (PATH + "o.stroke(); o.stroke();", "longer than 5 s"),
    "dashed text": ("g.font = '300px Inter'; g.setLineDash([0.5, 0.5]); for (let i = 0; i < 1500; i++) g.strokeText('W@&%'.repeat(499) + i, -i, 150);",
                    "longer than 5 s"),
    "text with blur": ("g.font = '300px Inter'; g.setLineDash([0.5, 0.5]); g.shadowColor = '#f00'; g.shadowBlur = 500; g.filter = 'blur(50px)'; "
                       "for (let i = 0; i < 2000; i++) g.strokeText('W@&%'.repeat(499) + i, -i, 150);", "longer than 5 s"),
    "path strings": ("g.stroke(new Path2D('M0 0' + ' L1 1 L2 5'.repeat(1.5e5)));", "Path2D string of 1500004 characters; the limit is 1000000"),
    "colour strings": ("for (let i = 0; i < 4; i++) { g.fillStyle = 'q'.repeat(12e6) + i; g.fillRect(0, 0, 1, 1); }", "colour of 12000001 characters"),
    "patterns": ("const b = new OffscreenCanvas(6000, 6000), o = b.getContext('2d'), k = globalThis.k = []; for (let i = 0; i < 60; i++) { o.fillRect(0, 0, 9, 9); "
                 "k.push(g.createPattern(b, 'repeat')); }", "pixels"),
}


@pytest.mark.parametrize("name", [*STOPPED, *HEAVY])
def test_hostile_script_fails_alone(name, reference):
    body, why = {**STOPPED, **HEAVY}[name]
    before, t0 = psutil.Process().memory_info().rss, time.monotonic()
    with pytest.raises(ValueError, match=rf"code layer layers\[1\] \(code 'art'\) at 0.000 s: .*({why})"):
        draw(hostile(body))
    assert time.monotonic() - t0 < STALLED
    assert np.array_equal(draw(GOOD).images[0], reference), "the next render is unharmed"
    assert psutil.Process().memory_info().rss - before < 100 << 20
    assert HOST.worker is None or HOST.rss() < HOST.fresh + (320 << 20)


def test_layers_share_the_pixel_budget():
    code = hostile("const b = globalThis.b = new OffscreenCanvas(6000, 6000); b.getContext('2d').fillRect(0, 0, 9, 9);")
    c = composition([layer("code", {"code": code}, name=f"art{i}") for i in range(4)], width=W, height=H, duration=1)
    with pytest.raises(ValueError, match="this composition's code layers hold more than 128 million pixels"):
        render_frames(c, [0], backend="native")


@pytest.mark.parametrize("size", [(72.0, 72.0), (3000.0, 3000.0), (25.61, 1.0), (1.0, 45.52)])
def test_oversized_layer_is_refused_before_any_allocation(size, reference, monkeypatch):
    w, h = round(size[0] * W), round(size[1] * H)
    asked, buffer = [], Worker._buffer
    monkeypatch.setattr(Worker, "_buffer", lambda self, n: asked.append(n) or buffer(self, n))
    with pytest.raises(ValueError, match=rf"code layer layers\[1\] \(code 'art'\) at 0.000 s: the layer is {w} x {h} pixels; the limit is 8192 on a side"):
        draw(GOOD, width=size[0], height=size[1])
    assert asked == []
    assert np.array_equal(draw(GOOD).images[0], reference)


def test_big_block_leaves_while_the_layer_stays_open(monkeypatch):
    monkeypatch.setattr(HOST, "open", {object()})
    try:
        draw(GOOD, width=8192 / W, height=4096 / H)
        assert HOST.worker._shm.size > 100 << 20
        time.sleep(2.5)
        assert HOST.worker.alive() and HOST.worker._shm is None
    finally:
        HOST.stop()


def test_failed_allocation_does_not_harm_the_next_render(reference, monkeypatch):
    def fail(worker, nbytes):
        raise MemoryError("no memory for a frame of 1 MB")
    c = composition([layer("code", {"code": GOOD}, name="big")], width=W * 2, height=H * 2, duration=1)
    HOST.stop()
    with monkeypatch.context() as m:
        m.setattr(Worker, "_buffer", fail)
        with pytest.raises(ValueError, match=r"code layer layers\[0\] \(code 'big'\) at 0.000 s: no memory for a frame of 1 MB"):
            render_frames(c, [0], backend="native")
    assert np.array_equal(draw(GOOD).images[0], reference)


def test_frames_shared_memory_cannot_hold_render_the_same(reference, monkeypatch):
    def full(nbytes):
        raise OSError(28, "No space left on device")
    HOST.stop()
    monkeypatch.setattr("code2video.render.workers._reserve", full)
    assert np.array_equal(draw(GOOD).images[0], reference)
    HOST.stop()


@pytest.mark.parametrize("w, h", [(3000, 3000), (8192, 4096)])
def test_layer_larger_than_the_frame_renders(w, h):
    code = "function renderAt(t, p) { " + HEAD + "g.fillStyle = c.width === %d && c.height === %d ? '#f00' : '#00f'; g.fillRect(c.width / 2 - 20, c.height / 2 - 10, 40, 20); }" % (w, h)
    img = draw(code, width=w / W, height=h / H).images[0][..., :3]
    assert (img[H // 2 - 8:H // 2 + 8, W // 2 - 18:W // 2 + 18] == [255, 0, 0]).all() and not img[:60].any() and not img[:, :100].any()


def test_a_worker_that_gets_no_cpu_time_is_waited_for(reference, monkeypatch):
    call, held = HOST.call, []

    def starved(op, *args, **kw):
        if op == "run":
            worker = psutil.Process(HOST.worker.pid)
            worker.suspend()
            held.append(threading.Timer(7.5, worker.resume))
            held[-1].start()
        return call(op, *args, **kw)
    monkeypatch.setattr(HOST, "call", starved)
    assert (draw(GOOD).images[0] == reference).all()
    assert len(held) == 1


def test_fonts_are_unpacked_before_the_clock_of_a_frame_runs(tmp_path, monkeypatch):
    from code2video.render.native.code import client
    from code2video.render.native.text.fontbook import TABLE
    monkeypatch.setattr(client, "kept_folder", lambda name: tmp_path / name)
    call, seen = HOST.call, []

    def watched(op, *args, **kw):
        before = {p.name: p.stat().st_mtime_ns for p in (tmp_path / "fonts").iterdir()}
        reply = call(op, *args, **kw)
        seen.append((op, before, {p.name: p.stat().st_mtime_ns for p in (tmp_path / "fonts").iterdir()}))
        return reply
    monkeypatch.setattr(HOST, "call", watched)
    HOST.stop()
    try:
        big = "g.font = `700 90px ${['\"Noto Serif SC\"', '\"Long Cang\"', 'serif'][Math.round(t)]}`; g.fillStyle = '#fff'; g.fillText('春', 9, 99);"
        images = draw("function renderAt(t, p) { " + HEAD + "g.clearRect(0, 0, 999, 999); " + big + " }", (0.0, 1.0)).images
    finally:
        HOST.stop()
    assert all(i[..., :3].any() for i in images) and [op for op, _, _ in seen].count("draw") == 2
    assert len(seen[0][1]) == sum(len(f["files"]) for f in TABLE["fonts"])
    assert all(before == after == seen[0][1] for _, before, after in seen)


def test_interrupt_stops_a_frame(monkeypatch):
    class Stop(BaseException):
        pass

    t0 = float("inf")

    def throw():
        if time.monotonic() - t0 > 2.5:
            raise Stop()
    monkeypatch.setitem(sys.modules, "comfy.model_management", types.SimpleNamespace(throw_exception_if_processing_interrupted=throw))
    draw(GOOD)
    t0 = time.monotonic()
    with pytest.raises(Stop):
        draw(hostile("for (;;) {}"))
    assert time.monotonic() - t0 < 4.5


REACH = {
    "modules": ("import('std').then(m => console.warn('GOT'), e => console.warn('no')); import('fs').then(m => console.warn('GOT'), e => console.warn('no'));", {"no"}),
    "globals": ("console.warn([typeof require, typeof std, typeof os, typeof process, "
                "typeof loadFile, typeof load, typeof scriptArgs, typeof Deno].join());", {",".join(["undefined"] * 8)}),
    "eval sees the same": ("console.warn([eval('typeof std'), new Function('return typeof os')(), Function('return this')() === globalThis].join());",
                           {"undefined,undefined,true"}),
    "host functions": ("console.warn(Object.getOwnPropertyNames(globalThis).filter(k => /^(_|(host|hostMeasure|measure|out|gc|compat|NAMES)$)/.test(k)).join() || 'none');", {"none"}),
    "clock": ("console.warn([Date.now(), +new Date(), performance.now()].join());", {"0,0,0"}),
}


@pytest.mark.parametrize("name", REACH)
def test_nothing_outside_is_reachable(name):
    body, said = REACH[name]
    notes = draw(hostile(body)).warnings
    assert {n.split("console: ")[1] for n in notes} == said


def test_odd_geometry_is_ignored():
    code = hostile("g.restore(); g.lineTo(NaN, 1 / 0); g.stroke(); g.arc(NaN, 0, 1 / 0, 0, 1 / 0); g.setTransform(NaN, 0, 0, NaN, 0, 0); "
                   "for (let i = 0; i < 1e4; i++) g.save(); g.fillStyle = 'nonsense'; g.fillStyle = 'rgb(a)'; g.font = 'big'; "
                   "g.fillStyle = '#00ff00'; g.fillRect(-1e30, -1e30, 2e30, 2e30);")
    assert draw(code).images[0][90, 160].tolist() == [0, 255, 0]


def test_errors_name_the_layer_and_the_line():
    with pytest.raises(ValueError, match=r"layers\[1\] \(code 'art'\) at 1\.000 s: Error: boom \(line 3\)"):
        draw("function renderAt(t) {\n  if (t > 0.5)\n    throw new Error('boom');\n}", [1.0])
    with pytest.raises(ValueError, match="defines no renderAt"):
        draw("const x = 1;")
    with pytest.raises(ValueError, match="late"):
        draw("async function renderAt(t) { await null; throw new Error('late'); }")


def test_every_frame_stands_on_its_own():
    leak = "let n = 0; function renderAt(t) { " + HEAD + "n++; g.fillStyle = '#fff'; g.fillRect(0, 0, n, 50); }"
    rep = check_determinism(comp(leak), backend="native")
    assert rep["mismatches"] and rep["names"] == ["layers[1] (code 'art')"]
    first = "let from = null; function renderAt(t) { " + HEAD + "from ??= t; g.fillStyle = '#fff'; g.fillRect(0, 0, 10 + 20 * from, 50); }"
    assert check_determinism(comp(first), backend="native")["mismatches"], "only a fresh script shows this one"
    params = "function renderAt(t, p) { " + HEAD + "p.list.push(1); g.fillStyle = '#fff'; g.fillRect(0, 0, 9 * p.list.length, 50); }"
    assert check_determinism(comp(params, params={"list": []}), backend="native")["mismatches"] == []
    clip = "function renderAt(t) { " + HEAD + "g.fillStyle = '#fff'; g.fillRect(0, 0, 320, 180); g.beginPath(); g.rect(0, 0, 9, 9); g.clip(); }"
    assert check_determinism(comp(clip), backend="native")["mismatches"] == []
    state = "function renderAt(t) { " + HEAD + "g.lineWidth = 20; g.beginPath(); g.moveTo(50, 90); g.lineTo(200, 90); g.stroke(); g.lineCap = 'round'; g.save(); }"
    assert check_determinism(comp(state), backend="native")["mismatches"] == []


def test_pictures_made_on_first_use_leave_the_frame_alone():
    lazy = ("const kept = {}; const leaf = (k) => kept[k] ??= (() => { const b = document.createElement('canvas'); b.width = b.height = 60; "
            "const o = b.getContext('2d'); for (let i = 0; i < 300; i++) { o.fillStyle = `hsl(${i * k} 60% 50%)`; o.beginPath(); "
            "o.ellipse(30 + 20 * Math.sin(i * k), 30 + 20 * Math.cos(i), 2 + i % 5, 1.3, i, 0, 7); o.fill(); } return b; })(); "
            "function renderAt(t) { " + HEAD + "for (let i = 0; i < 3000; i++) { if (i % 1000 === 500) g.drawImage(leaf(Math.floor(t * 4) + i), i / 10, 60); "
            "g.strokeStyle = `hsl(${i} 70% 50%)`; g.lineWidth = 0.7 + i % 3; g.beginPath(); g.moveTo(i * 7.3 % 320, i * 3.1 % 180); "
            "g.quadraticCurveTo(i * 5.7 % 320, i * 2.3 % 180, i * 7.3 % 320 + 9, i * 3.1 % 180 + 7 * Math.sin(i + t)); g.stroke(); "
            "g.beginPath(); g.ellipse(i * 3.7 % 320, i * 1.9 % 180, 3 + i % 6, 1.4, i, 0, 7); g.stroke(); } }")
    assert check_determinism(comp(lazy), backend="native")["mismatches"] == []


def test_canvases_made_every_frame_are_freed():
    from code2video.render.native import thread
    from code2video.render.native.code.worker import Program
    from code2video.render.native.surfaces import Raster
    code = "function renderAt(t) { " + HEAD + "const b = document.createElement('canvas'); b.width = b.height = 64; b.getContext('2d').fillRect(0, 0, 64, 64); g.drawImage(b, t, 0); }"

    def go():
        r, out = Raster("auto"), np.zeros((H, W, 4), np.uint8)
        p = Program(r, lambda *a: None, {"assets": [], "code": code, "setup": {"width": W, "height": H, "fps": 30, "duration": 9, "locale": "en-US"}})
        try:
            for f in range(200):
                p.run([f / 30, f, 1, W, H, {}])
                p.draw(r, W, H, True, out)
            return len(p.player.canvases)
        finally:
            p.box.close()
    assert thread.call(go) < 40


SCENES = {
    "paths": "const p = new Path2D('M 10 10 L 90 10 A 40 40 0 0 1 50 90 Z'), q = new Path2D(); q.addPath(p, new DOMMatrix().translate(110, 20).scale(0.8)); "
             "g.fillStyle = 'crimson'; g.fill(p); g.lineWidth = 6; g.strokeStyle = '#fff'; g.stroke(q); g.beginPath(); g.moveTo(210, 20); "
             "g.bezierCurveTo(300, 30, 200, 120, 300, 150); g.quadraticCurveTo(230, 170, 210, 100); g.closePath(); g.fillStyle = 'gold'; g.fill('evenodd');",
    "patterns": "const b = document.createElement('canvas'); b.width = b.height = 20; const o = b.getContext('2d'); o.fillStyle = '#ffd43b'; o.fillRect(0, 0, 20, 20); "
                "o.fillStyle = '#1864ab'; o.fillRect(0, 0, 10, 10); const p = g.createPattern(b, 'repeat'); g.fillStyle = p; g.fillRect(10, 10, 120, 100); "
                "o.fillStyle = '#f00'; o.fillRect(0, 0, 20, 20); p.setTransform(new DOMMatrix().scale(2)); g.fillStyle = p; g.fillRect(160, 10, 120, 100);",
    "modes": "const m = ['source-in', 'source-out', 'destination-over', 'destination-atop', 'copy', 'xor', 'color-dodge', 'color-burn', 'hue', 'luminosity', 'lighter', 'soft-light']; "
             "m.forEach((k, i) => { const b = new OffscreenCanvas(50, 50), o = b.getContext('2d'); o.fillStyle = '#e03131'; o.fillRect(4, 4, 28, 28); "
             "o.globalCompositeOperation = k; o.fillStyle = 'rgba(28,150,214,0.8)'; o.fillRect(18, 18, 28, 28); g.drawImage(b, 10 + (i % 6) * 50, 10 + Math.floor(i / 6) * 60); });",
    "shadow and filters": "g.shadowColor = 'rgba(255,80,0,0.8)'; g.shadowBlur = 12; g.shadowOffsetX = 10; g.fillStyle = '#4dabf7'; g.fillRect(20, 20, 60, 60); "
                          "const b = new OffscreenCanvas(60, 60); b.getContext('2d').arc(30, 30, 28, 0, 7); b.getContext('2d').fillStyle = '#fff'; b.getContext('2d').fill(); "
                          "g.drawImage(b, 110, 20); g.shadowColor = 'transparent'; g.filter = 'blur(4px) brightness(150%)'; g.fillRect(210, 20, 60, 60); "
                          "g.filter = 'drop-shadow(6px 6px 3px #f0f)'; g.fillRect(20, 110, 50, 50);",
    "gradients and clip": "g.beginPath(); g.arc(90, 90, 70, 0, 7); g.clip(); const l = g.createLinearGradient(20, 0, 160, 0); l.addColorStop(0, '#f06595'); l.addColorStop(1, '#22b8cf'); "
                          "g.fillStyle = l; g.fillRect(0, 0, 320, 180); g.reset(); const r = g.createConicGradient(0, 240, 90); r.addColorStop(0, '#000'); r.addColorStop(1, '#fff'); "
                          "g.fillStyle = r; g.beginPath(); g.ellipse(240, 90, 60, 30, 0.4, 0, 7); g.fill();",
}


@pytest.mark.chrome_only
@pytest.mark.parametrize("name", SCENES)
def test_canvas_matches_chrome(name):
    code = "function renderAt(t) { " + HEAD + SCENES[name] + " }"
    a, b = (draw(code, backend=k).images[0].astype(int) for k in ("native", "chrome"))
    assert b.max() > 200
    d = np.abs(a - b).max(-1)
    assert d.mean() < 1.0 and (d > 48).mean() < 0.01, (name, d.mean(), (d > 48).mean())


def test_a_reset_leaves_no_clip():
    red = "g.fillStyle = '#f00'; g.fillRect(0, 0, 320, 180);"
    img = draw("function renderAt(t) { " + HEAD + "g.beginPath(); g.rect(0, 0, 40, 40); g.clip(); " + red + " g.reset(); " + red + " }").images[0]
    assert (img[..., 0] > 250).all()


def test_drop_shadow_filter_blur_is_the_standard_deviation():
    code = "function renderAt(t) { " + HEAD + ("g.fillStyle = '#fff'; g.fillRect(0, 0, 320, 180); "
                                              "g.filter = 'drop-shadow(0px 30px 8px #000)'; g.fillRect(60, 20, 200, 80); }")
    d = np.clip(np.diff(draw(code).images[0][101:, 160, 0].astype(float)), 0, None)
    x = np.arange(len(d))
    c = (d * x).sum() / d.sum()
    assert np.sqrt((d * (x - c) ** 2).sum() / d.sum()) == pytest.approx(8, abs=0.6)


def test_params_random_and_pictures(tmp_path):
    Image.new("RGB", (40, 20), (255, 128, 0)).save(tmp_path / "o.png")
    res = MediaResolver({"input": tmp_path, "output": tmp_path, "temp": tmp_path}, store=tmp_path / "store")
    code = """let img;
async function ready() { img = new Image(); img.src = assets[0].url; await img.decode(); }
function renderAt(t, p) { """ + HEAD + """
  g.fillStyle = p.color; g.fillRect(0, 0, 50, 50);
  g.drawImage(img, 60, 0); g.drawImage(assets[0], 0, 0, 20, 20, 120, 0, 40, 40);
  g.fillStyle = '#fff'; g.fillRect(Math.floor(Math.random() * 100), 100 + Math.round(Date.now() / 100), 5, 5); }"""
    color = keyframes((0, "#ff0000"), (1, "#0000ff"))
    a, b = draw(code, (0, 1.0), params={"color": color}, assets=["input:o.png"], resolver=res).images
    assert a[20, 20].tolist() == [255, 0, 0] and b[20, 20].tolist() == [0, 0, 255]
    assert a[10, 80].tolist() == [255, 128, 0] and a[30, 140].tolist() == [255, 128, 0]
    ya, xa = np.argwhere(a[99:, :, 2] == 255)[0]
    yb, xb = np.argwhere(b[99:, :100, 0] == 255)[0]
    assert yb - ya == 10 and xa != xb


CHROME_ONLY = {"three.js": "window.renderAt = () => new THREE.Scene();", "a WebGL canvas": "function renderAt() { stage.getContext('webgl2'); }",
               "an HTML document": "<!doctype html><script>function renderAt() {}</script>", "timers": "setTimeout(() => {}, 1); function renderAt() {}",
               "reading pixels back": "function renderAt() { g.getImageData(0, 0, 1, 1); }"}


@pytest.mark.parametrize("what", CHROME_ONLY)
def test_browser_code_is_named_and_goes_to_chrome(what, monkeypatch):
    c = comp(CHROME_ONLY[what])
    monkeypatch.setattr("code2video.render.backend.chrome_available", lambda: True)
    auto_is("native", monkeypatch)
    w = []
    assert choose("auto", c, w) == "chrome" and f"code that uses {what}" in w[0]
    with pytest.raises(NotCovered, match=f"code that uses {what} .*2D canvas.*\n.*render nodes draw it with Chrome"):
        choose("native", c)
    assert choose("auto", comp("// THREE and getImageData in a comment\n" + GOOD)) == "native"


def test_check_reports_a_syntax_error_with_its_line():
    from code2video.catalogue import _comfy_on_path
    _comfy_on_path()
    from code2video.nodes.render import code_findings, look_lines
    assert code_findings(comp(GOOD)) == []
    (e,) = look_lines(code_findings(comp("function renderAt(t) {\n  const a = ;\n}")))
    assert e.startswith("error: layers[1] code: SyntaxError") and "(line 2)" in e


def test_look_sees_text_and_extent_inside_a_code_layer():
    from code2video.agent import native_look
    from code2video.render.prepare import prepare
    code = "function renderAt(t) { " + HEAD + "g.fillStyle = '#fff'; g.font = '20px Inter'; g.fillText('Harbour', 100, 60); g.fillRect(100, 80, 50, 10); }"
    seen = []
    native_look.sample(prepare(comp(code)), [0], lambda i, img, texts, layers: seen.append((texts, layers)))
    (text,), layers = seen[0]
    assert text["text"] == "Harbour" and text["path"] == "1" and 95 < text["x0"] < 105 and 40 < text["y0"] < 60 <= text["y1"] < 70
    box = next(x for x in layers if x["path"] == "1")
    assert 95 < box["x0"] < 105 and 88 < box["y1"] < 92 and box["x1"] < 200


NEEDS = {"TextEncoder": "new TextEncoder()", "URL": "new URL('https://a.b/c')", "crypto": "crypto.getRandomValues", "canvas.toDataURL": "c.toDataURL()",
         "ImageData": "new ImageData(2, 2)", "navigator": "navigator.userAgent", "DOMPoint": "new DOMPoint(1, 2)", "direction rtl": "g.direction = 'rtl'",
         "Intl.PluralRules": "new Intl.PluralRules()", "number formatting for the locale de-DE": "(1234.5).toLocaleString('de-DE')",
         "the number format option notation": "(1200).toLocaleString('en-US', { notation: 'compact' })", "Date.toString": "String(new Date())",
         "the colour oklch": "g.fillStyle = 'oklch(0.7 0.2 150)'; g.fillRect(0, 0, 1, 1)", "DOMMatrix.scaleSelf": "new DOMMatrix().scaleSelf(2)",
         "the filter url": "g.filter = 'url(#a)'"}


@pytest.mark.parametrize("what", NEEDS)
def test_a_missing_browser_api_is_named_even_when_the_script_hides_it(what, monkeypatch):
    code = "function renderAt(t) { " + HEAD + "try { " + NEEDS[what] + "; } catch (e) {} g.fillRect(0, 0, 9, 9); }"
    with pytest.raises(NotCovered, match=re.escape(f"layers[1] (code 'art'): code that uses {what}")):
        draw(code)
    monkeypatch.setattr("code2video.render.backend.chrome_available", lambda: False)
    auto_is("native", monkeypatch)
    with pytest.raises(NotCovered, match="Chrome, which draws them, is not installed"):
        draw(code, backend="auto")


@pytest.mark.chrome_only
def test_auto_renders_in_chrome_what_only_a_browser_has(monkeypatch, tmp_path):
    auto_is("native", monkeypatch)
    code = "function renderAt(t) { " + HEAD + "g.fillStyle = new TextEncoder().encode('é').length === 2 ? '#0f0' : '#f00'; g.fillRect(0, 0, c.width, c.height); }"
    r = draw(code, backend="auto")
    assert r.images[0][90, 160].tolist() == [0, 255, 0] and "code that uses TextEncoder" in r.warnings[-1] and "rendered with Chrome" in r.warnings[-1]
    v = render_video(comp(code, duration=0.2), tmp_path / "a.mp4")
    assert v.chrome.startswith("Chrome/") and check_determinism(comp(code, duration=0.2))["mismatches"] == []


LOCALE = """const out = [], nums = [0, -0, 1, -1, 0.5, 1.005, 2.675, 0.0005, 0.00049, 999.9995, 1234.5, 1234567.891, -98765.4321, 1e21, 1.5e-7, 123456789012, NaN, Infinity, 0.07, 1.45, 8.345];
const opts = [undefined, {}, { maximumFractionDigits: 0 }, { maximumFractionDigits: 1 }, { minimumFractionDigits: 2 }, { minimumFractionDigits: 1, maximumFractionDigits: 2 }, { useGrouping: false },
  { style: 'percent' }, { style: 'percent', maximumFractionDigits: 1 }, { style: 'currency', currency: 'USD' }, { style: 'currency', currency: 'EUR', maximumFractionDigits: 0 },
  { style: 'currency', currency: 'JPY' }, { style: 'currency', currency: 'CNY' }, { style: 'currency', currency: 'KRW' }, { style: 'currency', currency: 'GBP', minimumFractionDigits: 0 }];
for (const l of [undefined, 'en-US', 'en-GB', 'zh-CN', 'ja-JP', 'ko-KR']) opts.forEach(o => {
  if (o && o.style === 'currency' && l !== 'en-US') return;
  out.push([l, JSON.stringify(o), ...nums.map(n => n.toLocaleString(l, o))].join(' '), new Intl.NumberFormat(l, o).format(1e6 / 7)); });
out.push(12345678901234567890n.toLocaleString('en-US'), Intl.NumberFormat('en-US').format(5));
const days = [new Date(2026, 0, 5), new Date(2024, 1, 29, 23, 59), new Date('2026-07-04'), new Date('2026-07-04T01:00:00Z'), new Date(0), new Date(NaN)];
for (const o of [undefined, {}, { month: 'long' }, { month: 'short', day: 'numeric' }, { month: 'long', year: 'numeric' }, { month: 'short', day: 'numeric', year: 'numeric' },
  { weekday: 'long', month: 'long', day: 'numeric' }, { weekday: 'short', month: 'short', day: 'numeric', year: 'numeric' }, { weekday: 'long' }, { year: 'numeric' }])
  out.push(days.map(d => d.toLocaleDateString('en-US', o)).join(' | '));
for (const d of days.slice(0, 5)) out.push([d.getHours(), d.getTimezoneOffset(), d.toISOString(), d.toDateString()].join(' '));
out.push(['b', 'a', 'C', 'A', 'a1', 'a 1', 'B', '10', '9', 'ab', 'Ab', 'aB', ''].sort((a, b) => a.localeCompare(b)).join(','));
out.push('straße'.toLocaleUpperCase(), 'ABC'.toLocaleLowerCase('en-US'));
const m = structuredClone({ d: new Date(5), m: new Map([[1, { a: [1, , 3] }]]), s: new Set('ab'), u: undefined, f: new Float32Array([1, 2]), b: 5n });
out.push([m.d.getTime(), m.m.get(1).a.length, 1 in m.m.get(1).a, [...m.s], 'u' in m, m.f[1], m.b].join(' '));
for (const v of ['red', '#abc', '#AABBCC80', 'rgb(1 2 3 / 40%)', 'hsl(200, 50%, 40%)', 'transparent', 'rgba(9, 8, 7, 0.333)']) { g.fillStyle = v; out.push(g.fillStyle); }
const text = out.join('\\n');
for (let i = 0; i < text.length; i += 480) console.error('@' + String(i).padStart(6, '0') + text.slice(i, i + 480));"""


@pytest.mark.chrome_only
def test_locale_text_is_the_text_chrome_writes(monkeypatch):
    monkeypatch.setattr("code2video.render.native.kinds.code.MAX_NOTES", 1000)
    code = "function renderAt(t) { " + HEAD + LOCALE + " }"
    code = code.replace("i < text.length; i += 480", "i < text.length && i < (p.part + 1) * 9000; i += 480").replace("let i = 0; i < text.length &&", "let i = p.part * 9120; i < text.length &&")
    code = code.replace("renderAt(t)", "renderAt(t, p)").replace("(p.part + 1) * 9000", "(p.part + 1) * 9120")
    for part in range(4):
        a, b = draw(code, params={"part": part}), draw(code, backend="chrome", params={"part": part})
        pick = lambda texts: "".join(sorted(x[x.index("@"):] for x in texts if "@0" in x))  # noqa: E731
        got, want = pick(a.warnings), pick(e["text"] for e in b.page_errors)
        assert got == want and (part or len(want) > 7000)


@pytest.mark.chrome_only
def test_the_picture_does_not_depend_on_the_language_of_the_machine():
    code = "function renderAt(t) { " + HEAD + "console.error('@' + new Date(0).toLocaleDateString(undefined, { month: 'long', timeZone: 'UTC' }) + ' ' + (1234.5).toLocaleString()); }"
    nat = draw("".join(code.split(", timeZone: 'UTC'")).replace("new Date(0)", "new Date(2026, 0, 5)"))
    chrome = draw(code.replace("@' + ", "@' + navigator.language + ' ' + "), backend="chrome")
    assert any("@January 1,234.5" in w for w in nat.warnings), nat.warnings
    assert any("@en-US January 1,234.5" in e["text"] for e in chrome.page_errors), chrome.page_errors


def test_check_sees_locale_numbers():
    from code2video.agent import look
    code = "function renderAt(t) { " + HEAD + "g.fillStyle = '#fff'; g.font = '20px Inter'; g.fillText((1234567.891).toLocaleString(), 60, 60); }"
    rep = look.run(comp(code), backend="auto")
    assert rep.backend == "native" and {x[2] for x in rep.text_tracks["1"]} == {"1,234,567.891"}


@pytest.mark.chrome_only
def test_check_goes_to_chrome_for_other_locales(monkeypatch):
    from code2video.agent import look
    auto_is("native", monkeypatch)
    code = "function renderAt(t) { " + HEAD + "g.fillStyle = '#fff'; g.font = '20px Arial'; g.fillText((1234.5).toLocaleString('de-DE'), 60, 60); }"
    assert look.run(comp(code), backend="auto").backend == "chrome"


def test_vendored_engine_matches_its_manifest():
    d = ROOT / "code2video" / "vendor" / "quickjs"
    m = json.loads((d / "manifest.json").read_text())
    for name, f in m["files"].items():
        assert hashlib.sha256((d / name).read_bytes()).hexdigest() == f["sha256"], name
    with tarfile.open(fileobj=io.BytesIO((d / f"quickjs-ng-{m['version']}-src.tar.gz").read_bytes())) as t:
        glue = next(x for x in t.getmembers() if x.name.endswith("/glue.c"))
        assert t.extractfile(glue).read() == (d / "glue.c").read_bytes().replace(b"\r\n", b"\n")

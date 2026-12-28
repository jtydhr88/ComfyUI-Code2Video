import asyncio
import socket
import threading
import time

import pytest

from code2video.render import Session, check_determinism, prepare, render_frames
from code2video.render.page import PageError
from tests.test_captions_charts_shader_code import comp_of, layer

pytestmark = pytest.mark.chrome_only
DRAW = """const c = document.getElementById('stage'), g = c.getContext('2d');
  g.fillStyle = '#00ff00'; g.fillRect(0, 0, c.width, c.height);"""


@pytest.fixture
def listener():
    hits, srv = [], socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(20)

    def serve():
        while True:
            try:
                c, _ = srv.accept()
            except OSError:
                return
            c.settimeout(1)
            try:
                hits.append(c.recv(3000))
            except OSError:
                hits.append(b"")
            c.close()
    threading.Thread(target=serve, daemon=True).start()
    yield srv.getsockname()[1], hits
    srv.close()


@pytest.mark.parametrize("probe", [
    "const l = document.createElement('link'); l.rel = 'preconnect'; l.href = 'https://secret-data.localhost:PORT'; document.head.appendChild(l);",
    "const l = document.createElement('link'); l.rel = 'preconnect'; l.href = 'http://127.0.0.1:PORT'; document.head.appendChild(l);",
    "location.href = 'https://secret-data.localhost:PORT/';",
    "location.href = 'http://127.0.0.1:PORT/?secret-data';",
], ids=["preconnect", "preconnect-ip", "navigate", "navigate-ip"])
def test_no_connection_leaves_chrome(listener, probe):
    port, hits = listener
    code = f"function renderAt(t) {{ {DRAW} if (t > 0) {{ {probe.replace('PORT', str(port))} }} }}"

    async def go():
        async with Session(prepare(comp_of(layer("code", {"code": code})))) as s:
            await s.frame(0)
            await s.frame(3)
            await asyncio.sleep(1.5)
    asyncio.run(go())
    assert hits == []


def test_endless_loop_stops_soon():
    code = f"function renderAt(t) {{ {DRAW} if (t > 0.1) while (true) {{}} }}"
    t0 = time.monotonic()
    with pytest.raises(PageError, match="no answer to render in 10s"):
        render_frames(comp_of(layer("code", {"code": code})), [1.0])
    assert time.monotonic() - t0 < 25


def test_memory_is_limited():
    code = f"""const keep = [];
function renderAt(t) {{ {DRAW} for (let i = 0; i < 20; i++) {{ const a = new Uint8Array(256 << 20); a.fill(7); keep.push(a); }} }}"""
    with pytest.raises(PageError, match="code layer used more than"):
        render_frames(comp_of(layer("code", {"code": code})), [0])


def test_canvas_state_starts_fresh_every_frame():
    code = """function renderAt(t) { const c = document.getElementById('stage'), g = c.getContext('2d');
  g.clearRect(0, 0, c.width, c.height); g.strokeStyle = '#fff'; g.lineWidth = 40;
  g.beginPath(); g.moveTo(100, 90); g.lineTo(200, 90); g.stroke(); g.lineCap = 'round'; }"""
    assert check_determinism(comp_of(layer("code", {"code": code})))["mismatches"] == []


def test_a_layer_that_differs_on_one_frame_is_named():
    code = f"""let last = 0;
function renderAt(t) {{ {DRAW} g.fillStyle = '#ff0000'; if (last > t && t > 0.4 && t < 0.6) g.fillRect(0, 0, 50, 50); last = t; }}"""
    rep = check_determinism(comp_of(layer("code", {"code": code}, name="leaky"), duration=2))
    assert len(rep["mismatches"]) == 1 and rep["names"] == ["layers[1] (code 'leaky')"], rep

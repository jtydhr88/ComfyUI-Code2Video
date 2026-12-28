from __future__ import annotations

import asyncio
import base64
import io
import json
import mimetypes
import re
from pathlib import Path
from typing import Callable
from urllib.parse import unquote, urlsplit

import psutil
from PIL import Image

from .cdp import CDP
from .chrome import Chrome
from .shaders import asked

CODE_MEMORY = 3 << 30
ORIGIN = "https://c2v.invalid"
PROBE = (42, 157, 143)
DRAW_PROBE = """(() => {
  const box = document.body.appendChild(document.createElement('div'));
  box.id = 'c2v-probe';
  box.style.cssText = 'position:fixed;left:0;top:0;display:flex;z-index:2147483647';
  for (const kind of ['2d', 'webgl']) {
    const c = document.createElement('canvas'), g = c.getContext(kind, kind === '2d' ? {} : { preserveDrawingBuffer: true });
    if (!g) continue;
    box.appendChild(c);
    c.width = c.height = 8;
    if (kind === '2d') { g.fillStyle = 'rgb(42, 157, 143)'; g.fillRect(0, 0, 8, 8); }
    else { g.clearColor(42 / 255, 157 / 255, 143 / 255, 1); g.clear(g.COLOR_BUFFER_BIT); }
  }
  return box.children.length;
})()"""
_shows_canvases: set[str] = set()
RUNTIME_DIR = Path(__file__).resolve().parents[2] / "web" / "runtime"
mimetypes.add_type("video/mp4", ".mp4")
mimetypes.add_type("video/webm", ".webm")
mimetypes.add_type("image/webp", ".webp")


class PageError(RuntimeError):
    pass


class Page:
    def __init__(self, assets: dict[str, str | Path] | None = None, files: dict[str, str | Path] | None = None,
                 drawn: dict | None = None):
        self.chrome = Chrome()
        self.roots = {"runtime": RUNTIME_DIR, **{k: Path(v).resolve() for k, v in (assets or {}).items()}}
        self.files = {k.lstrip("/"): Path(v) for k, v in (files or {}).items()}
        self.drawn = drawn or {}
        self.cdp: CDP | None = None
        self.session: str | None = None
        self.errors: list[dict] = []
        self.blocked: list[str] = []
        self.version: dict = {}
        self._load_event: asyncio.Event | None = None
        self._guard: asyncio.Task | None = None
        self.stopped = ""
        self.costly: Callable[[], str] = str

    async def __aenter__(self) -> "Page":
        try:
            await self.start()
        except BaseException:
            await self.close()
            raise
        return self

    async def __aexit__(self, *exc) -> None:
        await self.close()

    async def start(self) -> None:
        ws = await self.chrome.start()
        self.cdp = CDP(ws)
        await self.cdp.connect()
        self.version = await self.cdp.send("Browser.getVersion")
        self.cdp.on("Fetch.requestPaused", self._on_request)
        self.cdp.on("Runtime.exceptionThrown", self._on_exception)
        self.cdp.on("Runtime.consoleAPICalled", self._on_console)
        self.cdp.on("Log.entryAdded", self._on_log)
        self.cdp.on("Page.loadEventFired", lambda p, s: self._load_event and self._load_event.set())
        target = await self.cdp.send("Target.createTarget", {"url": "about:blank"})
        att = await self.cdp.send("Target.attachToTarget", {"targetId": target["targetId"], "flatten": True})
        self.session = att["sessionId"]
        for m in ("Page.enable", "Runtime.enable", "Log.enable"):
            await self.send(m)
        await self.send("Fetch.enable", {"patterns": [{"urlPattern": "*"}]})

    def limit_memory(self) -> None:
        self._guard = asyncio.create_task(self._watch_memory())

    async def _watch_memory(self) -> None:
        def largest() -> int:
            sizes = []
            for p in psutil.Process(self.chrome.proc.pid).children(recursive=True):
                try:
                    sizes.append(p.memory_info().rss)
                except psutil.Error:
                    pass
            return max(sizes, default=0)
        while await asyncio.to_thread(largest) < CODE_MEMORY:
            await asyncio.sleep(0.25)
        self.stopped = f"a code layer used more than {CODE_MEMORY >> 30} GB of memory; Chrome was stopped"
        await asyncio.to_thread(self.chrome.kill)

    async def close(self) -> None:
        if self._guard:
            self._guard.cancel()
        if self.cdp:
            try:
                await asyncio.wait_for(self.cdp.send("Browser.close"), 3)
            except Exception:
                pass
            await self.cdp.close()
        self.chrome.kill()
        self.chrome.cleanup()

    async def send(self, method: str, params: dict | None = None, timeout: float = 60) -> dict:
        call = asyncio.ensure_future(self.cdp.send(method, params, self.session, timeout))
        try:
            while not (await asyncio.wait({call}, timeout=0.25))[0]:
                asked("")
            return call.result()
        except asyncio.TimeoutError:
            raise PageError(f"Chrome gave no answer for {timeout:g} s and was stopped{self.costly()}") from None
        except Exception:
            if self.stopped:
                raise PageError(self.stopped) from None
            raise
        finally:
            call.cancel()

    async def evaluate(self, expr: str, timeout: float = 60, by_value: bool = True):
        r = await self.send("Runtime.evaluate", {"expression": expr, "awaitPromise": True,
                                                 "returnByValue": by_value}, timeout)
        if "exceptionDetails" in r:
            d = r["exceptionDetails"]
            raise PageError(d.get("exception", {}).get("description") or d.get("text"))
        return r["result"].get("value") if by_value else r["result"]

    async def open(self, width: int, height: int, transparent: bool = False, timeout: float = 30,
                   path: str = "runtime/index.html") -> None:
        await self.send("Emulation.setDeviceMetricsOverride",
                        {"width": width, "height": height, "deviceScaleFactor": 1, "mobile": False})
        if transparent:
            await self.send("Emulation.setDefaultBackgroundColorOverride", {"color": {"r": 0, "g": 0, "b": 0, "a": 0}})
        self._load_event = asyncio.Event()
        await self.send("Page.navigate", {"url": f"{ORIGIN}/{path}"})
        await asyncio.wait_for(self._load_event.wait(), timeout)
        if self.chrome.path not in _shows_canvases:
            await self.check_canvases()
            _shows_canvases.add(self.chrome.path)

    async def check_canvases(self) -> None:
        n = await self.evaluate(DRAW_PROBE)
        shot = await self.send("Page.captureScreenshot", {
            "format": "png", "clip": {"x": 0, "y": 0, "width": 8 * n, "height": 8, "scale": 1}})
        await self.evaluate("document.getElementById('c2v-probe').remove()")
        img = Image.open(io.BytesIO(base64.b64decode(shot["data"]))).convert("RGB")
        if any(abs(a - b) > 8 for i in range(n) for a, b in zip(img.getpixel((8 * i + 4, 4)), PROBE)):
            raise PageError("Chrome shows its canvases blank on this machine, so code, shader and 3D layers and the GL "
                            "effects would be missing from the film. Update the graphics driver or Chrome, or render "
                            f"with backend 'native'. Chrome's log: {self.chrome.log_tail(600).strip()}")

    async def load(self, composition: dict, options: dict | None = None, timeout: float = 120) -> dict:
        return await self.evaluate(f"c2v.load({json.dumps(composition)}, {json.dumps(options or {})})", timeout)

    async def seek(self, frame: float, timeout: float = 60, sub: float | None = None) -> None:
        if sub is not None:
            await self.evaluate(f"c2v.seek({float(frame)!r}, true, {float(sub)!r})", timeout)
        elif frame == int(frame):
            await self.evaluate(f"c2v.seek({int(frame)})", timeout)
        else:
            await self.evaluate(f"c2v.seek({float(frame)!r}, true)", timeout)

    def _resolve(self, url: str) -> Path | None:
        if not url.startswith(ORIGIN + "/"):
            return None
        rel = unquote(urlsplit(url).path).lstrip("/")
        if rel in self.files:
            return self.files[rel] if self.files[rel].is_file() else None
        parts = rel.split("/", 1)
        if len(parts) != 2 or parts[0] not in self.roots:
            return None
        root = self.roots[parts[0]]
        path = (root / parts[1]).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            return None
        return path

    async def _on_request(self, p: dict, session: str | None) -> None:
        url = p["request"]["url"]
        try:
            if m := re.fullmatch(re.escape(ORIGIN) + r"/vf/(\w+)/(\d+)\.png", url):
                if draw := self.drawn.get(m[1]):
                    await asyncio.to_thread(draw, int(m[2]))
            path = self._resolve(url)
            if path is None:
                self.blocked.append(url)
                await self.cdp.send("Fetch.failRequest", {"requestId": p["requestId"], "errorReason": "BlockedByClient"}, session)
                return
            ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype.endswith(("javascript", "json")):
                ctype += "; charset=utf-8"
            headers = [{"name": "Content-Type", "value": ctype},
                       {"name": "Access-Control-Allow-Origin", "value": ORIGIN},
                       {"name": "Accept-Ranges", "value": "bytes"}]
            rng = next((v for k, v in (p["request"].get("headers") or {}).items() if k.lower() == "range"), None)
            m = re.match(r"bytes=(\d*)-(\d*)$", rng or "")
            size = path.stat().st_size
            code = 200
            if m and (m.group(1) or m.group(2)):
                a = int(m.group(1)) if m.group(1) else max(size - int(m.group(2)), 0)
                b = int(m.group(2)) if m.group(1) and m.group(2) else size - 1
                b = min(b, size - 1, a + (8 << 20) - 1)
                with open(path, "rb") as f:
                    f.seek(a)
                    body = f.read(b - a + 1)
                code = 206
                headers.append({"name": "Content-Range", "value": f"bytes {a}-{b}/{size}"})
            else:
                body = path.read_bytes()
            await self.cdp.send("Fetch.fulfillRequest", {
                "requestId": p["requestId"], "responseCode": code, "responseHeaders": headers,
                "body": base64.b64encode(body).decode()}, session)
        except Exception as e:
            self.errors.append({"type": "fetch", "text": f"{url}: {e}"})

    def _on_exception(self, p: dict, _s) -> None:
        d = p.get("exceptionDetails", {})
        self.errors.append({"type": "exception", "text": d.get("exception", {}).get("description") or d.get("text"),
                            "url": d.get("url"), "line": d.get("lineNumber")})

    def _on_console(self, p: dict, _s) -> None:
        if p.get("type") in ("error", "assert"):
            text = " ".join(str(a.get("value", a.get("description", ""))) for a in p.get("args", []))
            self.errors.append({"type": "console", "text": text})

    def _on_log(self, p: dict, _s) -> None:
        e = p.get("entry", {})
        if e.get("level") == "error" and not (e.get("url", "") in self.blocked):
            self.errors.append({"type": "log", "source": e.get("source"), "text": e.get("text"), "url": e.get("url")})

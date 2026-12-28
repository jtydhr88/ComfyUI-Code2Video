from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

import psutil

PACK = Path(__file__).resolve().parents[1]


def _comfy_dir() -> Path:
    if os.environ.get("C2V_COMFY_DIR"):
        return Path(os.environ["C2V_COMFY_DIR"])
    for p in PACK.parents:
        if (p / "main.py").exists() and (p / "comfy" / "cli_args.py").exists():
            return p
    raise RuntimeError("ComfyUI not found above the pack; set C2V_COMFY_DIR")


SETUP = """import importlib
import sys

from server import PromptServer


class Third:
    INPUT_TYPES = classmethod(lambda cls: {{"required": {{"image": ("IMAGE",)}}}})
    RETURN_TYPES, FUNCTION, CATEGORY = ("IMAGE",), "run", "test"

    def run(self, image):
        return (image[:, ::3, ::3],)


class Text:
    INPUT_TYPES = classmethod(lambda cls: {{"required": {{"text": ("STRING", {{"default": ""}})}}}})
    RETURN_TYPES, FUNCTION, CATEGORY = ("STRING",), "run", "test"

    def run(self, text):
        return (text,)


NODE_CLASS_MAPPINGS = {{"TestThird": Third, "TestText": Text}}


async def setup(app):
    pack = next(n for n in sys.modules if n.endswith(".code2video.nodes"))[:-6]
    importlib.import_module(pack + ".render.workers").IDLE = 1.0
    backend = importlib.import_module(pack + ".render.backend")
    resolve = backend.resolve
    backend.resolve = lambda b: ({backend!r}, False) if b in (None, "auto") else resolve(b)


PromptServer.instance.app.on_startup.append(setup)
"""


def only_this_pack(base: Path, backend: str = "native") -> list[str]:
    paths = base / f"extra_model_paths_{backend}.yaml"
    setup = base / f"setup_{backend}" / "c2v_test_setup"
    setup.mkdir(parents=True, exist_ok=True)
    (setup / "__init__.py").write_text(SETUP.format(backend=backend), encoding="utf-8")
    paths.write_text(json.dumps({"code2video": {"custom_nodes": str(PACK.parent)},
                                 "setup": {"custom_nodes": str(setup.parent)}}), encoding="utf-8")
    return ["--extra-model-paths-config", str(paths), "--disable-all-custom-nodes", "--whitelist-custom-nodes", PACK.name,
            setup.name]


def _device() -> list[str]:
    import torch
    return [] if torch.cuda.is_available() else ["--cpu"]


COMFY = _comfy_dir()
PORTS = range(8189, 8289)


def free_port() -> int:
    used = {c.laddr.port for c in psutil.net_connections("tcp") if c.status == psutil.CONN_LISTEN}
    for p in PORTS:
        if p not in used and p != 8188:
            with socket.socket() as s:
                try:
                    s.bind(("127.0.0.1", p))
                    return p
                except OSError:
                    continue
    raise RuntimeError("no free port in 8189-8288")


BACKEND: str | None = None


class PortTaken(RuntimeError):
    pass


class ComfyServer:
    def __init__(self, base: Path | None = None, python: str | None = None, url: str | None = None,
                 backend: str | None = None):
        self.url = (url or "").rstrip("/")
        self.proc: subprocess.Popen | None = None
        self.base = Path(base or os.environ.get("C2V_TEST_DIR") or tempfile.mkdtemp(prefix="c2v-comfy-"))
        self.python = python or sys.executable
        self.backend = backend
        self.chrome: ComfyServer | None = None

    def start(self, timeout: float | None = None) -> "ComfyServer":
        timeout = float(timeout or os.environ.get("C2V_COMFY_TIMEOUT") or 240)
        if self.url:
            return self
        for attempt in range(3):
            try:
                return self._start(timeout)
            except PortTaken:
                self.stop()
                self.url = ""
        raise RuntimeError("ComfyUI: every port tried was taken by another process")

    def _start(self, timeout: float) -> "ComfyServer":
        port = free_port()
        dirs = {k: self.base / k for k in ("output", "temp", "input")}
        dirs["user"] = self.base / f"user{self.backend or ''}"
        for d in dirs.values():
            d.mkdir(parents=True, exist_ok=True)
        (self.base / "models").mkdir(exist_ok=True)
        args = [self.python, "main.py", "--port", str(port), "--listen", "0.0.0.0", *_device(),
                "--base-directory", str(self.base), "--disable-auto-launch",
                "--user-directory", str(dirs["user"]), "--output-directory", str(dirs["output"]),
                "--temp-directory", str(dirs["temp"]), "--input-directory", str(dirs["input"]),
                "--database-url", "sqlite:///" + (dirs["user"] / "comfyui.db").as_posix(), 
                *only_this_pack(self.base, self.backend or "native")]
        self.log = open(self.base / f"comfy-{port}.log", "wb")
        kw = {"creationflags": subprocess.BELOW_NORMAL_PRIORITY_CLASS} if sys.platform == "win32" else {}
        self.proc = subprocess.Popen(args, cwd=COMFY, stdout=self.log, stderr=subprocess.STDOUT,
                                     stdin=subprocess.DEVNULL, **kw)
        self.url = f"http://127.0.0.1:{port}"
        hard = time.monotonic() + 1800
        deadline = time.monotonic() + timeout
        seen = 0
        while time.monotonic() < min(deadline, hard):
            size = Path(self.log.name).stat().st_size
            if size != seen:
                seen, deadline = size, time.monotonic() + timeout
            exited = self.proc.poll() is not None
            if exited or not self._listening(port):
                self.log.flush()
                log = Path(self.log.name).read_bytes()
                if b"already in use" in log or b"10048" in log:
                    raise PortTaken(port)
                if exited:
                    raise RuntimeError(f"ComfyUI exited with {self.proc.returncode}, log in {self.log.name}")
                time.sleep(1)
                continue
            try:
                self.get("/object_info/C2V_Composition")
                return self
            except OSError:
                time.sleep(1)
        raise TimeoutError(f"ComfyUI did not come up (no progress for {timeout:g}s), log in {self.log.name}")

    def _listening(self, port: int) -> bool:
        try:
            procs = [psutil.Process(self.proc.pid), *psutil.Process(self.proc.pid).children(recursive=True)]
        except psutil.NoSuchProcess:
            return False
        return any(c.status == psutil.CONN_LISTEN and c.laddr.port == port
                   for p in procs for c in p.net_connections("tcp"))

    def stop(self) -> None:
        if self.chrome:
            self.chrome.stop()
            self.chrome = None
        if not self.proc:
            return
        try:
            procs = psutil.Process(self.proc.pid).children(recursive=True) + [psutil.Process(self.proc.pid)]
        except psutil.NoSuchProcess:
            procs = []
        for p in procs:
            try:
                p.terminate()
            except psutil.Error:
                pass
        psutil.wait_procs(procs, timeout=10)
        for p in procs:
            try:
                p.kill()
            except psutil.Error:
                pass
        self.log.close()
        self.proc = None

    def get(self, path: str) -> bytes:
        with urllib.request.urlopen(self.url + path, timeout=30) as r:
            return r.read()

    def get_json(self, path: str):
        return json.loads(self.get(path))

    def post_json(self, path: str, data: dict):
        req = urllib.request.Request(self.url + path, json.dumps(data).encode(), {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"{path}: HTTP {e.code}: {e.read().decode('utf-8', 'replace')}") from None

    def upload(self, path: Path, name: str | None = None) -> str:
        boundary = uuid.uuid4().hex
        name = name or path.name
        body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"image\"; filename=\"{name}\"\r\n"
                f"Content-Type: application/octet-stream\r\n\r\n").encode() + path.read_bytes() + (
            f"\r\n--{boundary}\r\nContent-Disposition: form-data; name=\"overwrite\"\r\n\r\ntrue\r\n"
            f"--{boundary}--\r\n").encode()
        req = urllib.request.Request(self.url + "/upload/image", body,
                                     {"Content-Type": f"multipart/form-data; boundary={boundary}"})
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())["name"]

    def run(self, prompt: dict, timeout: float = 900, backend: str | None = None) -> dict:
        b = backend or BACKEND
        if b == "chrome" and self.backend != "chrome" and self.proc:
            self.chrome = self.chrome or ComfyServer(self.base, self.python, backend="chrome").start()
            return self.chrome.run(prompt, timeout, b)
        at = Path(self.log.name).stat().st_size if self.proc else 0
        h = self._run(prompt, timeout)
        if b == "native" and self.proc:
            assert b"rendered with Chrome" not in Path(self.log.name).read_bytes()[at:], f"see {self.log.name}"
        return h

    def _run(self, prompt: dict, timeout: float) -> dict:
        r = self.post_json("/prompt", {"prompt": prompt, "client_id": "c2v-tests"})
        if r.get("node_errors"):
            raise RuntimeError(f"prompt rejected: {json.dumps(r['node_errors'])[:3000]}")
        pid = r["prompt_id"]
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            h = self.get_json(f"/history/{pid}")
            if pid in h:
                return h[pid]
            time.sleep(0.5)
        raise TimeoutError(f"prompt {pid} did not finish in {timeout}s")

    def download(self, item: dict, dest: Path) -> Path:
        q = urllib.parse.urlencode({"filename": item["filename"], "subfolder": item.get("subfolder", ""),
                                    "type": item.get("type", "output")})
        dest.write_bytes(self.get(f"/view?{q}"))
        return dest

from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import psutil

PROFILE_PREFIX = "c2v-chrome-"
LOCAL_STATE = {"password_manager": {"os_password_blank": False, "os_password_last_changed": str(2 ** 62)}}

BASE_FLAGS = [
    "--headless=new",
    "--remote-debugging-port=0",
    "--no-first-run",
    "--lang=en-US",
    "--no-default-browser-check",
    "--password-store=basic",
    "--use-mock-keychain",
    "--disable-background-networking",
    "--disable-component-update",
    "--disable-default-apps",
    "--disable-extensions",
    "--disable-sync",
    "--disable-domain-reliability",
    "--disable-client-side-phishing-detection",
    "--metrics-recording-only",
    "--no-pings",
    "--mute-audio",
    "--hide-scrollbars",
    "--host-resolver-rules=MAP * ~NOTFOUND",
    "--font-render-hinting=none",
    "--disable-background-timer-throttling",
    "--disable-renderer-backgrounding",
    "--disable-backgrounding-occluded-windows",
    "--disable-frame-rate-limit",
    "--disable-gpu-vsync",
    "--disable-features=Translate,MediaRouter,OptimizationHints,CalculateNativeWinOcclusion,DialMediaRouteProvider",
]
if sys.platform == "win32":
    BASE_FLAGS.append("--use-angle=d3d11on12")
elif sys.platform.startswith("linux"):
    BASE_FLAGS += ["--use-angle=vulkan", "--ignore-gpu-blocklist", "--enable-unsafe-swiftshader"]


def find_chrome() -> str:
    if sys.platform == "win32":
        roots = [os.environ.get(k) for k in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
        cands = [Path(r) / sub for r in roots if r for sub in (
            "Google/Chrome/Application/chrome.exe", "Chromium/Application/chrome.exe")]
    elif sys.platform == "darwin":
        cands = [Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
                 Path("/Applications/Chromium.app/Contents/MacOS/Chromium")]
    else:
        cands = [Path(p) for n in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser")
                 if (p := shutil.which(n))]
    for c in cands:
        if c.is_file():
            return str(c)
    raise FileNotFoundError("Chrome not found: install Google Chrome or Chromium")


class Chrome:
    def __init__(self):
        self.path = find_chrome()
        self.dir = Path(tempfile.mkdtemp(prefix=f"{PROFILE_PREFIX}{os.getpid()}-"))
        self.profile = self.dir / "profile"
        self.proc: subprocess.Popen | None = None
        self.ws_url = ""

    async def start(self, timeout: float = 30) -> str:
        self.profile.mkdir()
        (self.profile / "Local State").write_text(json.dumps(LOCAL_STATE), encoding="utf-8")
        args = [self.path, f"--user-data-dir={self.profile}", *BASE_FLAGS, "about:blank"]
        self._out = open(self.dir / "chrome.out.log", "wb")
        self._err = open(self.dir / "chrome.err.log", "wb")
        kw = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if sys.platform == "win32" else {"start_new_session": True}
        self.proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=self._out, stderr=self._err,
                                     env={**os.environ, "LANGUAGE": "en_US"}, **kw)
        port_file = self.profile / "DevToolsActivePort"
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError(f"chrome exited with {self.proc.returncode}: {self.log_tail()}")
            try:
                lines = port_file.read_text().split()
                if len(lines) >= 2:
                    self.ws_url = f"ws://127.0.0.1:{lines[0]}{lines[1]}"
                    return self.ws_url
            except OSError:
                pass
            await asyncio.sleep(0.05)
        raise TimeoutError(f"chrome did not open a debugging port in {timeout}s: {self.log_tail()}")

    def log_tail(self, n: int = 2000) -> str:
        try:
            return (self.dir / "chrome.err.log").read_bytes()[-n:].decode("utf-8", "replace")
        except OSError:
            return ""

    def survivors(self) -> list[int]:
        key = str(self.profile).lower()
        exe = Path(self.path).name.lower()
        out = []
        for p in psutil.process_iter(["name"]):
            try:
                if (p.info["name"] or "").lower() == exe and any(key in a.lower() for a in p.cmdline()):
                    out.append(p.pid)
            except (psutil.Error, TypeError):
                pass
        return out

    def kill(self) -> None:
        if self.proc:
            try:
                root = psutil.Process(self.proc.pid)
                procs = root.children(recursive=True) + [root]
            except psutil.NoSuchProcess:
                procs = []
            for p in procs:
                try:
                    p.kill()
                except psutil.Error:
                    pass
            psutil.wait_procs(procs, timeout=5)
            for pid in self.survivors():
                try:
                    psutil.Process(pid).kill()
                except psutil.Error:
                    pass
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                pass
        for f in (getattr(self, "_out", None), getattr(self, "_err", None)):
            if f:
                f.close()

    def cleanup(self) -> None:
        for _ in range(20):
            shutil.rmtree(self.dir, ignore_errors=True)
            if not self.dir.exists():
                return
            time.sleep(0.25)

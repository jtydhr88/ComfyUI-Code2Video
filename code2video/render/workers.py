from __future__ import annotations

import atexit
import math
import os
import queue
import re
import subprocess
import sys
import tempfile
import threading
import time
import weakref
from pathlib import Path
from typing import Any, Callable

import numpy as np
import psutil

from .worker_host import _recv, _send

PACK = Path(__file__).resolve().parents[2]
LIVE: dict[int, "Worker"] = {}
SHM_KEPT = 64 << 20
LOGS_KEPT = 100
PYTHON = ("import sys, importlib.util as u; s = u.spec_from_file_location('c2v_workers', sys.argv[1]); "
          "m = u.module_from_spec(s); s.loader.exec_module(m); m.serve(sys.argv[2], sys.argv[3], int(sys.argv[4]))")
IDLE, TRIM = 30.0, 1.0
STALLED, SLOW = 120.0, 2.0
_LOG = re.compile(r".+-\d+-(\d+)\.log")


class WorkerError(RuntimeError):
    pass


class WorkerTimeout(WorkerError):
    pass


def _reserve(nbytes: int):
    from multiprocessing import shared_memory
    shm = shared_memory.SharedMemory(create=True, size=nbytes)
    try:
        if hasattr(os, "posix_fallocate"):
            os.posix_fallocate(shm._fd, 0, nbytes)
    except OSError:
        shm.close()
        shm.unlink()
        raise
    return shm


if sys.platform == "win32":
    from .winjob import CREATE_NO_WINDOW, CREATE_SUSPENDED, k32, new_job, resume_in


def log_folder() -> Path:
    try:
        import folder_paths
        return Path(folder_paths.get_temp_directory()) / "code2video" / "workers"
    except ImportError:
        return Path(tempfile.gettempdir()) / "c2v-workers"


def _prune_logs(folder: Path) -> None:
    logs = sorted((int(m[1]), n) for n in os.listdir(folder) if (m := _LOG.fullmatch(n)))
    for _, n in logs[:-LOGS_KEPT]:
        try:
            os.unlink(folder / n)
        except OSError:
            pass


def python_command() -> list[str]:
    return [sys.executable, "-I", "-c", PYTHON, str(Path(__file__).with_name("worker_host.py").resolve()), str(PACK)]


class Worker:
    def __init__(self, handler: str, *, name: str = "c2v-worker", start_timeout: float = 20.0,
                 call_timeout: float = 5.0, exit_timeout: float = 2.0, command: Callable[[], list[str]] = python_command,
                 protocol_stream: str = "stdout"):
        self.handler = handler
        self.name = name
        self.protocol_stream = protocol_stream
        self.command = command
        self.start_timeout, self.call_timeout, self.exit_timeout = start_timeout, call_timeout, exit_timeout
        self.proc: subprocess.Popen | None = None
        self._job = None
        self._replies: queue.Queue = queue.Queue()
        self._shm = None
        self.pid: int | None = None

    def alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def start(self) -> "Worker":
        folder = log_folder()
        folder.mkdir(parents=True, exist_ok=True)
        _prune_logs(folder)
        log = folder / f"{self.name}-{os.getpid()}-{time.time_ns()}.log"
        self.log_file = log
        args = [*self.command(), str(log), str(os.getpid())]
        if sys.platform == "win32":
            self._job = new_job()
            self.proc = subprocess.Popen(args, stdin=subprocess.PIPE,
                                         stdout=subprocess.PIPE if self.protocol_stream == "stdout" else subprocess.DEVNULL,
                                         stderr=subprocess.PIPE if self.protocol_stream == "stderr" else subprocess.DEVNULL,
                                         creationflags=CREATE_SUSPENDED | CREATE_NO_WINDOW)
            try:
                resume_in(self._job, int(self.proc._handle))
            except OSError:
                self.proc.kill()
                raise
        else:
            self.proc = subprocess.Popen(args, stdin=subprocess.PIPE,
                                         stdout=subprocess.PIPE if self.protocol_stream == "stdout" else subprocess.DEVNULL,
                                         stderr=subprocess.PIPE if self.protocol_stream == "stderr" else subprocess.DEVNULL,
                                         start_new_session=True)
            self._reaper = subprocess.Popen(
                [sys.executable, "-I", "-c", "import os, sys\nsys.stdin.buffer.read()\ntry:\n os.killpg(int(sys.argv[1]),"
                 " 9)\nexcept OSError:\n pass", str(self.proc.pid)],
                stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        LIVE[self.proc.pid] = self
        threading.Thread(target=self._reader, name=f"{self.name}-reader", daemon=True).start()
        try:
            self.pid = self._call({"op": "hello", "handler": self.handler}, self.start_timeout)["result"]["pid"]
        except BaseException:
            self.kill()
            raise
        return self

    def _reader(self) -> None:
        out = self.proc.stderr if self.protocol_stream == "stderr" else self.proc.stdout
        try:
            while True:
                self._replies.put(_recv(out))
        except (EOFError, OSError, ValueError):
            self._replies.put(None)

    def log_tail(self, n: int = 4000) -> str:
        try:
            return Path(self.log_file).read_text("utf-8", "replace")[-n:]
        except OSError:
            return ""

    def _reply(self, timeout: float, check):
        until = time.monotonic() + timeout
        while True:
            left = until - time.monotonic()
            try:
                return self._replies.get(timeout=max(min(left, 0.05) if check else left, 0))
            except queue.Empty:
                if time.monotonic() >= until:
                    raise
            try:
                check()
            except BaseException:
                self.kill()
                raise

    def _call(self, msg: dict, timeout: float, check=None) -> dict:
        if not self.alive():
            raise WorkerError(f"{self.name} is not running")
        try:
            _send(self.proc.stdin, msg)
        except OSError as e:
            self.kill()
            raise WorkerError(f"{self.name} died: {e}\n{self.log_tail()}") from None
        try:
            reply = self._reply(timeout, check)
        except queue.Empty:
            self.kill()
            raise WorkerTimeout(f"{self.name}: {msg.get('op')} took longer than {timeout:g}s; the worker was killed"
                                f"\n{self.log_tail()}") from None
        if reply is None:
            self.kill()
            raise WorkerError(f"{self.name} exited during {msg.get('op')}\n{self.log_tail()}")
        if reply.get("error"):
            raise WorkerError(f"{self.name}: {reply['error']}")
        return reply

    def _buffer(self, nbytes: int) -> str | None:
        if self._shm is None or self._shm.size < nbytes or self._shm.size > max(SHM_KEPT, 4 * nbytes):
            self._release()
            try:
                self._shm = _reserve(nbytes)
            except OSError:
                try:
                    np.empty(nbytes, np.uint8)
                except MemoryError:
                    raise MemoryError(f"no memory for a frame of {nbytes / (1 << 20):.0f} MB") from None
                return None
        return self._shm.name

    def trim(self) -> None:
        if self._shm is not None and self._shm.size > SHM_KEPT:
            self._release()
            try:
                self._call({"op": "trim"}, 5)
            except WorkerError:
                pass

    def _release(self) -> None:
        shm, self._shm = self._shm, None
        if shm is not None:
            shm.close()
            try:
                shm.unlink()
            except FileNotFoundError:
                pass

    def call(self, op: str, args: dict | None = None, *, frame: tuple[int, int] | None = None,
             timeout: float | None = None, check=None) -> tuple[dict, np.ndarray | None]:
        msg: dict[str, Any] = {"op": op, "args": args or {}}
        if frame is not None:
            h, w = frame
            msg["frame"] = {"h": h, "w": w, "shm": self._buffer(h * w * 4)}
        reply = self._call(msg, self.call_timeout if timeout is None else timeout, check)
        img = None
        if frame is not None:
            pixels = reply.get("pixels")
            img = np.ndarray((h, w, 4), np.uint8, self._shm.buf[:h * w * 4]).copy() if pixels is None else \
                np.ndarray((h, w, 4), np.uint8, pixels)
        return reply.get("result", {}), img

    def kill(self) -> None:
        if self.proc is None:
            return
        try:
            if sys.platform == "win32":
                if self._job:
                    k32.TerminateJobObject(self._job, 1)
            else:
                import signal
                try:
                    os.killpg(self.proc.pid, signal.SIGKILL)
                except (ProcessLookupError, PermissionError):
                    self.proc.kill()
        finally:
            self._finish(5.0)

    def _finish(self, wait: float) -> None:
        try:
            self.proc.wait(wait)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait(5)
        for f in (self.proc.stdin, self.proc.stdout, self.proc.stderr):
            if f is not None:
                try:
                    f.close()
                except OSError:
                    pass
        reaper = getattr(self, "_reaper", None)
        if reaper is not None:
            reaper.stdin.close()
            try:
                reaper.wait(5)
            except subprocess.TimeoutExpired:
                reaper.kill()
            self._reaper = None
        if sys.platform == "win32" and self._job:
            k32.CloseHandle(self._job)
            self._job = None
        self._release()
        LIVE.pop(self.proc.pid, None)

    def close(self) -> int | None:
        if self.proc is None:
            return None
        if self.alive():
            try:
                _send(self.proc.stdin, {"op": "close"})
                self.proc.wait(self.exit_timeout)
            except (OSError, subprocess.TimeoutExpired):
                pass
        code = self.proc.poll()
        if sys.platform == "win32":
            if self._job:
                k32.TerminateJobObject(self._job, 1)
        else:
            import signal
            try:
                os.killpg(self.proc.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
        self._finish(5.0)
        return code if code is not None else self.proc.returncode

    def __enter__(self) -> "Worker":
        return self.start()

    def __exit__(self, *exc) -> None:
        self.close()


class KeptWorker:
    def __init__(self, handler: str, op: str, **kw):
        self.handler, self.op, self.kw = handler, op, kw
        self.worker: Worker | None = None
        self.first: dict = {}
        self.info: dict = {}
        self.loaded: dict[str, dict] = {}
        self.open = weakref.WeakSet()
        self.lock = threading.RLock()
        self.fresh = 0
        self.last = 0.0
        self.handed = False
        self._watch: threading.Thread | None = None

    def start(self, **first) -> None:
        with self.lock:
            if self.worker is None or not self.worker.alive() or self.first != first:
                self.stop()
                self.worker = Worker(self.handler, **self.kw).start()
                self.first, self.info = first, self.worker.call(self.op, first, timeout=120)[0]
                self.fresh = self.rss()
                if self._watch is None or not self._watch.is_alive():
                    self._watch = threading.Thread(target=self._idle, name=f"{self.worker.name}-idle", daemon=True)
                    self._watch.start()
            self.handed, self.last = True, time.monotonic()

    def rss(self) -> int:
        try:
            return psutil.Process(self.worker.pid).memory_info().rss
        except psutil.Error:
            return 0

    def cpu(self) -> float:
        try:
            return sum(psutil.Process(self.worker.pid).cpu_times()[:2])
        except psutil.Error:
            return 0.0

    def call(self, op: str, args: dict, timeout: float, frame=None, check=None) -> tuple[dict, np.ndarray | None]:
        with self.lock:
            try:
                return self.worker.call(op, args, frame=frame, timeout=timeout, check=check)
            finally:
                self.handed, self.last = False, time.monotonic()

    def _idle(self) -> None:
        while True:
            time.sleep(0.2)
            with self.lock:
                if self.worker is None:
                    return
                quiet = time.monotonic() - self.last
                if not self.open and not self.handed and quiet > IDLE:
                    self.stop()
                    return
                if quiet > TRIM:
                    self.worker.trim()

    def stop(self) -> None:
        with self.lock:
            if self.worker is not None:
                self.worker.close()
                self.worker = None
            self.loaded = {}


def watched(pool, name: str, op: str, args: dict, frame=None, interrupt=None):
    begun = busy = time.monotonic()
    used = pool.cpu()

    def check():
        nonlocal used, busy
        now, cpu = time.monotonic(), pool.cpu()
        if interrupt and now - begun > SLOW:
            interrupt()
        if cpu > used:
            used, busy = cpu, now
        elif now - busy > STALLED:
            raise WorkerTimeout(f"{name} hung in {op}: {STALLED:g} s without doing anything; it was stopped")
    return pool.call(op, args, math.inf, frame, check)


@atexit.register
def shutdown_all() -> None:
    for w in list(LIVE.values()):
        w.close()

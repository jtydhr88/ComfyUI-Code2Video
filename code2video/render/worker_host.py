from __future__ import annotations

import json
import os
import struct
import sys
import threading
import time
import traceback

import numpy as np

_HDR = struct.Struct("<I")
START = b"\0c2v-start-7f3a91d4e6\0"


def _send(f, obj: dict) -> None:
    data = json.dumps(obj).encode()
    f.write(_HDR.pack(len(data)) + data)
    f.flush()


def _read_exact(f, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = f.read(n - len(buf))
        if not chunk:
            raise EOFError
        buf += chunk
    return bytes(buf)


def _recv(f) -> dict:
    n = _HDR.unpack(_read_exact(f, 4))[0]
    msg = json.loads(_read_exact(f, n))
    if msg.get("pixels"):
        view = memoryview(bytearray(msg["pixels"]))
        msg["pixels"] = view.obj
        while view:
            n = f.readinto(view)
            if not n:
                raise EOFError
            view = view[n:]
    return msg


def _posix_child_setup(parent: int) -> None:
    try:
        import ctypes
        import signal
        ctypes.CDLL(None).prctl(1, int(signal.SIGKILL))
    except Exception:
        pass
    if os.getppid() != parent:
        os._exit(3)


class WorkerContext:
    def __init__(self):
        self._shm = {}
        self.frame_spec: dict | None = None
        self.pixels: np.ndarray | None = None

    def frame(self) -> np.ndarray:
        spec = self.frame_spec
        if spec is None:
            raise RuntimeError("this call did not ask for a frame")
        h, w = spec["h"], spec["w"]
        name = spec["shm"]
        if name is None:
            if self.pixels is None:
                self.pixels = np.zeros((h, w, 4), np.uint8)
            return self.pixels
        if name not in self._shm:
            from multiprocessing import shared_memory
            for old in self._shm.values():
                old.close()
            self._shm = {name: shared_memory.SharedMemory(name=name)}
            if sys.platform != "win32":
                try:
                    from multiprocessing import resource_tracker
                    resource_tracker.unregister(self._shm[name]._name, "shared_memory")
                except Exception:
                    pass
        return np.ndarray((h, w, 4), np.uint8, self._shm[name].buf[:h * w * 4])

    def trim(self) -> None:
        for shm in self._shm.values():
            shm.close()
        self._shm = {}


def _watch_parent(ppid: int) -> None:
    while True:
        time.sleep(0.5)
        if os.getppid() != ppid:
            os._exit(3)


def serve(pack: str, log_path: str, parent: int) -> None:
    if sys.platform != "win32":
        _posix_child_setup(parent)
    proto_in = os.fdopen(os.dup(0), "rb")
    proto_out = os.fdopen(os.dup(1), "wb")
    log = open(log_path, "a", buffering=1, encoding="utf-8")
    os.dup2(log.fileno(), 1)
    os.dup2(log.fileno(), 2)
    sys.stdout = sys.stderr = log
    devnull = os.open(os.devnull, os.O_RDONLY)
    os.dup2(devnull, 0)
    proto_out.write(START)
    proto_out.flush()
    if sys.platform != "win32":
        threading.Thread(target=_watch_parent, args=(parent,), daemon=True).start()
    sys.path.insert(0, pack)
    ctx = WorkerContext()
    handler = None
    while True:
        try:
            msg = _recv(proto_in)
        except EOFError:
            os._exit(0)
        op = msg.get("op")
        try:
            if op == "hello":
                import importlib
                mod, _, attr = msg["handler"].partition(":")
                obj = importlib.import_module(mod)
                handler = getattr(obj, attr)() if attr else obj
                _send(proto_out, {"result": {"pid": os.getpid()}})
                continue
            if op == "close":
                close = getattr(handler, "close", None)
                if close:
                    close()
                log.flush()
                os._exit(0)
            if op == "trim":
                ctx.trim()
                _send(proto_out, {})
                continue
            ctx.frame_spec = msg.get("frame")
            ctx.pixels = None
            reply = {"result": handler.handle(op, msg.get("args") or {}, ctx) or {}}
            if ctx.pixels is None:
                _send(proto_out, reply)
            else:
                _send(proto_out, {**reply, "pixels": ctx.pixels.nbytes})
                proto_out.write(ctx.pixels)
                proto_out.flush()
        except Exception as e:
            traceback.print_exc()
            log.flush()
            _send(proto_out, {"error": f"{type(e).__name__}: {e}"})

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
import threading
import zlib
from collections import deque
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path

import numpy as np

LEAST, SHARE = 4 << 30, 20
THREADS = 4
QUEUED = 8
SET = re.compile(r"[0-9a-f]{64}")
OWN = re.compile(r"[0-9a-f]{64}(\.\d+-\d+)?")


def linked(entry) -> bool:
    st = entry.stat(follow_symlinks=False)
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def packed(reply: dict, picture: np.ndarray) -> bytes:
    if picture.dtype == np.uint8:
        kind, pixels = "u1", zlib.compress(picture, 1)
    else:
        halves = np.ascontiguousarray(picture, np.float16).view(np.uint8).reshape(-1, 2)
        kind, pixels = "f2", zlib.compress(np.ascontiguousarray(halves.T), 1)
    head = json.dumps({**reply, "pixels": kind}).encode()
    return len(head).to_bytes(4, "little") + head + pixels


def unpacked(file: Path, w: int, h: int) -> tuple[dict, np.ndarray] | None:
    try:
        data = file.read_bytes()
        n = int.from_bytes(data[:4], "little")
        reply = json.loads(data[4:4 + n])
        half = reply.pop("pixels") == "f2"
        raw = np.frombuffer(zlib.decompress(memoryview(data)[4 + n:], bufsize=w * h * (8 if half else 4)), np.uint8)
        return reply, np.ascontiguousarray(raw.reshape(2, -1).T).view(np.float16).reshape(h, w, 4) if half else raw.reshape(h, w, 4)
    except (OSError, ValueError, KeyError, zlib.error):
        return None


def room(folder: Path) -> int:
    at = next(p for p in (folder, *folder.absolute().parents) if p.is_dir())
    return max(LEAST, shutil.disk_usage(at).free // SHARE)


class Store:
    def __init__(self, folder: str | Path, budget: int | None = None, held: set[str] | None = None):
        self.folder, self.held = Path(folder), set() if held is None else held
        self.budget = room(self.folder) if budget is None else budget
        self.pool = ThreadPoolExecutor(THREADS, thread_name_prefix="c2v-layers")
        self.writes: deque[Future] = deque()
        self.lock = threading.Lock()
        self.fresh: dict[tuple[str, str], tuple[dict, np.ndarray]] = {}
        self.sizes: dict[str, int] | None = None
        self.read: set[str] = set()
        self.written: set[str] = set()
        self.refused: set[str] = set()

    @staticmethod
    def key(*parts) -> str:
        return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()

    def names(self, group: str) -> set[str]:
        try:
            return set(os.listdir(self.folder / group))
        except OSError:
            return set()

    def get(self, group: str, name: str, w: int, h: int) -> Future:
        self.held.add(group)
        if (group, name) in self.fresh:
            got: Future = Future()
            got.set_result(self.fresh[group, name])
            return got
        return self.pool.submit(self._read, group, name, w, h)

    def put(self, group: str, name: str, reply: dict, picture: np.ndarray) -> None:
        self.held.add(group)
        if group in self.refused:
            return
        if self.sizes is None:
            self.sizes = {g: took for _, took, g in self._groups()}
        while len(self.writes) >= QUEUED:
            self.writes.popleft().result()
        self.fresh[group, name] = reply, picture
        self.writes.append(self.pool.submit(self._write, group, name, reply, picture))

    def close(self) -> None:
        self.pool.shutdown()
        if self.written:
            self.trim()

    def trim(self) -> None:
        groups = self._groups()
        size = sum(took for _, took, _ in groups)
        for _, took, group in sorted(groups):
            if size <= self.budget:
                return
            if group not in self.held:
                self._remove(group)
                size -= took

    def _groups(self) -> list[tuple[int, int, str]]:
        groups = []
        try:
            for sub in os.scandir(self.folder):
                if SET.fullmatch(sub.name) and not linked(sub) and sub.is_dir():
                    size = sum(e.stat().st_size for e in self._files(sub.name))
                    groups.append((os.stat(sub.path).st_mtime_ns, size, sub.name))
        except OSError:
            pass
        return groups

    def _files(self, group: str) -> list[os.DirEntry]:
        try:
            return [e for e in os.scandir(self.folder / group) if OWN.fullmatch(e.name) and not linked(e) and e.is_file()]
        except OSError:
            return []

    def _remove(self, group: str) -> None:
        for e in self._files(group):
            try:
                os.unlink(e.path)
            except OSError:
                continue
        try:
            os.rmdir(self.folder / group)
        except OSError:
            pass

    def _read(self, group: str, name: str, w: int, h: int) -> tuple[dict, np.ndarray] | None:
        got = unpacked(self.folder / group / name, w, h)
        if got and group not in self.read:
            self.read.add(group)
            try:
                os.utime(self.folder / group)
            except OSError:
                pass
        return got

    def _fits(self, group: str, size: int) -> bool:
        if group in self.refused:
            return False
        self.sizes[group] = self.sizes.get(group, 0) + size
        self.written.add(group)
        while sum(self.sizes.get(g, 0) for g in list(self.held)) > self.budget:
            largest = max(self.written - self.refused, key=self.sizes.get)
            self._remove(largest)
            self.sizes[largest] = 0
            self.refused.add(largest)
            if largest == group:
                return False
        return True

    def _write(self, group: str, name: str, reply: dict, picture: np.ndarray) -> None:
        try:
            self._place(group, name, reply, picture)
        finally:
            self.fresh.pop((group, name), None)

    def _place(self, group: str, name: str, reply: dict, picture: np.ndarray) -> None:
        data = packed(reply, picture)
        file = self.folder / group / name
        part = file.with_suffix(f".{os.getpid()}-{threading.get_ident()}")
        try:
            file.parent.mkdir(parents=True, exist_ok=True)
            part.write_bytes(data)
            with self.lock:
                if self._fits(group, len(data) - (file.stat().st_size if file.exists() else 0)):
                    os.replace(part, file)
                    return
        except OSError:
            pass
        try:
            part.unlink(missing_ok=True)
            file.parent.rmdir()
        except OSError:
            pass

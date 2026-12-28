from __future__ import annotations

import hashlib
import json
import math
from collections import OrderedDict
from functools import lru_cache
from pathlib import Path

import numpy as np

MARK = b"C2VTIME1"
CLIP = "file time"
KEPT = 4
SNORM = 32767


class Writer:
    def __init__(self, path: str | Path):
        self.file, self.blocks, self.seen = open(path, "w+b"), [], {}

    def add(self, a: np.ndarray) -> int:
        a = np.ascontiguousarray(a)
        key = hashlib.sha1(repr((a.dtype.str, a.shape)).encode() + a.tobytes()).digest()
        if key not in self.seen:
            self.seen[key] = len(self.blocks)
            self.blocks.append([self.file.tell(), a.dtype.str, list(a.shape)])
            self.file.write(a.tobytes())
            self.file.write(b"\0" * (-a.nbytes % 8))
        return self.seen[key]

    def read(self, i: int) -> np.ndarray:
        start, kind, shape = self.blocks[i]
        self.file.seek(start)
        out = np.frombuffer(self.file.read(math.prod(shape) * np.dtype(kind).itemsize), kind).reshape(shape)
        self.file.seek(0, 2)
        return out

    def close(self, head: dict) -> None:
        text = json.dumps({**head, "blocks": self.blocks}).encode()
        self.file.write(text + len(text).to_bytes(8, "little") + MARK)
        self.file.close()


class Timed:
    def __init__(self, path: str):
        with open(path, "rb") as f:
            f.seek(-16, 2)
            end, tail = f.tell(), f.read()
            if tail[8:] != MARK:
                raise ValueError(f"{path} is not a file of moving geometry")
            f.seek(end - int.from_bytes(tail[:8], "little"))
            self.head = json.loads(f.read(int.from_bytes(tail[:8], "little")))
        self.path, self.count, self.fps, self.start = path, self.head["count"], self.head["fps"], self.head["start"]
        self.nodes = {int(k): v for k, v in self.head["nodes"].items()}
        self.data = np.memmap(path, np.uint8, "r") if self.nodes else None
        self.kept: OrderedDict = OrderedDict()

    def notes(self, engine: str) -> list[str]:
        return self.head["told"] + (self.head["only"] if engine != "blender" else [])

    @property
    def moves(self) -> bool:
        return self.count > 1

    @property
    def length(self) -> float:
        return self.count / self.fps

    def at(self, clip: str, seconds: float) -> float:
        frame = seconds * self.fps
        return round(min(max(frame if clip == CLIP else frame - self.start, 0.0), self.count - 1.0), 4)

    def block(self, i: int) -> np.ndarray:
        start, kind, shape = self.head["blocks"][i]
        return np.frombuffer(self.data, kind, math.prod(shape), start).reshape(shape)

    def _between(self, node: int, at: float) -> tuple[dict, dict, float]:
        lo = int(at)
        hi = min(lo + 1, self.count - 1)
        shapes, order = self.nodes[node]["shapes"], self.nodes[node]["order"]
        return shapes[order[lo]], shapes[order[hi]], at - lo

    def box(self, node: int, at: float) -> tuple[np.ndarray, np.ndarray] | None:
        a, b, k = self._between(node, at)
        if a["box"] is None or b["box"] is None:
            return a["box"] and tuple(np.array(a["box"]))
        lo, hi = np.array(a["box"]) * (1 - k) + np.array(b["box"]) * k
        return lo, hi

    def whole(self, node: int) -> tuple[np.ndarray, np.ndarray] | None:
        boxes = np.array([s["box"] for s in self.nodes[node]["shapes"] if s["box"]])
        return (boxes[:, 0].min(0), boxes[:, 1].max(0)) if len(boxes) else None

    def shape(self, node: int, at: float) -> dict[int | None, dict]:
        key = (node, at)
        if key not in self.kept:
            self.kept[key] = self._shape(node, at)
            while len(self.kept) > KEPT * max(len(self.nodes), 1):
                self.kept.popitem(last=False)
        return self.kept[key]

    def _shape(self, node: int, at: float) -> dict[int | None, dict]:
        a, b, k = self._between(node, at)
        after, out = {g["mat"]: g for g in b["groups"]}, {}
        for g in a["groups"]:
            h, one = after.get(g["mat"]), {x: self.block(g[x]) for x in ("pos", "nrm", "uv", "col", "idx") if g.get(x) is not None}
            nrm = one["nrm"].astype(np.float32) / SNORM
            if k > 0 and h and h["pos"] != g["pos"] and (h["idx"], h["uv"]) == (g["idx"], g["uv"]):
                one["pos"] = (one["pos"] * (1 - k) + self.block(h["pos"]) * k).astype(np.float32)
                nrm = nrm * (1 - k) + self.block(h["nrm"]).astype(np.float32) / SNORM * k
            out[g["mat"]] = {**one, "nrm": (nrm / np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-9)).astype(np.float32)}
        return out

    def dials(self, at: float) -> dict[int, dict]:
        lo, k = int(at), at - int(at)
        hi = min(lo + 1, self.count - 1)
        return {int(m): {name: (np.array(v[lo]) * (1 - k) + np.array(v[hi]) * k).tolist() for name, v in rows.items()}
                for m, rows in self.head["materials"].items()}

    def gone(self, at: float) -> list[int]:
        return [int(n) for n, shown in self.head["shown"].items() if not shown[int(at)]]


@lru_cache(maxsize=16)
def _opened(path: str, changed: int) -> Timed:
    return Timed(path)


def opened(path: str) -> Timed:
    return _opened(str(path), Path(path).stat().st_mtime_ns)

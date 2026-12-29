from __future__ import annotations

import re
from pathlib import Path

import numpy as np

BRIGHTEST = 2.0 ** 126
FROM_SRGB = "C2V=sRGB"
SIZE = re.compile(rb"\n\n-Y (\d+) \+X (\d+)\n")


def _row(raw: np.ndarray, at: int, w: int) -> tuple[np.ndarray, int]:
    out = np.empty((4, w), np.uint8)
    for line in out:
        x = 0
        while x < w:
            n = int(raw[at])
            if n > 128:
                line[x:x + n - 128] = raw[at + 1]
                x, at = x + n - 128, at + 2
            else:
                line[x:x + n] = raw[at + 1:at + 1 + n]
                x, at = x + n, at + 1 + n
    return out.T, at


def encoded(light: np.ndarray, note: str = "") -> bytes:
    light = np.clip(np.nan_to_num(light[..., :3]), 0, BRIGHTEST).astype(np.float32)
    top = np.frexp(light.max(-1))[1]
    rgbe = np.dstack([np.minimum(np.rint(np.ldexp(light, (8 - top)[..., None])), 255), np.where(light.max(-1) > 1e-32, top + 128, 0)]).astype(np.uint8)
    return f"#?RADIANCE\n{note and note + chr(10)}FORMAT=32-bit_rle_rgbe\n\n-Y {light.shape[0]} +X {light.shape[1]}\n".encode() + rgbe.tobytes()


def load_exr(path: str | Path) -> np.ndarray:
    import av
    with av.open(str(path)) as f:
        frame = next(f.decode(video=0))
        kind = "grayf32le" if frame.format.name.startswith("gray") else "gbrapf32le" if any(c.is_alpha for c in frame.format.components) else "gbrpf32le"
        light = frame.to_ndarray(format=kind)
    return np.repeat(light[..., None], 3, 2) if light.ndim == 2 else light[..., :3]


def load(path: str) -> np.ndarray:
    data = Path(path).read_bytes()
    m = SIZE.search(data)
    if not data.startswith(b"#?") or b"FORMAT=32-bit_rle_rgbe" not in data[:m.start() if m else 0]:
        raise ValueError(f"{Path(path).name} is not a Radiance picture (.hdr) with its rows from top to bottom")
    h, w = int(m[1]), int(m[2])
    raw, at = np.frombuffer(data, np.uint8), m.end()
    if raw[at] != 2 or raw[at + 1] != 2 or raw[at + 2] > 127:
        rgbe = raw[at:at + 4 * w * h].reshape(h, w, 4)
    else:
        rgbe = np.empty((h, w, 4), np.uint8)
        for y in range(h):
            rgbe[y], at = _row(raw, at + 4, w)
    return np.ldexp(rgbe[..., :3].astype(np.float32), rgbe[..., 3:].astype(np.int32) - 136)

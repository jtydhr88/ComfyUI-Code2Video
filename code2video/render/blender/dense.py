from __future__ import annotations

import numpy as np


def split(att: dict[str, np.ndarray], idx: np.ndarray, longest: float) -> tuple[dict[str, np.ndarray], np.ndarray]:
    while True:
        p = att["POSITION"]
        cut = np.linalg.norm(p[idx] - p[np.roll(idx, -1, 1)], axis=-1) > longest
        if not cut.any():
            return att, idx
        n = len(p)
        edge = np.sort(np.stack([idx, np.roll(idx, -1, 1)], -1), -1)[cut]
        edge, at = np.unique(edge[:, 0] * n + edge[:, 1], return_inverse=True)
        mid = np.full(idx.shape, -1, np.int64)
        mid[cut] = n + at.reshape(-1)
        att = {k: np.concatenate([a, (a[edge // n] + a[edge % n]) / 2]) for k, a in att.items()}
        count = cut.sum(1)
        turn = np.where(count == 1, cut.argmax(1), np.where(count == 2, (cut.argmin(1) + 1) % 3, 0))
        order = (np.arange(3) + turn[:, None]) % 3
        (a, b, c), (ab, bc, ca) = np.take_along_axis(idx, order, 1).T, np.take_along_axis(mid, order, 1).T
        parts = [idx[count == 0]]
        for k, tris in ((1, ((a, ab, c), (ab, b, c))), (2, ((ab, b, bc), (a, ab, bc), (a, bc, c))),
                        (3, ((a, ab, ca), (ab, b, bc), (ca, bc, c), (ab, bc, ca)))):
            parts += [np.stack(t, 1)[count == k] for t in tris]
        idx = np.concatenate(parts)

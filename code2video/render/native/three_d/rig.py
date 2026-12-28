from __future__ import annotations

import numpy as np

PATHS = {"translation": 3, "rotation": 4, "scale": 3}
HOLD = {"LinearInterpolant": False, "QuaternionLinearInterpolant": False, "StepInterpolant": True}


def slerp(a: np.ndarray, b: np.ndarray, t) -> np.ndarray:
    dot = np.vecdot(a, b)[:, None]
    b, dot = np.where(dot < 0, -b, b), np.minimum(np.abs(dot), 1)
    near = (1 - t) * a + t * b
    theta = np.arccos(dot)
    s = np.where(dot > 0.99, 1, np.sin(theta))
    far = (np.sin((1 - t) * theta) / s) * a + (np.sin(t * theta) / s) * b
    return np.where(dot > 0.99, near / np.sqrt(np.vecdot(near, near))[:, None], far)


def blend(path: str, a, b, t):
    return slerp(a, b, t) if path == "rotation" else a * (1 - t) + b * t


def compose(p: np.ndarray, q: np.ndarray, s: np.ndarray) -> np.ndarray:
    x, y, z, w = q.T
    m = np.zeros((len(q), 4, 4))
    m[:, 0, 0], m[:, 0, 1], m[:, 0, 2] = 1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)
    m[:, 1, 0], m[:, 1, 1], m[:, 1, 2] = 2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)
    m[:, 2, 0], m[:, 2, 1], m[:, 2, 2] = 2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)
    m[:, :3, :3] *= s[:, None]
    m[:, :3, 3], m[:, 3, 3] = p, 1
    return m


class Channels:
    def __init__(self, path: str, tracks: list, rows: list):
        kinds = [type(t.interpolation).__name__ for t in tracks]
        self.path, self.rows = path, np.array(rows)
        self.odd = [(k, t.interpolation) for k, t in enumerate(tracks) if kinds[k] not in HOLD]
        self.hold = np.array([HOLD.get(k, True) for k in kinds])
        self.last = np.array([len(t.times) - 1 for t in tracks])
        size = (len(tracks), self.last.max() + 1)
        self.times = np.full(size, np.inf, np.float32)
        self.values = np.ones((*size, PATHS[path]), np.float32)
        for k, t in enumerate(tracks):
            self.times[k, :len(t.times)] = t.times
            if kinds[k] in HOLD:
                self.values[k, :len(t.times)] = t.values

    def at(self, t: float) -> np.ndarray:
        n, i = np.arange(len(self.rows)), (self.times <= t).sum(1)
        i0, i1 = np.clip(i - 1, 0, self.last), np.minimum(i, self.last)
        t0, t1 = self.times[n, i0], self.times[n, i1]
        move, v = (i1 > i0) & ~self.hold, self.values[n, i0]
        k = (t - t0) / np.where(move, t1 - t0, 1)
        out = np.where(move[:, None], blend(self.path, v, self.values[n, i1], k[:, None]), v)
        for row, f in self.odd:
            out[row] = f(t)
        return out


class Rig:
    def __init__(self, nodes: list, actions: list, skeletons: list):
        self.nodes, self.actions = nodes, actions
        self.row = {id(x): i for i, x in enumerate(nodes)}
        self.roots, parents, depth = [], [], []
        for x in nodes:
            p = self.row.get(id(x.parent))
            depth.append(0 if p is None else depth[p] + 1)
            parents.append(len(nodes) + len(self.roots) if p is None else p)
            if p is None:
                self.roots.append(x.parent)
        self.parents = np.array(parents, np.int64)
        self.levels = [np.nonzero(np.array(depth) == d)[0] for d in range(max(depth, default=-1) + 1)]
        self.rest = {k: np.array([getattr(x.local, "position" if k == "translation" else k) for x in nodes],
                                 np.float64).reshape(-1, n) for k, n in PATHS.items()}
        self.clips = [self.take(a._clip) for a in actions]
        self.skeletons = []
        for sk in skeletons:
            sk.update = lambda: None
            rows = np.array([self.row.get(id(b), -1) for b in sk.bones])
            self.skeletons.append((sk, np.stack(sk.bone_inverses[:len(sk.bones)]), rows))

    def take(self, clip) -> dict:
        own = [t for t in clip.tracks if t.path in PATHS and id(t.target) in self.row]
        clip.tracks = [t for t in clip.tracks if t.path not in PATHS or id(t.target) not in self.row]
        out = {}
        for path in PATHS:
            tracks = [t for t in own if t.path == path]
            if tracks:
                out[path] = Channels(path, tracks, [self.row[id(t.target)] for t in tracks])
        return out

    def local(self) -> np.ndarray:
        trs = []
        for path, rest in self.rest.items():
            v, w = rest.copy(), np.zeros((len(rest), 1))
            for a, clip in zip(self.actions, self.clips):
                k, c = a.effective_weight, clip.get(path)
                if c is None or k <= 0:
                    continue
                new, had = c.at(a.time), w[c.rows]
                w[c.rows] = had + k
                v[c.rows] = np.where(had > 0, blend(path, v[c.rows], new, k / (had + k)), new)
            part = np.nonzero((w > 0) & (w < 1))[0]
            v[part] = blend(path, v[part], rest[part], 1 - w[part])
            trs.append(v)
        return compose(*trs)

    def pose(self, moved: list) -> None:
        if not self.skeletons:
            return
        m = self.local()
        for node, rel in moved:
            i = self.row.get(id(node))
            if i is not None:
                m[i] = m[i] @ rel
        world = np.concatenate([m, np.array([p.world.matrix for p in self.roots]).reshape(-1, 4, 4)])
        for rows in self.levels:
            world[rows] = world[self.parents[rows]] @ m[rows]
        for sk, inverses, rows in self.skeletons:
            bones = np.empty((len(rows), 4, 4))
            bones[rows >= 0] = world[rows[rows >= 0]]
            for i in np.nonzero(rows < 0)[0]:
                bones[i] = sk.bones[i].world.matrix
            sk.bone_matrices_buffer.data["bone_matrices"] = (bones @ inverses).transpose(0, 2, 1)
            sk.bone_matrices_buffer.update_full()

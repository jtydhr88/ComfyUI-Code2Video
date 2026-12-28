from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

from tests.fixtures_3d import box, cylinder, write_glb

ASSETS = Path(__file__).resolve().parents[1] / "examples" / "media"


def ring(r_out: float, r_in: float, h: float, seg: int = 96):
    a = np.linspace(0, 2 * np.pi, seg, endpoint=False)
    c, s = np.cos(a), np.sin(a)
    pos, nrm, idx = [], [], []

    def quad(p0, p1, p2, p3, n0, n1, n2, n3):
        k = len(pos)
        pos.extend([p0, p1, p2, p3])
        nrm.extend([n0, n1, n2, n3])
        idx.extend([[k, k + 1, k + 2], [k, k + 2, k + 3]])
    for i in range(seg):
        j = (i + 1) % seg
        for y, ny in ((h / 2, 1), (-h / 2, -1)):
            pts = [(r_in * c[i], y, r_in * s[i]), (r_out * c[i], y, r_out * s[i]), (r_out * c[j], y, r_out * s[j]),
                   (r_in * c[j], y, r_in * s[j])]
            if ny > 0:
                pts = pts[::-1]
            quad(*pts, *[(0, ny, 0)] * 4)
        for r, sign in ((r_out, 1), (r_in, -1)):
            pts = [(r * c[i], -h / 2, r * s[i]), (r * c[i], h / 2, r * s[i]), (r * c[j], h / 2, r * s[j]),
                   (r * c[j], -h / 2, r * s[j])]
            if sign < 0:
                pts = pts[::-1]
            quad(*pts, (sign * c[i], 0, sign * s[i]), (sign * c[i], 0, sign * s[i]), (sign * c[j], 0, sign * s[j]),
                 (sign * c[j], 0, sign * s[j]))
    return np.asarray(pos, np.float32), np.asarray(nrm, np.float32), np.asarray(idx, np.uint32).ravel()


def placed(mesh, t=(0, 0, 0), s=(1, 1, 1)):
    p, n, i = mesh
    return p * np.asarray(s, np.float32) + np.asarray(t, np.float32), n, i


def drive_glb(path: Path) -> Path:
    steel, alu, dark, gold = (0.78, 0.79, 0.82, 1), (0.86, 0.87, 0.9, 1), (0.08, 0.09, 0.1, 1), (0.85, 0.62, 0.25, 1)
    parts = [
        ("Base", placed(box(4.0, 0.35, 2.8), (0, 0, 0)), dark, 0.2, 0.55),
        ("Board", placed(box(3.6, 0.06, 2.4), (0, -0.25, 0)), (0.05, 0.32, 0.18, 1), 0.0, 0.6),
        ("Motor", placed(cylinder(64, 0.32, 0.3), (-0.6, 0.32, 0)), steel, 1.0, 0.3),
        ("Platter", placed(ring(1.15, 0.3, 0.04), (-0.6, 0.5, 0)), (0.9, 0.92, 0.96, 1), 1.0, 0.08),
        ("Clamp", placed(ring(0.38, 0.12, 0.06), (-0.6, 0.58, 0)), steel, 1.0, 0.25),
        ("Arm", placed(box(1.9, 0.05, 0.22), (0.75, 0.56, 0.55)), alu, 1.0, 0.3),
        ("Magnet", placed(box(0.7, 0.18, 0.6), (1.45, 0.3, 0.75)), gold, 0.9, 0.35),
        ("Cover", placed(box(4.0, 0.08, 2.8), (0, 0.85, 0)), (0.82, 0.83, 0.86, 1), 1.0, 0.35),
        ("Label", placed(box(2.2, 0.01, 1.3), (0.6, 0.9, -0.3)), (0.2, 0.75, 0.55, 1), 0.0, 0.5),
    ]
    meshes = [{"pos": m[0], "nrm": m[1], "idx": m[2], "color": col, "metallic": me, "roughness": ro, "name": name}
              for name, m, col, me, ro in parts]
    return write_glb(path, meshes)


def write_bench_media_g(folder: Path = ASSETS) -> list[Path]:
    return [drive_glb(folder / "c2v_hard_drive.glb")]


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    for f in write_bench_media_g():
        print(f)

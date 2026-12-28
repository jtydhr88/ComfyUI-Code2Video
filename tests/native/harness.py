from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter

ROOT = Path(__file__).resolve().parents[2]
REFS = ROOT / "tests" / "refs" / "chrome"
GOLDEN = ROOT / "tests" / "golden" / "native"
REF_SIZE = (480, 270)
GOLDEN_SIZE = (320, 180)
OUT = Path(os.environ.get("C2V_HARNESS_OUT", "")) if os.environ.get("C2V_HARNESS_OUT") else None

CLASSES = {
    "geometry": {"ssim": 0.985, "mean": 1.0, "px32": 0.01, "bbox": 1.0},
    "text": {"ssim": 0.97, "mean": 3.5, "bbox": 1.0},
    "effects": {"ssim": 0.98, "mean": 2.0},
    "effects-noise": {"channel_stats": 2.0, "ssim8": 0.97},
    "transition": {"ssim": 0.99},
    "3d": {"ssim": 0.97, "alpha_mean": 1.0, "iou": 0.98},
    "3d-soft": {"ssim": 0.97, "alpha_mean": 1.0, "mean": 1.5},
    "lottie": {"ssim": 0.97, "mean": 1.5, "bbox": 2.0},
    "lottie-text": {"ssim": 0.94, "mean": 3.5, "bbox": 2.0},
}
REFS_MADE_ON = "win32 gpu"
CROSS = {
    "geometry": {"ssim": 0.985, "mean": 2.0, "px32": 0.015, "bbox": 1.0},
    "text": {"ssim4": 0.98, "mean": 3.5, "px32_4": 0.02, "bbox": 3.0},
    "effects": {"ssim4": 0.99, "mean": 2.0, "px32_4": 0.01},
    "effects-noise": CLASSES["effects-noise"],
    "transition": {"ssim4": 0.99, "px32_4": 0.008},
    "3d": CLASSES["3d"],
    "3d-soft": CLASSES["3d-soft"],
    "lottie": CLASSES["lottie"],
    "lottie-text": CLASSES["lottie-text"],
}
GOLDEN_SAME = {"mean": 0.1}
GOLDEN_CROSS = {"mean": 1.8, "px32_4": 0.0025}
GOLDEN_MADE_ON = "win32 gpu"
LOWER = ("ssim", "ssim4", "ssim8", "iou")


def machine() -> str:
    from code2video.render.native.surfaces import default_raster
    return f"{sys.platform} {default_raster()}"


def golden_cross() -> bool:
    return machine() != GOLDEN_MADE_ON


def refs_cross() -> bool:
    return machine() != REFS_MADE_ON


def to_rgb(img: np.ndarray) -> np.ndarray:
    return np.ascontiguousarray(img[..., :3]) if img.shape[-1] == 4 else img


def resize(img: np.ndarray, size: tuple[int, int]) -> np.ndarray:
    if (img.shape[1], img.shape[0]) == size:
        return img
    return np.asarray(Image.fromarray(np.ascontiguousarray(img)).resize(size, Image.BOX))


def luma(img: np.ndarray) -> np.ndarray:
    f = img[..., :3].astype(np.float64)
    return f[..., 0] * 0.299 + f[..., 1] * 0.587 + f[..., 2] * 0.114


def ssim(a: np.ndarray, b: np.ndarray, sigma: float = 1.5) -> float:
    x, y = luma(a), luma(b)
    c1, c2 = (0.01 * 255) ** 2, (0.03 * 255) ** 2
    mx, my = gaussian_filter(x, sigma), gaussian_filter(y, sigma)
    vx = gaussian_filter(x * x, sigma) - mx * mx
    vy = gaussian_filter(y * y, sigma) - my * my
    cxy = gaussian_filter(x * y, sigma) - mx * my
    s = ((2 * mx * my + c1) * (2 * cxy + c2)) / ((mx * mx + my * my + c1) * (vx + vy + c2))
    return float(s.mean())


def content_bbox(img: np.ndarray, bg: np.ndarray | None = None, tol: int = 24):
    rgb = img[..., :3].astype(np.int16)
    ref = rgb[0, 0] if bg is None else bg
    m = np.abs(rgb - ref).max(-1) > tol
    if not m.any():
        return None
    ys, xs = np.nonzero(m)
    return (int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max()))


def iou(a: np.ndarray, b: np.ndarray, tol: int = 24) -> float:
    ma = np.abs(a[..., :3].astype(np.int16) - a[0, 0, :3]).max(-1) > tol
    mb = np.abs(b[..., :3].astype(np.int16) - b[0, 0, :3]).max(-1) > tol
    u = (ma | mb).sum()
    return float((ma & mb).sum() / u) if u else 1.0


@dataclass
class Report:
    cls: str
    metrics: dict
    failed: list = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.failed

    def __str__(self) -> str:
        m = ", ".join(f"{k} {v:.4g}" if isinstance(v, float) else f"{k} {v}" for k, v in self.metrics.items())
        return f"{self.cls}: {m}" + (f"; FAILED {', '.join(self.failed)}" if self.failed else "")


def metrics(a: np.ndarray, b: np.ndarray) -> dict:
    a, b = to_rgb(a), to_rgb(b)
    d = np.abs(a.astype(np.int16) - b.astype(np.int16))
    out = {"mean": float(d.mean()), "max": int(d.max()), "px32": float((d.max(-1) > 32).mean()), "ssim": ssim(a, b)}
    ba, bb = content_bbox(a), content_bbox(b)
    out["bbox"] = float(max(abs(x - y) for x, y in zip(ba, bb))) if ba and bb else (0.0 if ba == bb else 999.0)
    out["iou"] = iou(a, b)
    return out


def shrink(img: np.ndarray, k: int) -> np.ndarray:
    return resize(img, (img.shape[1] // k, img.shape[0] // k))


def coarse(a: np.ndarray, b: np.ndarray, keys) -> dict:
    out = {}
    if "channel_stats" in keys:
        x, y = a.astype(np.float64), b.astype(np.float64)
        out["channel_stats"] = float(max(np.abs(x.mean((0, 1)) - y.mean((0, 1))).max(),
                                         np.abs(x.std((0, 1)) - y.std((0, 1))).max()))
    for k in (4, 8):
        if f"ssim{k}" in keys or f"px32_{k}" in keys:
            sa, sb = shrink(a, k), shrink(b, k)
            out[f"ssim{k}"] = ssim(sa, sb)
            out[f"px32_{k}"] = float((np.abs(sa.astype(np.int16) - sb.astype(np.int16)).max(-1) > 32).mean())
    return out


def check(m: dict, t: dict) -> list:
    return [f"{k} {m[k]:.4g} vs {lim}" for k, lim in t.items() if k in m and (m[k] < lim if k in LOWER else m[k] > lim)]


def compare(native: np.ndarray, ref: np.ndarray, cls: str, size: tuple[int, int] | None = REF_SIZE) -> Report:
    if size:
        native, ref = resize(to_rgb(native), size), resize(to_rgb(ref), size)
    if refs_cross():
        t = CROSS[cls]
    else:
        t = CLASSES[cls]
    m = coarse(native, ref, t) if cls == "effects-noise" else {**metrics(native, ref), **coarse(native, ref, t)}
    return Report(cls, m, check(m, t))


def side_by_side(native: np.ndarray, ref: np.ndarray, path: Path) -> None:
    a, b = to_rgb(ref), to_rgb(native)
    if a.shape != b.shape:
        b = resize(b, (a.shape[1], a.shape[0]))
    d = np.clip(np.abs(a.astype(np.int16) - b.astype(np.int16)) * 4, 0, 255).astype(np.uint8)
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(np.concatenate([a, b, d], axis=1)).save(path)


def assert_close(native: np.ndarray, ref: np.ndarray, cls: str, where: str = "") -> Report:
    r = compare(native, ref, cls)
    if OUT is not None:
        side_by_side(resize(to_rgb(native), REF_SIZE), resize(to_rgb(ref), REF_SIZE),
                     OUT / f"{where.replace(' ', '_') or 'frame'}.png")
    assert r.ok, f"{where}: {r}"
    return r


def ref_manifest() -> dict:
    p = REFS / "manifest.json"
    return json.loads(p.read_text("utf-8")) if p.exists() else {"refs": {}}


def ref_frames(name: str) -> tuple[list[float], list[np.ndarray]] | None:
    entry = ref_manifest()["refs"].get(name)
    if entry is None:
        return None
    imgs = [np.asarray(Image.open(REFS / name / f"{i:02d}.png").convert("RGB")) for i in range(len(entry["times"]))]
    return entry["times"], imgs


def save_refs(name: str, times: list[float], frames: list[np.ndarray], meta: dict) -> None:
    d = REFS / name
    d.mkdir(parents=True, exist_ok=True)
    for i, f in enumerate(frames):
        Image.fromarray(resize(to_rgb(f), REF_SIZE)).save(d / f"{i:02d}.png", optimize=True)
    m = ref_manifest()
    m["refs"][name] = {"times": times, **meta}
    m["refs"] = dict(sorted(m["refs"].items()))
    (REFS / "manifest.json").write_text(json.dumps(m, indent=1) + "\n", encoding="utf-8")


def golden(name: str, frame: int, img: np.ndarray, cross_machine: bool | None = None) -> Report:
    p = GOLDEN / name / f"{frame:04d}.png"
    small = resize(to_rgb(img), GOLDEN_SIZE)
    if not p.exists() or os.environ.get("C2V_UPDATE_GOLDEN") == "1":
        p.parent.mkdir(parents=True, exist_ok=True)
        Image.fromarray(small).save(p)
        return Report("golden", {"written": str(p)})
    ref = np.asarray(Image.open(p).convert("RGB"))
    if not (golden_cross() if cross_machine is None else cross_machine):
        lim = GOLDEN_SAME
    else:
        lim = GOLDEN_CROSS
    m = {**metrics(small, ref), **coarse(small, ref, lim)}
    return Report("golden", m, check(m, lim))


def order_independent(render, frames: list[int], fresh=None) -> list[int]:
    fwd = {f: render(f) for f in frames}
    rev = {f: render(f) for f in reversed(frames)}
    rng = np.random.default_rng(0)
    shuf = {f: render(f) for f in rng.permutation(frames).tolist()}
    new = {f: (fresh or (lambda: render))()(f) for f in frames[:2]}
    bad = [f for f in frames if not (np.array_equal(fwd[f], rev[f]) and np.array_equal(fwd[f], shuf[f]))]
    bad += [f for f in new if not np.array_equal(new[f], fwd[f])]
    return sorted(set(bad))


def flicker(frames: list[np.ndarray]) -> float:
    return max(float(np.abs(a.astype(np.int16) - b.astype(np.int16)).mean()) for a, b in zip(frames, frames[1:]))


def static_region_changes(frames: list[np.ndarray], box: tuple[int, int, int, int]) -> int:
    x0, y0, x1, y1 = box
    first = frames[0][y0:y1, x0:x1].astype(np.int16)
    return max(int(np.abs(f[y0:y1, x0:x1].astype(np.int16) - first).max()) for f in frames[1:])

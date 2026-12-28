import argparse
from pathlib import Path

import numpy as np
from PIL import Image


def lin(x):
    return np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4)


def srgb(x):
    x = np.clip(x, 0, 1)
    return np.where(x <= 0.0031308, x * 12.92, 1.055 * x ** (1 / 2.4) - 0.055)


def load(p: str) -> np.ndarray:
    return np.asarray(Image.open(p).convert("RGB"), np.float32) / 255


def main() -> None:
    p = argparse.ArgumentParser(description="Specular / glossiness textures to glTF metal / roughness: a base colour "
                                            "and a metallic-roughness map (green roughness, blue metalness).")
    p.add_argument("diffuse")
    p.add_argument("specular")
    p.add_argument("glossiness", help="glossiness map (or a roughness map with --roughness)")
    p.add_argument("out_prefix", help="writes <prefix>_base.png and <prefix>_mr.png")
    p.add_argument("--roughness", action="store_true", help="the third map is roughness, not glossiness")
    p.add_argument("--metal-from", type=float, default=0.06, help="specular level (linear) where metal begins")
    p.add_argument("--metal-full", type=float, default=0.41, help="specular level (linear) of full metal")
    a = p.parse_args()
    dif, spec, g = lin(load(a.diffuse)), lin(load(a.specular)), load(a.glossiness)[..., 1]
    if spec.shape != dif.shape:
        spec = lin(np.asarray(Image.open(a.specular).convert("RGB").resize(dif.shape[1::-1]), np.float32) / 255)
    m = np.clip((spec.max(-1) - a.metal_from) / (a.metal_full - a.metal_from), 0, 1)[..., None]
    base = srgb(dif * (1 - m) + spec * m)
    rough = g if a.roughness else 1 - g
    if rough.shape != m.shape[:2]:
        rough = np.asarray(Image.fromarray(rough).resize(m.shape[1::-1]), np.float32)
    mr = np.stack([np.ones_like(rough), rough, m[..., 0]], -1)
    out = Path(a.out_prefix)
    out.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray((base * 255 + 0.5).astype(np.uint8)).save(f"{out}_base.png")
    Image.fromarray((np.clip(mr, 0, 1) * 255 + 0.5).astype(np.uint8)).save(f"{out}_mr.png")
    print(f"{out}_base.png {out}_mr.png metal share {float(m.mean()):.3f} roughness mean {float(rough.mean()):.3f}")


main()

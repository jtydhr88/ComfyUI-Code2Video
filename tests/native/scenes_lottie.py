from __future__ import annotations

import json
import shutil
from pathlib import Path

from tests.native.scenes import Scene, bg, comp, kf, tr

DATA = Path(__file__).parent / "data" / "lottie"
FILES = {
    "lw_gatin": "shapes, Bodymovin 4.0 colours (0..255)",
    "lw_adrock": "masks, precomps, nulls, parenting",
    "lw_starfish": "shape morphs driven by expressions (dropped by both backends)",
    "lw_dalek": "masks, precomps, strokes",
    "la_laugh4": "track mattes, precomps",
    "la_radial_gradient": "radial and linear gradients, mattes, trim paths",
    "la_heart": "embedded PNG image asset",
    "lw_lights": "light rays animated by expressions (dropped by both backends), opacity, gradients",
    "sk_text_tracking": "text layers with a system font, tracking, alignment",
}
QS = (0.1, 0.35, 0.6, 0.85)


def lottie(src, chain=(), **p):
    return {"v": 1, "kind": "lottie", "params": {"src": src, "width": 1, "height": 1, **p}, "chain": list(chain)}


def _put(media: Path, name: str) -> str:
    d = media / "input"
    d.mkdir(parents=True, exist_ok=True)
    if not (d / f"{name}.json").exists():
        shutil.copyfile(DATA / f"{name}.json", d / f"{name}.json")
    return f"input:{name}.json"


def _box(media: Path) -> str:
    from tests.layer_fixtures import write_lottie
    d = media / "input"
    d.mkdir(parents=True, exist_ok=True)
    if not (d / "c2v_lottie_box.json").exists():
        write_lottie(d / "c2v_lottie_box.json", frames=60, fps=30)
    return "input:c2v_lottie_box.json"


def duration(name: str) -> float:
    d = json.loads((DATA / f"{name}.json").read_text("utf-8"))
    return min((d["op"] - d.get("ip", 0)) / d["fr"], 10.0)


def params(media):
    src = _box(media)
    return comp([
        bg("#f4f1ea"),
        lottie(src, [tr(x=0.17, y=0.27)], width=0.3, height=0.5),
        lottie(src, [tr(x=0.5, y=0.27)], width=0.3, height=0.3, fit="cover", loop=False, speed=2),
        lottie(src, [tr(x=0.83, y=0.27)], width=0.3, height=0.45, fit="fill", segment_start=30, segment_end=45),
        lottie(src, [tr(x=0.17, y=0.75)], width=0.3, height=0.45, fit="none",
               frame=kf((0, 0, None), (3, 59, None))),
        lottie(src, [tr(x=0.5, y=0.75, scale=0.4, rotation=20)], width=0.75, height=0.9, speed=0.5),
        lottie(src, [tr(x=0.83, y=0.75)], width=0.3, height=0.45, loop=False, segment_start=10, segment_end=40,
               speed=0.75),
    ], duration=3.0)


def real(name: str):
    def build(media):
        return comp([bg("#ffffff"), lottie(_put(media, name))], duration=round(duration(name), 3))
    return build


SCENES = {
    "z_lottie_params": Scene(params, [0.0, 0.7, 1.5, 2.6], "lottie"),
    **{f"z_lottie_{n}": Scene(real(n), [round(duration(n) * q, 3) for q in QS],
                              "lottie-text" if "text" in n else "lottie",
                              cross_skip="needs Arial Bold, a Windows system font" if n == "sk_text_tracking" else "") for n in FILES},
}

PARITY = {"lottie": ([0.0, 1.0, 2.0, 2.9], "lottie")}

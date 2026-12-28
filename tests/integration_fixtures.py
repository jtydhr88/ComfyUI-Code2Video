import asyncio
import os
from pathlib import Path

import numpy as np
from PIL import Image

from code2video import audiofeatures as af
from code2video.render import Session, backend, native, prepare
from code2video.render.native import thread
from code2video.render.renderer import contact_sheet, edge_noise
from code2video.schema.build import composition, entry, layer
from tests import audio_fixtures as AFX

W, H = 320, 180
BG = layer("background", {"fill": {"type": "linear", "angle": 120, "stops": [[0, "#203060"], [1, "#802040"]]}})


def comp_of(*layers, duration=2.0, fps=30, blur=None):
    c = composition([BG, *layers], width=W, height=H, fps=fps, duration=duration)
    if blur:
        c["canvas"]["motion_blur"] = blur
    return c


def _diff(a, b) -> int:
    return 0 if edge_noise(a, b) else int(np.abs(a.astype(int) - b.astype(int)).max())


def run(name: str, comp: dict, frames: list[int], resolver=None) -> dict[int, np.ndarray]:
    def draw():
        s = native.NativeSession(prepare(comp, resolver=resolver))
        try:
            return {f: s.frame(f) for f in frames}, {f: s.frame(f) for f in reversed(frames)}, []
        finally:
            s.close()

    async def go():
        async with Session(prepare(comp, resolver=resolver)) as s:
            fwd = {f: await s.frame(f) for f in frames}
            rev = {f: await s.frame(f) for f in reversed(frames)}
            return fwd, rev, list(s.page.errors)
    fwd, rev, errors = thread.call(draw) if backend.resolve("auto")[0] == "native" else asyncio.run(go())
    assert not errors, errors
    diffs = {f: _diff(fwd[f], rev[f]) for f in frames}
    assert not any(diffs.values()), f"{name}: forward / reverse differ: {diffs}"
    if os.environ.get("C2V_KEEP"):
        d = Path(os.environ["C2V_KEEP"])
        d.mkdir(parents=True, exist_ok=True)
        fps = comp["canvas"]["fps"]
        Image.fromarray(contact_sheet([fwd[f] for f in frames], [f"{f / fps:.2f}s f{f}" for f in frames])).save(
            d / f"{name}.png")
    return fwd


def lit(img, thr=200) -> int:
    return int((img[..., :3].min(-1) > thr).sum())


def mask(img, rgb, tol=40):
    return np.abs(img[..., :3].astype(int) - np.array(rgb)).max(-1) < tol


def changed(a, b, tol=30) -> int:
    return int((np.abs(a.astype(int) - b.astype(int)).max(-1) > tol).sum())


def click_value(lo: float, hi: float) -> dict:
    sig, _ = AFX.click_track(120, 2.0)
    lv = af.smooth(af.shape(af.band_envelope(sig, AFX.SR, "full"), normalize="global"), 0.0, 0.15)
    vals = [round(float(lo + x * (hi - lo)), 4) for x in lv]
    return entry("audio", {"values": vals, "rate": af.HOP_RATE, "start": 0.0, "rest": lo})

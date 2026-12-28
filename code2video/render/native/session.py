from __future__ import annotations

import re
from contextlib import contextmanager
from pathlib import Path

import numpy as np
import skia

from ...schema.timing import spans
from ..encode import eight
from ..motion_blur import offsets as blur_offsets
from ..prepare import Prepared
from . import compositor
from .code.client import CodeLayers
from .code.store import Store
from .check import message, uncovered
from .errors import NotCovered
from .evaluate import EPOCH, evaluate_frame
from .kinds import load_all
from .paint import color4f
from .surfaces import Raster
from .text import fontbook
from .tree import Scope, build, param_defaults
from .values import has_anim, resolve


def difference(a: np.ndarray, others: list[np.ndarray]) -> dict:
    d = np.max([np.abs(a.astype(np.int16) - o.astype(np.int16)) for o in others], axis=0)
    return {"pixels": int((d.max(-1) > 0).sum()), "max": int(d.max())}


class NativeSession:
    def __init__(self, prep: Prepared, transparent: bool = False, raster: str = "auto", store: Store | None = None):
        load_all()
        self.prepared = prep
        comp = self.composition = prep.composition
        items = uncovered(comp)
        if items:
            raise NotCovered(message(items), items)
        c = comp["canvas"]
        self.width, self.height, self.fps = int(c["width"]), int(c["height"]), float(c["fps"])
        self.frames = round(c["duration"] * c["fps"])
        self.transparent = transparent
        values = param_defaults(comp)
        values.update(prep.options.get("values") or {})
        self.scope = Scope(float(self.width), float(self.height), values, self.fps, px=prep.options.get("px", 1.0))
        self.background = None if transparent else resolve(c.get("background"), 0, values) or "#000"
        self.roots = build(comp.get("layers") or [], self.scope, 0.0, float(c["duration"]), "", None)
        self.raster = Raster(raster)
        self.surface = self.raster.surface(self.width, self.height)
        self.blur = blur_offsets(comp)
        self.layered = any(n.blur for n in self.roots)
        self.blurred: dict[int, list] = {}
        self.films = any((s.layer.get("params") or {}).get("engine") == "blender" for s in spans(comp, on_screen=False, mattes=True))
        self.shutter: list[dict] | None = None
        self.metered: dict | None = None
        self.exposures: dict[tuple, np.ndarray] = {}
        self.store, self.shot, self.code = store, None, CodeLayers(self, store)
        self.ray_layers: list = []
        self.interrupt = None
        self.open = False
        self._rank: dict[int, int] = {}
        self._ranks(self.roots)
        self.solo: int | None = None
        self.cache_static = True
        self._static = None
        self._underlay = None
        self._files = {ref: prep.files[url.lstrip("/")] for ref, url in prep.options.get("media", {}).items()}
        for ref in prep.options.get("fonts", []):
            fontbook.book().add_file(ref, self._files[ref])
        self._vf = {}
        for key, v in prep.options.get("videoFrames", {}).items():
            self._vf[key] = {**v, "path": str(Path(prep.assets["vf"]) / v["url"].split("/vf/", 1)[1])}
        for key, made in prep.drawn.items():
            self._vf[key]["draw"] = made.draw
        self.wanted: list = []
        self.warnings = list(prep.warnings) + ([self.raster.note] if self.raster.note else [])

    @property
    def deep(self) -> bool:
        return self.raster.deep

    @deep.setter
    def deep(self, on: bool) -> None:
        if on != self.raster.deep:
            self.raster.deep, self._underlay = on, None
            self.surface = self.raster.surface(self.width, self.height)

    @contextmanager
    def light(self, on: bool):
        was, self.open = self.open, self.open or on
        try:
            with self.raster.floats(on):
                yield
        finally:
            self.open = was

    def media_path(self, ref: str) -> Path:
        return self._files[ref]

    def video_frames(self, path: str, src: str) -> dict:
        vf = self._vf.get(path) or self._vf.get(re.sub(r"~[a-z]\d+\.0", "", path)) or self._vf.get(src)
        if vf is None:
            raise KeyError(f"no extracted frames for the video at layers[{path}]")
        return vf

    def static_prefix(self) -> int:
        if self._static is None:
            n = 0
            for node in [] if any(r.kind == "adjustment" for r in self.roots) else self.roots:
                if node.startF > 0 or node.endF < self.frames or node.children or not node.impl.static(node) or \
                        has_anim(node.layer.get("params")) or any(e.get("kind") != "transform" or has_anim(
                            e.get("params")) for e in node.chain):
                    break
                n += 1
            self._static = n
        return self._static

    def _ranks(self, nodes) -> None:
        for n in nodes:
            for x in n.order or [n]:
                if x is n:
                    self._rank[id(n)] = len(self._rank)
                else:
                    self._ranks([x])

    def _with_blurred(self, items: list, subs: list) -> list:
        self.blurred = {}
        first = {}
        for lst in subs:
            for it in lst:
                if it.node.blur:
                    self.blurred.setdefault(id(it.node), []).append(it)
                    first.setdefault(id(it.node), it)
        shown = {id(it.node) for it in items}
        extra = [it for k, it in first.items() if k not in shown]
        return sorted(items + extra, key=lambda it: self._rank[id(it.node)]) if extra else items

    def _clear(self, cv: skia.Canvas) -> None:
        cv.clear(skia.ColorTRANSPARENT)
        if self.background:
            cv.drawColor(color4f(self.background))

    def _open_shutter(self, roots: list, vf: float, solo: int | None = None) -> None:
        half, wanted, self.shutter, self.exposures = (self.blur[1] - self.blur[0]) / 2, self.wanted, [], {}
        for o in (self.blur[0] - half, self.blur[-1] + half):
            self.metered, at = {}, max(vf + o, 0.0)
            evaluate_frame(self, roots, vf, solo, at)
            self.shutter.append(self.metered)
        self.metered, self.wanted = None, wanted

    def _evaluated(self, roots: list, vf: float, solo: int | None = None, sub: float | None = None) -> tuple[list, list]:
        subs = [evaluate_frame(self, roots, vf, solo, max(vf + o, 0.0))
                for o in self.blur] if self.layered and self.blur else []
        return subs, evaluate_frame(self, roots, vf, solo, sub)

    def shown(self, n: int):
        for sub in [max(n + o, 0.0) for o in self.blur] if self.blur and not self.layered else [None]:
            subs, items = self._evaluated(self.roots, n, None, sub)
            for it in self._with_blurred(items, subs):
                yield from self.blurred.get(id(it.node), [it])
        self.blurred, self.wanted = {}, []

    def draw(self, vf: float, sub: float | None = None) -> None:
        self.code.plan()
        cv = self.surface.getCanvas()
        cv.resetMatrix()
        k = self.static_prefix() if self.cache_static and self.solo is None else 0
        if k:
            if self._underlay is None:
                self._clear(cv)
                compositor.draw_children(cv, evaluate_frame(self, self.roots[:k], 0), self, self.surface)
                self._underlay = self.surface.makeImageSnapshot()
                self.raster.flush()
            cv.drawImage(self._underlay, 0, 0, skia.SamplingOptions(), skia.Paint(BlendMode=skia.BlendMode.kSrc))
        else:
            self._clear(cv)
        roots, solo = (self.roots[k:], None) if k else (self.roots, self.solo)
        if self.films and self.blur and self.layered:
            self._open_shutter(roots, vf, solo)
        subs, items = self._evaluated(roots, vf, solo, sub)
        self.code.ahead([it for some in (*subs, items) for it in some])
        self._draw_wanted()
        if subs:
            items = self._with_blurred(items, subs)
        compositor.draw_children(cv, items, self, self.surface)
        self.blurred = {}

    def _draw_wanted(self) -> None:
        wanted, self.wanted, epoch = self.wanted, [], EPOCH[0]
        for draw, i in wanted:
            draw(i)
        EPOCH[0] = epoch

    def _frame(self, vf: float, sub: float | None = None) -> np.ndarray:
        self.draw(max(vf, 0.0), sub)
        return self.raster.read(self.surface, straight=self.transparent)

    def frame(self, n: int, alpha: bool | None = None) -> np.ndarray:
        if self.shot:
            self.shot.at = n
        if self.blur and not self.layered:
            acc = None
            if self.films:
                self._open_shutter(self.roots, n, self.solo)
            for o in self.blur:
                f = self._frame(n, max(n + o, 0.0)).astype(np.float32)
                acc = f if acc is None else acc + f
            self.shutter = None
            img = acc / len(self.blur) if self.deep else eight(acc / len(self.blur))
        else:
            img = self._frame(n)
        a = self.transparent if alpha is None else alpha
        return img if a else np.ascontiguousarray(img[..., :3])

    def _passes(self, frames: list[int]) -> tuple[dict, list[dict]]:
        self.code.restart()
        fwd = {f: self.frame(f) for f in frames}
        others = [{f: self.frame(f) for f in reversed(frames)}]
        if self.code.loaded:
            others.append({})
            for f in frames:
                self.code.restart()
                others[1][f] = self.frame(f)
        return fwd, others

    def check_determinism(self, samples: list[int] | None = None) -> dict:
        store, self.code.store = self.code.store, None
        try:
            return self._check(samples)
        finally:
            self.code.store = store
            self.code.restart()

    def _check(self, samples: list[int] | None) -> dict:
        n = self.frames
        frames = samples or sorted({0, n // 4, n // 2, (3 * n) // 4, n - 1})
        fwd, others = self._passes(frames)
        bad = []
        for f in frames:
            diff = difference(fwd[f], [o[f] for o in others])
            if diff["max"]:
                bad.append({"frame": f, **diff})
        report = {"frames": frames, "mismatches": bad, "noise": [], "layers": []}
        if bad:
            for i in range(len(self.roots)):
                self.solo = i
                a, others = self._passes(frames)
                if any(difference(a[f], [o[f] for o in others])["max"] for f in frames):
                    report["layers"].append(i)
            self.solo = None
            report["names"] = [self.roots[i].label() for i in report["layers"]]
        return report

    def close(self) -> None:
        self.code.close()
        for lay in self.ray_layers:
            lay.close()
        for made in self.prepared.drawn.values():
            made.close()
        self.surface = None
        self._underlay = None

from __future__ import annotations

import json
import re
from functools import cached_property
from pathlib import Path
from urllib.parse import unquote

import numpy as np

from ....kinds.core_3d_prepare import _gltf_files
from ... import reuse
from ...blender.find import find_blender
from ...blender.pool import BLENDER
from ...workers import KeptWorker, watched
from ..code.store import Store
from . import lens
from . import light_path as LP
from . import parts as P
from .client import PASS_NAMES, Scene3DLayer, _b64
from .emitter import discs
from .instances import layout
from .pictures import told
from .rc_post import encode, tone
from .rc_scene import loose
from .studio import STUDIO, light

NOT_DRAWN = "toon and unlit shading, matcaps, outlines, the blend option and wireframes are drawn by the pygfx engine; " \
            "blender draws those surfaces as the standard material"
ALWAYS_SHADED = "receive_shadow off has no effect with the blender engine: light that is blocked does not arrive"
FULL = re.compile(r"out[ _]of[ _].*memory", re.I)
GPU_FULL = "the graphics card has no memory left for Blender to draw this scene with. Free the memory that ComfyUI's models take, " \
           "make the scene's models and textures smaller, or draw it with the pygfx engine"


class BlenderLayer(Scene3DLayer):
    exposes = True
    store: Store | None = None
    sprites = staticmethod(discs)

    def __init__(self, params: dict, label: str, media_path, video_frames, values: dict, node_path: str):
        super().__init__(params, label, media_path, video_frames, values, node_path)
        self.made = (params, label, media_path, video_frames, values, node_path)
        self.warnings = [w for w in self.warnings if "drawn as 'pcf'" not in w]
        self.raster: Scene3DLayer | None = None
        self.laid: dict[int, dict] = {}
        self.last: tuple = (None, None)

    @property
    def pool(self) -> KeptWorker:
        return BLENDER

    def beyond(self) -> list[str]:
        return []

    def primitive_desc(self, p: dict, ol: str, files: list, i: int, anim: bool) -> dict:
        return {**super().primitive_desc(p, ol, files, i, anim), "open": p.get("shape") == "plane"}

    def model_desc(self, i: int, p: dict, src: str, files: list) -> dict:
        if i not in self.info:
            ext = Path(src).suffix.lower()
            pos, nrm, idx, col = loose(src, ext)
            geo = {"pos": pos, "nrm": nrm, "idx": idx.astype(np.int32), "uv": np.zeros((len(pos), 2), np.float32),
                   **({} if col is None else {"col": np.insert(col, 3, 1, 1).astype(np.float32)})}
            white = ext == ".obj"
            return {"geo": {k: _b64(v) for k, v in geo.items()}, "color": [1.0 if white else 0.6038273] * 3,
                    "rough": 0.55 if white else 0.6,
                    "inner": P.fit_matrix({"bounds": (pos.min(0), pos.max(0))}, float(p.get("fit") or 0)).tolist()}
        inf, out = self.info[i], {}
        files += [str(Path(src).parent / unquote(u)) for u in _gltf_files(Path(src))] if src.endswith(".gltf") else []
        if p.get("blend_file"):
            out["blend"] = str(self.media_path(p["blend_file"]))
            files.append(out["blend"])
        return {**out, "order": inf["order"], "rest": _b64(np.stack([inf["world"][n] for n in inf["order"]])),
                "prims": inf["prims"], "inner": self.fits[i].tolist()}

    def durations(self, key: str) -> list[float]:
        out = [0.0] * len(self.objects)
        for i, src in self.srcs.items():
            name, clips = self.desc["objects"][i][key], P.clips(src)
            if name.strip():
                at = P.clip_index(clips, name)
                if at is None:
                    have = ", ".join(f"{k}: {c['name']}" for k, c in enumerate(clips)) or "none"
                    raise ValueError(f"{self.desc['objects'][i]['label']}: no animation clip {name!r}; the file has {have}")
                out[i] = clips[at]["duration"]
        return out

    @cached_property
    def lengths(self) -> dict:
        return {"durations": self.durations("animation"), "durations2": self.durations("animation2")}

    def state(self, t: float, w: int, h: int, upload: bool = True) -> dict:
        self.loaded = self.loaded or self.lengths
        st = super().state(t, w, h, upload)
        for i, inf in self.info.items():
            o = st["objects"][i]
            if o["vis"]:
                worlds, trs = self.pose(i, self.cur)
                o["nodes"] = _b64(np.stack([worlds[n] for n in inf["order"]]))
                o["weights"] = {n: np.ravel(v["weights"]).tolist() for n, v in trs.items() if "weights" in v}
        for i, o in enumerate(st["objects"]):
            if o and "inst" in o:
                o["inst"] = self.copies(i, o["inst"])
        for x in (*st["lights"]["lights"], *st["lights"]["rects"]):
            x["only"] = LP.chosen(self.flat, x["only"])
        return {**st, "paths": LP.limits(self.params)}

    def copies(self, i: int, inst: dict) -> dict:
        key = json.dumps(inst, sort_keys=True)
        if key != self.laid.get(i, {}).get("key"):
            m, colours, regions = layout(inst, inst["t"], np.reshape(inst["tmpl"], (4, 4)))
            whole = np.tile([0.0, 0.0, 1.0, 1.0], (len(m), 1))
            self.laid[i] = {"key": key, "m": _b64(m.astype(np.float32)), "regions": _b64(np.float32(whole if regions is None else regions)),
                            "colours": _b64(np.float32(np.ones((len(m), 3)) if colours is None else colours))}
        return self.laid[i]

    def ask(self, op: str, args: dict, frame=None):
        if op == "load":
            return {**self.send(op, args)[0], **self.lengths}, None
        return self.send(op, args, frame)

    def send(self, op: str, args: dict, frame=None):
        if op == "load" and any(o.get("env_map") == STUDIO for o in self.desc["objects"]):
            args = {**args, "studio": _b64(light().astype(np.float32))}
        with BLENDER.lock:
            BLENDER.start()
            return watched(BLENDER, "Blender", op, args, frame, self.interrupt)

    def fault(self, e: Exception) -> Exception:
        first = str(e).split("\n")[0]
        if FULL.search(first) and BLENDER.info.get("device") != "CPU":
            return type(e)(f"{self.label}: {GPU_FULL} ({first}){told(self.desc)}")
        return super().fault(e)

    def warn(self, text: str) -> None:
        if f"{self.label}: {text}" not in self.warnings:
            self.warnings.append(f"{self.label}: {text}")

    def _warn(self, res: dict) -> None:
        if BLENDER.info["device"] == "CPU":
            self.warn("Blender found no graphics card that Cycles can use and draws on the processor, slow")

    def before(self, opened: tuple[float, dict], w: int, h: int) -> dict:
        params, (t, self.params) = self.params, opened
        self.params = {**self.params, "camera": params.get("camera")}
        try:
            return self.state(max(t, 0.0), w, h, False)
        finally:
            self.params = params

    def drawn(self, op: str, t: float, w: int, h: int, opened: tuple | None) -> tuple[np.ndarray, dict]:
        box = {}

        def build():
            before = self.before(opened, w, h) if opened else None
            st = box["st"] = self.state(max(t, 0.0), w, h)
            return {"state": st, "opened": before, "w": w, "h": h, "samples": int(self.params["samples"])}
        _, buf = self._call(op, build, (h, w * 4))
        return buf.reshape(-1).view(np.float32).reshape(h, w, 4).copy(), box["st"]

    @cached_property
    def group(self) -> str:
        try:
            version = find_blender().version
        except FileNotFoundError as e:
            raise self.fault(e) from None
        objects = [{k: v for k, v in o.items() if k != "label"} for o in self.desc["objects"]]
        return Store.key(reuse.renderer(), version, objects, [reuse.content(f) for f in self.files], self.params["samples"])

    def frame(self, t: float, w: int, h: int, opened: tuple[float, dict] | None = None) -> np.ndarray:
        before = self.before(opened, w, h) if opened else None
        st = self.state(max(t, 0.0), w, h, False)
        shown = [o for o in st["objects"] if o and o["vis"]]
        if any(o.get("toon") or o["wire"] for o in shown):
            self.warn(NOT_DRAWN)
        if st["shadows"] and not all(o["recv"] for o in shown):
            self.warn(ALWAYS_SHADED)
        name = Store.key(self.group, w, h, st, before)
        if name != self.last[0]:
            kept = self.store and self.store.get(self.group, name, w, h).result()
            self.last = name, kept[1] if kept else self.render(t, w, h, opened)
            if self.store and not kept:
                self.store.put(self.group, name, {}, self.last[1])
        return self.last[1]

    def linear(self, t: float, w: int, h: int) -> np.ndarray:
        img = self.drawn("frame", t, w, h, None)[0]
        return np.maximum(img[..., :3], 0) / np.maximum(img[..., 3:], 1e-6)

    def render(self, t: float, w: int, h: int, opened: tuple | None) -> np.ndarray:
        img, st = self.drawn("frame", t, w, h, opened)
        seen = (st["lights"]["env_map"] or {}).get("background")
        return finished(img, st, self.drawn("surroundings", t, w, h, opened)[0] if seen else None)

    def passes(self, t: float, w: int, h: int, names=PASS_NAMES, normal_space: str = "world") -> dict:
        if self.raster is None:
            self.raster = Seen(*self.made)
        self.raster.params, self.raster.interrupt = self.params, self.interrupt
        return self.raster.passes(t, w, h, names, normal_space)


class Seen(Scene3DLayer):
    def state(self, t: float, w: int, h: int, upload: bool = True) -> dict:
        st = super().state(t, w, h, upload)
        for o in st["objects"]:
            if o and not o["seen"]:
                o["vis"] = False
        return st


def finished(img: np.ndarray, st: dict, behind: np.ndarray | None) -> np.ndarray:
    import torch
    from ..raycast import api
    dev, post = api().device, st["post"]
    img = torch.from_numpy(img).to(dev)
    rgb, a = img[..., :3].clamp_min(0), img[..., 3:].clamp(0, 1)
    glows = st["bloom"] or st["particles"] or (st["air"] or {}).get("volumes")
    if glows:
        a = torch.maximum(a, rgb.amax(-1, keepdim=True).clamp(max=1))
    if behind is None:
        under, ground = (torch.tensor(post[k], dtype=torch.float32, device=dev) for k in ("under", "background"))
    else:
        under = torch.from_numpy(behind).to(dev)
        ground = torch.cat([encode(under[..., :3]), under[..., 3:]], -1)
    whole = bool(st["bloom"] or st["particles"] or st["camera"]["dof"])
    if whole:
        rgb, a = rgb + under[..., :3] * (1 - a), a + under[..., 3:] * (1 - a)
    rgb = encode(tone(rgb / a.clamp_min(1e-12), post["tone"], post["exposure"])) * a
    img = torch.cat([torch.where(a > 0, rgb, 0), a], -1)
    if not whole:
        img = img + ground * (1 - a)
    if st["camera"]["circle"] is not None:
        img = lens.masked(img, st["camera"])
    return (img.clamp(0, 1) * 255 + 0.5).to(torch.uint8).cpu().numpy()

from __future__ import annotations

import json
import math
from bisect import bisect_right
from dataclasses import dataclass
from itertools import groupby
from typing import Callable

import numpy as np

from ..findings import Finding
from ..render.motion_blur import DEFAULTS, switched
from ..render.native.three_d import scene as S
from ..render.native.three_d.focus import blur_radius
from ..schema.timing import spans
from .scene import mirrorless

DIRECT = ("directional", "point", "spot", "rectArea")
SEEN = 320


@dataclass
class Sample:
    t: float
    camera: int | None
    jumps: int
    eye: np.ndarray
    target: np.ndarray
    fov: float
    blur: tuple[float, float] | None
    lights: list[dict]


def casters(engine: str) -> tuple:
    return DIRECT if engine == "blender" else DIRECT[:3]


def of_kind(lay, kind: str) -> list[dict]:
    return [o for o in lay.objects if o.get("kind") == kind]


def camera_of(it) -> int | None:
    count = len(of_kind(it.node.cache["scene3d"], "camera"))
    return S.camera_index(it.st.params, count) if count else None


def _blur(lay, cam: dict, engine: str, t: float, w: int, h: int) -> tuple[float, float] | None:
    k = min(1.0, SEEN / w)
    depth = lay.passes(t, max(1, round(w * k)), max(1, round(h * k)), ("depth",))["depth"]
    depth = depth[np.isfinite(depth)]
    return (blur_radius(cam, engine, w, float(depth.min())), blur_radius(cam, engine, w, float(depth.max()))) if depth.size else None


def held(v) -> set[float]:
    keys = v["keys"] if isinstance(v, dict) and isinstance(v.get("keys"), list) else []
    inner = v.values() if isinstance(v, dict) else v if isinstance(v, list) else ()
    return {b["t"] for a, b in zip(keys, keys[1:]) if a.get("easing") in ("hold", "step") or a["t"] == b["t"]}.union(*map(held, inner))


def jumps(o: dict, values: dict) -> list[float]:
    def view(t: float) -> list[float]:
        cam = S.camera(*S.eval_object(o, t, values), t, 1.0)
        return [*cam["matrix"], cam["fov"], cam["ortho"] or 0.0]
    return [t for t in sorted(held(o)) if not np.allclose(view(math.nextafter(t, -math.inf)), view(t), rtol=0, atol=1e-4)]


def sample(it, engine: str, seconds: float, at: int | None, jumped: int) -> Sample:
    lay, t, w, h = it.node.cache["scene3d"], max(it.st.ct, 0.0), int(it.st.w), int(it.st.h)
    p, tr = (S.kind_defaults("object3d", "camera"), {}) if at is None else S.eval_object(of_kind(lay, "camera")[at], t, lay.values)
    cam = S.camera(p, tr, t, w / max(h, 1))
    m = np.reshape(cam["matrix"], (4, 4))
    away = np.linalg.norm(np.subtract(S.vec(S.cam_state(p, t).get("target"), (0, 0, 0)), m[:3, 3]))
    lights = [S.eval_object(o, t, lay.values)[0] for o in of_kind(lay, "lights")] or [S.DEFAULT_LIGHTS]
    return Sample(seconds, at, jumped, m[:3, 3], m[:3, 3] - m[:3, 2] * away, float(np.degrees(cam["fov"])),
                  _blur(lay, cam, engine, t, w, h) if cam["dof"] else None, lights)


def changes(shown: Callable[[int], dict], frames: list[int]) -> set[int]:
    out = set()
    for a, b in zip(frames, frames[1:]):
        while shown(a) != shown(b):
            lo, hi = a, b
            while hi - lo > 1:
                mid = (lo + hi) // 2
                lo, hi = (mid, hi) if shown(mid) == shown(a) else (lo, mid)
            out.add(a := hi)
    return out


def _way(points: list[np.ndarray]) -> float:
    return round(float(sum(np.linalg.norm(b - a) for a, b in zip(points, points[1:]))), 2)


def _over(values: list[float]):
    lo, hi = round(min(values), 2), round(max(values), 2)
    return lo if lo == hi else [lo, hi]


def _shot(xs: list[Sample], end: float) -> dict:
    fov, blurs = [round(x.fov, 1) for x in (xs[0], xs[-1])], [x.blur for x in xs if x.blur]
    return {"from": round(xs[0].t, 3), "to": round(end, 3), "camera": xs[0].camera, "position_travels": _way([x.eye for x in xs]),
            "target_travels": _way([x.target for x in xs]), "fov": fov[0] if fov[0] == fov[1] else fov,
            **({"blur_px": {"nearest": round(max(a for a, _ in blurs), 1), "farthest": round(max(b for _, b in blurs), 1)}} if blurs else {})}


def _shots(path: str, known: dict[int, dict[str, Sample]], fps: float, last: float) -> list[dict]:
    rows = [(path in x, (x[path].camera, x[path].jumps) if path in x else None, f / fps, x.get(path)) for f, x in known.items()]
    runs = [list(g) for _, g in groupby(rows, key=lambda r: r[:2])]
    return [_shot([r[3] for r in g], end) for g, end in zip(runs, [g[0][2] for g in runs[1:]] + [last]) if g[0][0]]


def _lamps(xs: list[Sample], shadows: bool, engine: str) -> list[dict]:
    rows = [[lt for p in x.lights for lt in p.get("lights") or []] for x in xs]
    return [{"light": (kind := lt.get("type") or "directional"),
             "intensity": _over([float(r[i].get("intensity", 1.0)) for r in rows if i < len(r)]), "color": lt.get("color") or "#ffffff",
             "casts_shadow": shadows and kind in casters(engine) and lt.get("cast_shadow") is not False} for i, lt in enumerate(rows[0])]


def _fill(x: Sample) -> float:
    return sum(float(p["environment"].get("intensity", 1.0)) for p in x.lights if isinstance(p.get("environment"), dict))


def _surroundings(x: Sample) -> dict | None:
    p = next((p for p in x.lights if p.get("env_maps") or p.get("env_map") or p.get("env_preset", "none") != "none"), None)
    return p and {"env": "panorama" if p.get("env_preset", "none") == "none" else p["env_preset"], "env_intensity": p.get("env_intensity", 1.0),
                  **({"changes_at": [k["t"] for k in p["env_maps"]]} if p.get("env_maps") else {})}


def _motion_blur(comp: dict, node) -> dict | None:
    whole, own = comp["canvas"].get("motion_blur"), switched(node.layer.get("chain"))
    if not whole and not own:
        return None
    return {"of": "this layer" if own else "composition", **{k: {**DEFAULTS, **(whole or {})}[k] for k in ("samples", "shutter")}}


def _judged(facts: dict, shadows: bool, xs: list[Sample], width: int, unseen: list[int], whole: bool) -> list[Finding]:
    where, engine, out = f"3d scene {facts['scene']}", facts["engine"], []
    for i in dict.fromkeys(x.camera for x in xs if x.blur) if whole else ():
        most = max(max(x.blur) for x in xs if x.blur and x.camera == i)
        if most < 1:
            out.append(Finding("warning", next(x.t for x in xs if x.camera == i), where, f"camera {i}: depth of field is on; the largest blur in view "
                               f"is {most:.2f} px (radius, on a layer {width} px wide, engine {engine})", "raise aperture and max_blur, move the focus "
                               "plane away from what should blur, or turn dof off"))
    out += [Finding("warning", None, where, f"camera {i} is connected and never shown", f"a hold key of value {i} on params.camera of the 3D Scene "
                    "cuts to it; or take it out of objects") for i in unseen]
    direct = any(x["light"] in DIRECT for x in facts["lamps"])
    if shadows and not any(x["casts_shadow"] for x in facts["lamps"]) and (direct or engine != "blender"):
        no_area = "" if engine == "blender" else f"rectArea casts none on the {engine} engine; "
        out.append(Finding("warning", None, where, "shadows are on and no lamp casts one", "a directional, spot or point light with cast_shadow on; "
                           f"{no_area}or shadows off"))
    return out


class Survey:
    def __init__(self, session, override: str | None):
        self.s, self.override = session, override
        self.nodes: dict = {}
        self.cameras: dict[int, dict[str, tuple[int | None, int]]] = {}
        self.jumps: dict[tuple[str, int], list[float]] = {}

    def engine(self, it) -> str:
        return self.override or it.st.params["engine"]

    def camera(self, it) -> tuple[int | None, int]:
        at, lay = camera_of(it), it.node.cache["scene3d"]
        if at is None:
            return None, 0
        if (it.node.path, at) not in self.jumps:
            self.jumps[it.node.path, at] = jumps(of_kind(lay, "camera")[at], lay.values)
        return at, bisect_right(self.jumps[it.node.path, at], max(it.st.ct, 0.0))

    def shown(self, f: int) -> dict[str, tuple[int | None, int]]:
        if f not in self.cameras:
            its = {it.node.path: it for it in mirrorless(self.s, f)}
            self.nodes |= its
            self.cameras[f] = {path: self.camera(it) for path, it in its.items()}
        return self.cameras[f]

    def samples(self, frames: list[int], beat: Callable[..., None] | None) -> dict[int, dict[str, Sample]]:
        cut = any(x.layer.get("kind") == "scene3d" and S.cuts(x.layer) for x in spans(self.s.composition))
        at, out = {*frames, *changes(self.shown, [*range(frames[0], frames[-1] + 1)] if cut else frames)}, {}
        for k, f in enumerate(sorted(at), 1):
            if beat:
                beat(f"3D shots, frame {k} of {len(at)}")
            shown = self.shown(f)
            out[f] = {it.node.path: sample(it, self.engine(it), f / self.s.fps, *shown[it.node.path]) for it in mirrorless(self.s, f)}
        return out

    def unseen(self) -> dict[str, list[int]]:
        kept = {path: [json.dumps(o, sort_keys=True) for o in of_kind(it.node.cache["scene3d"], "camera")] for path, it in self.nodes.items()}
        seen = {kept[path][i] for now in self.cameras.values() for path, (i, _) in now.items() if i is not None}
        return {path: [i for i, c in enumerate(cams) if c not in seen] for path, cams in kept.items()}


def survey(prep, frames: list[int], override: str | None, whole: bool, beat: Callable[..., None] | None = None) -> tuple[list[dict], list[Finding]]:
    from ..render.native import NativeSession, thread

    def go():
        s = NativeSession(prep)
        v = Survey(s, override)
        facts, found = [], []
        try:
            known = v.samples(frames, beat)
            unseen = v.unseen() if whole else {}
            for path, it in sorted(v.nodes.items()):
                xs, shadows, engine = [x[path] for x in known.values() if path in x], it.st.params["shadows"] != "off", v.engine(it)
                facts.append({"scene": f"layers[{path}]", "engine": engine, "shots": _shots(path, known, s.fps, (frames[-1] + 1) / s.fps),
                              "lamps": _lamps(xs, shadows, engine), "fill": _over([_fill(x) for x in xs]),
                              "surroundings": _surroundings(xs[0]), "motion_blur": _motion_blur(prep.composition, it.node)})
                found += _judged(facts[-1], shadows, xs, int(it.st.w), unseen.get(path, []), whole)
            return facts, found
        finally:
            s.close()
    return thread.call(go)

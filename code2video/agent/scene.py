from __future__ import annotations

import time
from collections import Counter
from dataclasses import dataclass, field
from typing import Callable

import numpy as np

from ..findings import Finding
from ..render.native.three_d.passes import mirrored
from ..schema.values import resolve_composition
from .client import film_sections, root_composition
from .lit import measure
from .seen import measure as counted
from .work import Place, compositions, film_of

QUERIES = ("objects", "facts", "support", "gap", "inside", "intersections", "camera", "view", "light", "seen", "check")
SAMPLED = ("camera", "view", "light", "seen", "check")
PAIRS = ("gap", "inside")


def has_scene(layers: list) -> bool:
    return any(x.get("kind") == "scene3d" or has_scene(x.get("children") or []) for x in layers)


def _walk(items):
    for it in items:
        yield it
        yield from _walk(it.children)


def live(session, f: int, layer: str | None = None) -> list:
    from ..render.native.evaluate import evaluate_frame
    return [it for it in _walk(evaluate_frame(session, session.roots, float(f))) if it.node.kind == "scene3d" and
            (layer is None or layer in (it.node.path, it.node.layer.get("id"), it.node.layer.get("name")))]


def mirrorless(session, f: int, layer: str | None = None) -> list:
    return [it for it in live(session, f, layer) if not mirrored(it.node.layer)]


class Scenes:
    def __init__(self, session, layer: str | None = None):
        self.s, self.layer = session, layer
        self.queries: dict = {}

    def at(self, f: int):
        from ..render.native.three_d.client import Scene3DLayer
        from ..render.native.three_d.query import SceneQuery
        its = live(self.s, f, self.layer)
        paths = {it.node.path for it in its}
        for p in [p for p in self.queries if p not in paths]:
            del self.queries[p]
        out = []
        for it in its:
            n = it.node
            if n.path not in self.queries:
                lay = Scene3DLayer({**n.defaults, **(n.layer.get("params") or {})}, f"3d scene layer {n.label()}",
                                   self.s.media_path, self.s.video_frames, n.scope.values, n.path)
                self.queries[n.path] = SceneQuery(lay)
            q = self.queries[n.path]
            q.layer.params = it.st.params
            out.append((n, it.st.ct, q.at(it.st.ct, int(it.st.w), int(it.st.h))))
        return out


def frames_of(comp: dict, offset: float, at: list[float] | None = None, span: tuple[float, float] | None = None,
              section: str | None = None, step: float | None = None) -> list[int]:
    fps, dur = float(comp["canvas"]["fps"]), float(comp["canvas"]["duration"])
    last = max(int(round(dur * fps)) - 1, 0)
    if at:
        return sorted({min(max(int(round((t - offset) * fps)), 0), last) for t in at if -1e-6 <= t - offset < dur})
    from .sections import resolve
    lo, hi = resolve(comp, section) or (0.0, dur)
    if span:
        lo, hi = max(span[0] - offset, 0.0), min(span[1] - offset, dur)
        if lo >= hi:
            return []
    step = max(1, int(round((step or 2 / fps) * fps)))
    return list(range(int(round(lo * fps)), min(int(round(hi * fps)), last + 1), step))


def answer(snap, what: str, names: list[str], tol) -> list:
    if what == "objects":
        return [snap.objects()]
    if what == "intersections":
        return [snap.intersections(tol)]
    if what == "camera":
        return [snap.camera()]
    if what in PAIRS:
        return [getattr(snap, what)(names[0], names[1])]
    fn = {"facts": snap.facts, "support": lambda n: snap.support(n, tol), "view": snap.view}[what]
    return [fn(n) for n in names]


def units(snap) -> list[tuple[str, bool]]:
    from ..render.native.three_d.query import UNCHECKED
    out = []
    for j in range(len(snap.layer.flat)):
        k = snap.kind(j)
        if k in UNCHECKED or k in ("camera", "lights", "emitter"):
            continue
        name = (snap.cur["params"][j] or {}).get("name")
        if not name or any((snap.cur["params"][x] or {}).get("name") == name for x in range(j)):
            continue
        if not snap.holds_room(j) and any(g == j or snap._under(g, j) for g in snap.geo if snap.kind(g) not in UNCHECKED):
            out.append((name, snap.layer.parent[j] < 0))
    return out


@dataclass
class Moment:
    t: float
    near: bool
    rests: bool
    size: float
    index: int
    world: np.ndarray
    shapes: dict


def _volume(world: np.ndarray) -> float:
    return abs(float(np.linalg.det(world[:3, :3])))


def _shape(snap, j: int) -> tuple:
    return tuple(snap.okeys[g] for g in snap.geo if g == j or snap._under(g, j))


@dataclass
class Hovering:
    moments: dict[str, list[Moment]] = field(default_factory=dict)
    frames: list[tuple[set, list]] = field(default_factory=list)

    def frame(self, snap) -> None:
        self.frames.append(({g for j in snap.geo for g in (j, *snap.above(j))}, snap.cur["worlds"]))

    def note(self, snap, t: float, n: str, r: dict, near: bool, rests: bool) -> None:
        i = snap.index(n)
        under = [i] if r["gap"] is None else [i, snap.index(r["on"])]
        self.moments.setdefault(n, []).append(
            Moment(t, near, rests, r["size"], i, snap.cur["worlds"][i], {j: _shape(snap, j) for j in under}))

    def open(self, snap) -> list[tuple[str, bool]]:
        out = []
        for n, ms in self.moments.items():
            if ms[-1].rests or not any(m.near for m in ms) or not _shape(snap, ms[-1].index):
                continue
            if any(_shape(snap, j) != was for j, was in ms[-1].shapes.items()):
                out.append((n, snap.layer.parent[ms[-1].index] < 0))
        return out

    def told(self, n: str) -> set[float]:
        full = max(m.size for m in self.moments[n])
        ms = [m for m in self.moments[n] if m.size > 0.01 * full]
        i, there = ms[0].index, [w[ms[0].index] for g, w in self.frames if ms[0].index in g]
        volumes = Counter(f"{v:.3g}" for w in reversed(there) if (v := _volume(w)) > 0).most_common(1)
        usual = float(volumes[0][0]) if volumes else 0.0
        if any(m.rests and _volume(m.world) <= usual * 1.01 for m in ms):
            return set()
        held = {a[i].tobytes() for (g, a), (h, b) in zip(self.frames, self.frames[1:]) if i in g and i in h and (a[i] == b[i]).all()}
        near = [m for m in ms if m.near]
        if still := {m.t for m in near if m.world.tobytes() in held}:
            return still
        if any(not m.near and not m.rests and _volume(m.world) >= usual * 0.99 for m in ms):
            return set()
        return {m.t for m in near if abs(_volume(m.world) - usual) <= 0.01 * usual} or {m.t for m in near}


def hover(snap, n: str, top: bool) -> tuple[dict, bool, bool, list[tuple]]:
    r = snap.support(n)
    tol, gap = r["tolerance"], r["gap"]
    near = gap is not None and tol < gap <= max(r["height"], tol)
    held = near and not top and bool(snap.touching(n, tol))
    near = near and not held
    return r, near, held or gap is not None and gap <= tol, [
        ("floats" if top else "apart", n, gap, f"{n!r} floats {gap:.4g} above {r['on']!r} (lowest point at {r['lowest']}, tolerance "
         f"{tol:.3g})" + ("" if top else " and touches nothing else in its group"), (n, r["on"]))] if near else []


def placement(snap, note: Callable[..., None] | None = None) -> list[tuple]:
    out = []
    for n, top in units(snap):
        r, near, rests, found = hover(snap, n, top)
        if note:
            note(n, r, near, rests)
        out += found
        tol, gap = r["tolerance"], r["gap"]
        if not top or gap is None:
            continue
        if gap < -tol and not snap.joined(snap.index(n), snap.index(r["on"])):
            out.append(("sinks", n, -gap, f"{n!r} sinks {-gap:.4g} into {r['on']!r} at {r['at']} (tolerance "
                                         f"{tol:.3g})", (n, r["on"])))
        leans = (r["centre_outside"] or 0) > 0.1 * r["size"]
        if not r["stands"] and not leans:
            continue
        if (r["overhang"] or 0) > tol:
            out.append(("overhangs", n, r["overhang"], f"{n!r} rests on {', '.join(map(repr, r['resting_on']))} "
                                                      f"and reaches {r['overhang']:.4g} past its edge", (n, *r["resting_on"])))
        if leans:
            out.append(("tips", n, r["centre_outside"], f"{n!r} rests on {', '.join(map(repr, r['resting_on']))} "
                                                       f"with its centre {r['centre_outside']:.4g} outside the "
                                                       "area it touches (it would tip over)", (n, *r["resting_on"])))
    for x in snap.intersections():
        if x["joined"]:
            continue
        out.append(("intersects", f"{x['a']}|{x['b']}", x["depth"], f"{x['a']!r} and {x['b']!r} intersect, "
                    f"{x['depth']:.4g} deep at {x['at']} ({x['points_inside']} points inside, tolerance "
                    f"{x['tolerance']:.3g})", (x["a"], x["b"])))
    return out


def camera_issues(snap) -> list[tuple]:
    c = snap.camera()
    out = []
    if c["inside"]:
        out.append(("inside", c["inside"], c["clearance"]["distance"], f"the camera is inside {c['inside']!r}", (c["inside"],)))
    if c["clipped"] > 0:
        objs = ", ".join(map(repr, c["clipped_objects"]))
        out.append(("clipped", objs, c["nearest"]["depth"], f"the near plane ({c['near']:g}) cuts {objs}: nearest "
                                                            f"{c['nearest']['depth']:.4g} along the view, "
                                                            f"{c['clipped']:.0%} of the frame", tuple(c["clipped_objects"])))
    return out


LOWER = "lower it onto the surface (its gap is measured from the real mesh)"
FIXES = {"floats": LOWER, "apart": LOWER,
         "sinks": "raise it to the surface", "overhangs": "move it inside the surface it stands on",
         "tips": "turn or move it so its weight is over what it touches",
         "intersects": "move one of them apart", "inside": "move the camera out of the object",
         "clipped": "move the camera back or lower near"}


def check(comp: dict, prep, frames: list[int], offset: float = 0.0, layer: str | None = None,
          placements: int = 8, beat: Callable[..., None] | None = None) -> tuple[list, dict]:
    from ..render.native import NativeSession, thread
    fps = float(comp["canvas"]["fps"])

    def go():
        s = NativeSession(prep)
        sc = Scenes(s, layer)
        hits: dict = {}
        seen: dict = {}
        hovering: dict[str, Hovering] = {}
        stats = {"samples": 0, "placement_checks": 0, "seconds": 0.0}
        t0 = time.monotonic()
        try:
            for k, f in enumerate(frames, 1):
                if beat:
                    beat(f"3D placement, frame {k} of {len(frames)}")
                for node, _, snap in sc.at(f):
                    t = offset + f / fps
                    issues = camera_issues(snap)
                    keys, hv = seen.setdefault(node.path, []), hovering.setdefault(node.path, Hovering())
                    hv.frame(snap)
                    if snap.key not in keys and len(keys) < placements:
                        keys.append(snap.key)
                        issues += placement(snap, lambda *a: hv.note(snap, t, *a))
                        stats["placement_checks"] += 1
                    elif snap.key not in keys:
                        for n, top in hv.open(snap):
                            r, near, rests, found = hover(snap, n, top)
                            hv.note(snap, t, n, r, near, rests)
                            issues += found
                    for kind, who, *told in issues:
                        hits.setdefault((node.path, kind, who), []).append((t, *told))
                stats["samples"] += 1
        finally:
            s.close()
        stats["seconds"] = round(time.monotonic() - t0, 1)
        for (path, kind, who), xs in list(hits.items()):
            if kind in ("apart", "floats"):
                at = hovering[path].told(who)
                hits[path, kind, who] = [x for x in xs if x[0] in at]
        return {k: xs for k, xs in hits.items() if xs}, stats
    hits, stats = thread.call(go)
    same: dict = {}
    for (path, kind, _), xs in hits.items():
        t0, t1 = xs[0][0], xs[-1][0]
        worst = max(xs, key=lambda x: x[1])
        span = f"{t0:.2f}-{t1:.2f} s, " if t1 > t0 else ""
        same.setdefault((kind, span, *worst[1:]), []).append((t0, path))
    out = [Finding("warning", min(at)[0], "3d scene " + ", ".join(f"layers[{p}]" for _, p in sorted(at)),
                   span + msg if len(at) == 1 else msg, FIXES[kind], kind, objects, amount)
           for (kind, span, amount, msg, objects), at in same.items()]
    out.sort(key=lambda x: (x.t, x.where))
    return out, stats


def query(comps: list[tuple[dict, float, str]], what: str, names: list[str] = (), *, resolver=None,
          at: list[float] | None = None, span: tuple[float, float] | None = None,
          section: str | None = None, step: float | None = None, layer: str | None = None,
          tolerance: float | None = None, beat: Callable[..., None] | None = None) -> list[dict]:
    from ..media import MediaResolver
    from ..render.native import NativeSession, thread
    from ..render.prepare import prepare
    if what in PAIRS and len(names) != 2:
        raise ValueError(f"{what} takes two names")
    if what in ("facts", "support", "view") and not names:
        raise ValueError(f"{what} takes one or more names (name, name/part, name@marker or name@x,y,z)")
    out: list[dict] = []
    step = step or (1.0 if what in ("light", "seen") else None)
    for comp, off, title in comps:
        frames = frames_of(comp, off, at, span, section, step)
        if not frames:
            continue
        prep = prepare(comp, resolver=resolver or MediaResolver(allow_files=False))
        if what == "check":
            found, stats = check(comp, prep, frames, off, layer, beat=beat)
            out.append({"section": title, "stats": stats, "findings": found})
            continue
        fps = float(comp["canvas"]["fps"])
        every, count = what in SAMPLED or at or step, round(float(comp["canvas"]["duration"]) * fps)

        def head(node, f: int, ct: float) -> dict:
            return {"t": round(off + f / fps, 3), **({"section": title} if title else {}), "layer": node.path, "layer_time": round(ct, 3)}

        def go():
            s = NativeSession(prep)
            sc, last = Scenes(s, layer), {}
            try:
                for k, f in enumerate(frames, 1):
                    if beat:
                        beat(f"3D facts, frame {k} of {len(frames)}")
                    if what == "light":
                        out.extend({**head(it.node, f, it.st.ct), "result": measure(it.node.cache["scene3d"], names, max(it.st.ct, 0.0),
                                                                                    int(it.st.w), int(it.st.h))} for it in mirrorless(s, f, layer))
                        continue
                    if what == "seen":
                        near = [{it.node.path: it.st.ct for it in live(s, x, layer)} for x in (f - 1, f + 1) if 0 <= x < count]
                        out.extend({**head(it.node, f, it.st.ct), "result": counted(
                            it.node.cache["scene3d"], max(it.st.ct, 0.0), int(it.st.w), int(it.st.h),
                            [at[it.node.path] for at in near if it.node.path in at])} for it in mirrorless(s, f, layer))
                        continue
                    for node, ct, snap in sc.at(f):
                        if not every and last.get(node.path) == snap.key:
                            continue
                        last[node.path] = snap.key
                        out.extend({**head(node, f, ct), "result": r} for r in answer(snap, what, names, tolerance))
            finally:
                s.close()
        thread.call(go)
    return out


def film_compositions(wf: dict, place: Place, node: str | None = None) -> list[tuple[dict, float, str]]:
    parts = [] if node else film_sections(wf)
    parts = parts or [(root_composition(wf, node),) * 2 + ("",)]
    film = film_of(wf, place, parts[0][1])
    out, t = [], 0.0
    for comp, (use, _, title) in zip(compositions(film.wf, place, [c for _, c, _ in parts]), parts):
        out.append(({**comp, "params": resolve_composition(comp, film.values(use))[0]["params"]}, t, title))
        t += float(comp["canvas"]["duration"])
    return out


def add_arguments(p) -> None:
    p.add_argument("query", choices=QUERIES, help="objects | facts NAME.. | support NAME.. | gap A B | inside A B | "
                                                  "intersections | camera | view REF.. | light [NAME..] | seen | check")
    p.add_argument("names", nargs="*", help="object names; name/part for a glTF part, name@marker or name@x,y,z "
                                            "for a point (view)")
    p.add_argument("--at", help="composition (film) seconds, separated by commas")
    p.add_argument("--range", help="START-END seconds")
    p.add_argument("--section", help="scenes of the top-level Sequence (as check)")
    p.add_argument("--step", type=float, help="seconds between samples (default 2 frames; light and seen 1 s)")
    p.add_argument("--layer", help="only this 3D Scene layer: its id, name or path")
    p.add_argument("--tolerance", type=float, help="contact / intersection tolerance in scene units (default 1 %% of "
                                                   "the object's size)")

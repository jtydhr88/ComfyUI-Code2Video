from __future__ import annotations

import base64
import io
import re
import shlex
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

from ..agent import brief as briefs
from ..agent import review, scene, sections, video, work
from ..agent.client import film_sections, root_composition
from ..agent.lit import MEANS
from ..agent.listen import measured, of_mix
from ..agent.workflow import render_engine
from ..audiofeatures import from_comfy_audio
from ..media import MediaResolver
from ..nodes.common import norm_src
from ..preview.fields import alike
from ..preview.prompt import DescribeError
from ..render.audio import resampled
from ..render.backend import PER_SCENE, drawn_with
from . import films, jobs, regions, scope, server
from .editing import broken, of_section, ordered, structure, told, usable

SIDE = 1568
PER_SHEET = 24
IMAGES = 4
HEAD = 16
NODES = re.compile(r"\bnodes? ((?:[^\s,]+, )*[^\s,]+)")


def jpeg(img: Image.Image, **how) -> dict:
    img = img.convert("RGB")
    img.thumbnail((SIDE, SIDE), Image.LANCZOS)
    out = io.BytesIO()
    img.save(out, "JPEG", **{"quality": 88, **how})
    return {"data": base64.b64encode(out.getvalue()).decode(), "mime": "image/jpeg"}


def sheet(frames: list[tuple[float, np.ndarray]]) -> dict:
    h, w = frames[0][1].shape[:2]

    def width(cols: int) -> float:
        rows = -(-len(frames) // cols)
        return min((SIDE - 4) / cols - 4, ((SIDE - 4) / rows - 4) * w / h)
    cols = max(range(1, len(frames) + 1), key=width)
    return jpeg(video.sheet(frames, cols=cols, thumb=max(16, int(width(cols)))))


def _pixels(crop: list[float], canvas: dict) -> tuple[int, int, int, int]:
    if len(crop) != 4 or not (0 <= crop[0] < crop[2] <= 1 and 0 <= crop[1] < crop[3] <= 1):
        raise ValueError(f"crop is [x0, y0, x1, y1], fractions of the frame from its top left corner with x0 < x1 and y0 < y1, got {crop}")
    x, y = ([min(int(a * size + 1e-6), size - 1), max(int(np.ceil(b * size - 1e-6)), int(a * size + 1e-6) + 1)]
            for a, b, size in ((crop[0], crop[2], canvas["width"]), (crop[1], crop[3], canvas["height"])))
    return x[0], y[0], x[1], y[1]


def _fit(box: tuple[int, int, int, int], canvas: dict, count: int) -> tuple[int, int]:
    w, h = box[2] - box[0], box[3] - box[1]
    if w > SIDE or h > SIDE:
        across, down = (1 if size <= SIDE else (SIDE - 1) * 1000 // size / 1000 for size in (canvas["width"], canvas["height"]))
        raise ValueError(f"crop is {w} x {h} pixels of this film, and up to {SIDE} x {SIDE} are shown pixel for pixel: take at most "
                         f"{across:g} of its width and {down:g} of its height")
    cols, rows = max((SIDE - 4) // (w + 4), 1), max((SIDE - 4) // (h + 4 + HEAD), 1)
    if cols * rows == 1 or w + 8 > SIDE or h + 8 + HEAD > SIDE:
        cols = rows = 1
    if count > cols * rows * IMAGES:
        raise ValueError(f"{count} moments asked: at most {cols * rows * IMAGES} of a crop of {w} x {h} pixels in one call")
    return cols, rows


def _cut(frames: list[tuple[float, np.ndarray]], cols: int, rows: int) -> list[dict]:
    each = cols * rows
    groups = [frames[i:i + each] for i in range(0, len(frames), each)]
    return [jpeg(Image.fromarray(g[0][1]) if len(g) == 1 else video.sheet(g, cols=min(cols, len(g)), thumb=g[0][1].shape[1], head=HEAD),
                 quality=95, subsampling=0) for g in groups]


def _span(a: dict) -> tuple[float, float] | None:
    r = a.get("range")
    if r is None:
        return None
    if len(r) not in (1, 2) or len(r) == 2 and not r[0] < r[1]:
        raise ValueError("range is [start, end] in seconds, or [t] for one moment of a scene question")
    return r[0], r[-1]


def _brief(film: films.Film) -> dict | None:
    b = film.brief()
    return None if b is None else briefs.read(b, lambda name: MediaResolver(allow_files=False).resolve(norm_src(name)))


def _parts(wf: dict, place, section: str | None, span: tuple[float, float] | None) -> list[tuple[dict | None, tuple | None]]:
    if section is not None or not film_sections(wf):
        return [(None, span)]
    out = []
    for p in work.film_parts(wf, place):
        if span is None:
            out.append((p, None))
        elif span[0] < p["end"] and span[1] > p["start"]:
            out.append((p, (max(span[0] - p["start"], 0.0), min(span[1], p["end"]) - p["start"])))
    if not out:
        raise ValueError(f"range {span[0]:g}-{span[1]:g} s is outside the film")
    return out


def compared(brief: dict | None, measures: dict | None, untaken: str) -> dict:
    kind = review.kind_of(brief)
    if kind is None:
        asked = (brief or {}).get("category")
        return {"not_compared": f"no human pieces of the category {asked!r} are measured; measured: {', '.join(review.KINDS)}" if asked else
                "the brief names no category"}
    unseen, other = review.uncompared(measures, kind, untaken), review.right_kind(measures, kind)
    human = review.human_range(kind, unseen)
    return {"kind": kind, **({"category_for_this_length": other} if other else {}),
            **({"human_pieces": human, "outside_what_human_pieces_do": review.outside(measures, kind)} if human else {}),
            **({"not_compared": unseen} if unseen else {})}


def compared_looks(brief: dict | None, looks: list[dict] | None, untaken: str, undrawn: str) -> dict:
    drawn = looks and all("measures" in x for x in looks)
    return compared(brief, review.measures_of_looks(looks) if drawn else None, untaken if drawn else undrawn)


def _joined_sound(wf: dict, place) -> dict | None:
    link = next((v for n in wf.values() if n["class_type"] == "ConcatenateVideo" and isinstance(v := n["inputs"].get("complete_audio"), list)), None)
    if link is None:
        return None
    try:
        audio, = place.described(wf, [link])
    except RuntimeError:
        return None
    signal, rate = from_comfy_audio(audio)
    return {"film": measured(resampled(signal, rate))}


def of_part(out: dict, wf: dict, part: str | None) -> dict:
    if part is not None and any("by_part" in f["result"] for f in out.get("facts") or []):
        return {**out, "facts": regions.of_part(out["facts"], part)}
    if part is None or "findings" not in out:
        return out
    mine = scope.told_on(wf, part)
    found = [f for f in out["findings"] if f["level"] == "error" or not (
        on := wf.keys() & {k for m in NODES.finditer(f["where"]) for k in m[1].split(", ")}) or on & mine]
    return {**out, "clean": not any(f["level"] in ("error", "warning") for f in found), "findings": found}


def checked(film: films.Film, wf: dict, a: dict, job: jobs.Job) -> dict:
    return (ask_scene if a.get("scene") else check)(film, wf, a, job)


def check(film: films.Film, wf: dict, a: dict, job: jobs.Job) -> dict:
    try:
        return _check(film, wf, a, job)
    except RuntimeError as e:
        if not isinstance(e.__cause__, DescribeError):
            raise
        wrong = [f for f in structure(of_section(wf, a.get("section")))["findings"] if f["level"] == "error"]
        if not wrong:
            raise
        return {"clean": False, "findings": wrong, "looked_at": []}


def _check(film: films.Film, wf: dict, a: dict, job: jobs.Job) -> dict:
    place, section, span = server.place(film.name, job), a.get("section"), _span(a)
    if span and span[0] == span[1]:
        raise ValueError("range is [start, end] in seconds")
    brief, found, seen, whole = _brief(film), [], [], section is None and span is None
    bad = broken(wf, section)
    if bad:
        return {"clean": False, "findings": [f.to_json() for f in bad], "looked_at": []}
    for part, cut in _parts(wf, place, section, span):
        name = str(part["n"]) if part else section
        beat, head = place.beat, f"section {part['n']} ({part['name']}), " if part else ""
        place.beat = lambda text=None, prompt=None: job.beat(text and head + text, prompt)
        done = work.check(wf, place, section=name, span=cut, brief=brief, step=a.get("step", 0.25))
        place.beat = beat
        at = {"section": part["n"]} if part else {}
        found += told([f.to_json() for f in done.findings], part and part["n"])
        info = {**at, "seconds": round(done.seconds, 1)}
        if done.composition is not None:
            info["scenes"] = [{k: s[k] for k in ("n", "name", "start", "end")} for s in sections.sections(done.composition)]
        if done.look is not None:
            info |= {"frames": done.look.samples, "backend": done.look.backend, "motion": done.look.motion,
                     "measures": done.look.measures, **{k: v for k, v in (("three_d", done.look.three_d), ("sound", done.look.sound)) if v}, "duration": float(done.composition["canvas"]["duration"])}
            if cut is None:
                work.save_check(done, film.folder / f"section-{name}" if name else film.folder)
        seen.append(info)
    joined = _joined_sound(wf, place) if whole else None
    if joined:
        found += [f.to_json() for f in of_mix(joined["film"])]
    if whole:
        found += [f.to_json() for f in alike(work.form(wf, place))]
    found = ordered(found, wf)
    out = {"clean": not any(f["level"] in ("error", "warning") for f in found), "findings": found, "looked_at": seen, **({"sound": joined} if joined else {})}
    out |= compared_looks(brief, seen if whole else None, "c2v_check does not measure it, c2v_render does",
                          "the film has errors and was not drawn" if whole else
                          "only a part of the film was looked at, call c2v_check without part, section and range")
    if whole:
        film.put("check.json", {"version": films.version(wf), **out})
    return out


def ask_scene(film: films.Film, wf: dict, a: dict, job: jobs.Job) -> dict:
    what, *names = shlex.split(a["scene"])
    if what not in scene.QUERIES:
        raise ValueError(f"scene {what!r}: ask {', '.join(scene.QUERIES)}")
    usable(wf, a.get("section"))
    place, span, section = server.place(film.name, job), _span(a), a.get("section")
    comps, nodes = scene.film_compositions(wf, place), [comp for _, comp, _ in film_sections(wf)] or [root_composition(wf)]
    if film_sections(wf) and section is not None:
        at = nodes.index(work.target(wf, None, section)[0])
        comps, nodes, section = [(comps[at][0], 0.0, comps[at][2])], [nodes[at]], None
    if what in ("light", "seen"):
        comps = [(drawn_with(c, render_engine(wf, node) or PER_SCENE), *rest) for (c, *rest), node in zip(comps, nodes)]
    moment = [span[0]] if span and span[0] == span[1] else None
    out = []
    for comp, node in zip(comps, nodes):
        with place.naming_nodes(wf, node):
            made = scene.query([comp], what, names, resolver=place.resolver, at=moment, span=None if moment else span,
                               section=section, step=a.get("step"), beat=job.beat)
            if what == "seen":
                at = place.node_at(wf, node)
                made = [{**r, "result": regions.by_part(r["result"], regions.owners(wf, at, r["layer"]))} for r in made]
        out += [{**r, "findings": place.on_nodes(wf, node, r["findings"])} if "findings" in r else r for r in made]
    if what != "check":
        means = {"light": MEANS, "seen": regions.MEANS}.get(what)
        return {"facts": out, **({"means": means} if means else {})}
    return {"clean": not any(r["findings"] for r in out),
            "findings": [{**f.to_json(), **({"section": r["section"]} if r["section"] else {})} for r in out for f in r["findings"]],
            "looked_at": [r["stats"] for r in out]}


def _moments(a: dict, start: float, end: float, asked: bool) -> list[float]:
    times = list(a.get("times") or [])
    for t in a.get("strip") or []:
        times += video.strip_times(t, 0.5, 8)
    for move in a.get("moves") or []:
        if len(move) != 2 or not move[0] < move[1]:
            raise ValueError(f"moves: a movement is [first second, last second], got {move}")
        times += [round(move[0] + (move[1] - move[0]) * k / 7, 3) for k in range(8)]
    if a.get("n") or asked and not times:
        times += [round(start + t, 3) for t in video.even_times(end - start, a.get("n") or 16)]
    return sorted(set(times))


def _asked(wf: dict, place, a: dict) -> list[tuple[dict | None, list[float]]]:
    parts, section = work.film_parts(wf, place), a.get("section")
    if not parts:
        start, end = 0.0, 0.0
        if section is not None or a.get("n"):
            comp = work.compositions(wf, place, [work.target(wf)[0]])[0]
            start, end = sections.resolve(comp, section) or (0.0, float(comp["canvas"]["duration"]))
        return [(None, _moments(a, start, end, section is not None))]
    if section is not None:
        path = work.target(wf, None, section)[0]
        part = next(p for p in parts if p["path"] == path)
        part = {**part, "start": 0.0, "end": part["end"] - part["start"]}
        return [(part, _moments(a, 0.0, part["end"], True))]
    times, last = _moments(a, 0.0, parts[-1]["end"], True), parts[-1]
    return [(p, at) for p in parts if (at := [t for t in times if p["start"] <= t < p["end"] or p is last and t >= p["end"]])]


def _open(path: Path, full: bool, crop: tuple | None = None) -> np.ndarray:
    with Image.open(path) as im:
        if crop:
            return np.asarray(im.crop(crop).convert("RGB"))
        im = im.convert("RGB")
        if not full:
            im.thumbnail((SIDE // 2, SIDE // 2), Image.LANCZOS)
        return np.asarray(im)


def frames(film: films.Film, wf: dict, a: dict, job: jobs.Job) -> dict:
    usable(wf, a.get("section"))
    place = server.place(film.name, job)
    asked = _asked(wf, place, a)
    count = sum(len(t) for _, t in asked)
    if a.get("each") and count > IMAGES - 1:
        raise ValueError(f"each returns full frames of at most {IMAGES - 1} moments, {count} asked: name them in times")
    if count > PER_SHEET * IMAGES:
        raise ValueError(f"{count} moments asked: at most {PER_SHEET * IMAGES} in one call")
    crop = a.get("crop")
    if crop is not None:
        if a.get("each"):
            raise ValueError("each returns whole frames and crop a region of them pixel for pixel: give one of them")
        if not count:
            raise ValueError("crop shows a region at moments you name: give times, moves, strip or n with it")
        path = next((p["path"] for p, _ in asked if p), None) or work.target(wf, None, a.get("section"))[0]
        canvas = work.compositions(wf, place, [path])[0]["canvas"]
        crop = _pixels(crop, canvas)
        fit = _fit(crop, canvas, count)
    drawn, errors, warnings = [], [], []
    with tempfile.TemporaryDirectory(prefix="c2v-mcp-") as tmp:
        for part, times in asked:
            start, folder = part["start"] if part else 0.0, Path(tmp) / str(part["n"] if part else 0)
            job.beat(f"drawing {len(times)} frames" if times else "drawing frames")
            r = work.frames(wf, place, folder / "sheet.png", section=str(part["n"]) if part else None,
                            times=[round(t - start, 6) for t in times], each=folder, engine_3d=a.get("engine_3d"))
            drawn += [(round(start + t, 3), _open(p, bool(a.get("each")), crop)) for t, p in zip(r.times, r.frames)]
            errors += r.page_errors or []
            warnings += r.warnings or []
    if crop:
        return {"times": [t for t, _ in drawn], "crop_px": list(crop), "page_errors": errors, "warnings": warnings, "_images": _cut(drawn, *fit)}
    pictures = [jpeg(Image.fromarray(f)) for _, f in drawn] if a.get("each") else []
    sheets = [sheet(drawn[i:i + PER_SHEET]) for i in range(0, len(drawn), PER_SHEET)]
    return {"times": [t for t, _ in drawn], "page_errors": errors, "warnings": warnings, "_images": sheets + pictures}

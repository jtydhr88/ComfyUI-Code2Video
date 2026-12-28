from __future__ import annotations

import hashlib
import json
import re
import shutil
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from ..findings import LAYER, Finding, on_nodes, with_nodes
from ..legible import PROBLEM
from ..media import MediaResolver
from ..preview.prompt import is_primitive
from ..preview.fields import Film
from ..render.backend import PER_SCENE, drawn_with
from ..speech import NotHeard, known_only, language_findings
from .build import unknown_inputs
from .client import TOOL, Comfy, film_renders, film_sections, levels, root_composition, transparent_renders, ui_items, ui_text, upstream, with_tools
from .steady import Expected
from .workflow import render_engine, sections, unknown_findings


def echo(text: str) -> None:
    print(text, flush=True)


RENDER_FAILED = re.compile(r"node (\S+) \(C2V_RenderComposition\) failed")


@dataclass
class Place:
    resolver: MediaResolver | None = None
    url: str | None = None
    here: bool = False
    tag: str = ""
    say: Callable[[str], None] = echo
    beat: Callable[..., None] | None = None
    sent: Callable[[dict], dict] = dict

    def comfy(self) -> Comfy:
        return Comfy(self.url, self.tag, self.say, self.beat)

    def described(self, wf: dict, links: list) -> list[Any] | None:
        if not self.here:
            return None
        from ..preview.describe import outputs
        from ..preview.prompt import DescribeError
        from ..preview.routes import on_describe
        try:
            return on_describe(outputs, self.sent(wf), links)
        except DescribeError as e:
            raise RuntimeError(str(e)) from e

    def node_at(self, wf: dict, comp: str) -> Callable[[str], str | None]:
        from ..preview.describe import node_finder
        from ..preview.prompt import DescribeError
        from ..preview.routes import on_describe
        try:
            return on_describe(node_finder, self.sent(wf), comp) if self.here else lambda path: None
        except DescribeError:
            return lambda path: None

    def on_nodes(self, wf: dict, comp: str, findings: list[Finding]) -> list[Finding]:
        return on_nodes(findings, self.node_at(wf, comp)) if any(LAYER.search(f.where) for f in findings) else findings

    @contextmanager
    def naming_nodes(self, wf: dict, comp: str | None = None):
        try:
            yield
        except (ValueError, RuntimeError, FileNotFoundError) as e:
            text = str(e)
            render = RENDER_FAILED.match(text)
            comp = comp or render and wf[render[1]]["inputs"]["composition"][0]
            if not comp or not LAYER.search(text):
                raise
            raise (ValueError if isinstance(e, ValueError) else RuntimeError)(with_nodes(text, self.node_at(wf, comp))) from e


@dataclass
class Checked:
    report: str = ""
    structure: list[Finding] = field(default_factory=list)
    composition: dict | None = None
    look: object | None = None
    brief: list[Finding] | None = None
    span: tuple[float, float] | None = None
    seconds: float = 0.0
    named: Callable[[list[Finding]], list[Finding]] = list

    @property
    def ok(self) -> bool:
        return not any(f.level == "error" for f in self.structure)

    @property
    def findings(self) -> list[Finding]:
        out = list(self.structure)
        if self.look is not None:
            drawn = {f.where.partition(" ")[0] for f in self.look.findings if f.problem.startswith(PROBLEM)}
            out = [f for f in out if not (f.problem.startswith(PROBLEM) and f.where in drawn)]
            out += self.look.findings
            out += [Finding("error", None, "page", f"{e.get('type')}: {e.get('text')}", "") for e in self.look.page_errors]
        return self.named(out + (self.brief or []))

    def look_json(self) -> dict:
        return {**self.look.to_json(), "brief": None if self.brief is None else [f.to_json() for f in self.brief],
                "span": self.span}


def _values(values: dict | None) -> dict:
    return {"param_values": json.dumps(values, ensure_ascii=False)} if values else {}


def film_of(wf: dict, place: Place, comp: str | None = None, render: str | None = None) -> Film:
    known: dict = {}

    def read(link):
        node, i = link
        if is_primitive(wf[node]) and not isinstance(wf[node]["inputs"].get("value"), list):
            return wf[node]["inputs"].get("value")
        if (node, i) not in known:
            made = place.described(wf, [link])
            shown = {f"{TOOL}v": {"class_type": "PreviewAny", "inputs": {"source": link}}}
            known[node, i] = made[0] if made else ui_text(place.comfy().run(place.sent({**upstream(wf, node), **shown})), "v")
        return known[node, i]
    return Film(wf, read, comp, render)


def form(wf: dict, place: Place) -> list[dict]:
    comps = [c for _, c, _ in film_sections(wf)] or [root_composition(wf)]
    return film_of(wf, place, comps[0]).fields(comps)


def target(wf: dict, node: str | None = None, section: str | None = None) -> tuple[str, str | None, str | None]:
    parts = sections(wf)
    if node or not parts or section is None:
        return root_composition(wf, node), section, None
    hits = [p for p in parts if section == str(p["n"])] or [p for p in parts if section == p["name"]] or [p for p in parts if section in levels(p["name"])]
    if len(hits) != 1:
        raise ValueError((f"{len(hits)} sections are {section!r} or inside it, name one of them" if hits else f"no section {section!r}") + "; the film's sections are " +
                         ", ".join(f"{p['n']} ({p['name']})" for p in parts))
    return hits[0]["path"], None, hits[0]["render"]


def code_layers(wf: dict) -> list[str]:
    return [k for k, n in wf.items() if n["class_type"] == "C2V_CodeLayer" or
            n["class_type"] == "C2V_ShaderLayer" and str(n["inputs"].get("code") or "").strip()]


def _too_much_code(wf: dict, limit: int | None) -> list[Finding]:
    code = code_layers(wf)
    if limit is None or len(code) <= limit:
        return []
    return [Finding("error", None, f"nodes {', '.join(code)}", f"{len(code)} layer(s) drawn by code, C2V_CodeLayer or "
                    f"C2V_ShaderLayer with its own GLSL ({', '.join(code)}); this task allows {limit}",
                    "build it from the catalogue's nodes" if limit == 0 else
                    "keep one Code Layer for the custom illustration, everything else from nodes")]


def _refused(wf: dict, limit: int | None) -> Checked | None:
    code, bad = _too_much_code(wf, limit), unknown_inputs(wf)
    if code:
        return Checked("\n".join(f"error: {f.problem}: {f.fix}" for f in code), code)
    if bad:
        return Checked("\n".join(f"error: {x}" for x in bad), unknown_findings(wf))
    return None


def film_parts(wf: dict, place: Place) -> list[dict]:
    return sections(wf, lambda comps: [float(c["canvas"]["duration"]) for c in compositions(wf, place, comps)])


def _own_brief(brief: dict, wf: dict, place: Place, comp: str, duration: float) -> tuple[dict, list[dict] | None]:
    parts, words = film_parts(wf, place), brief.get("_words")
    k = next((i for i, p in enumerate(parts) if p["path"] == comp), None)
    if k is None:
        return brief, words
    from .brief import section
    start, end = parts[k]["start"], parts[k]["start"] + duration
    return section(brief, k, len(parts), start, end), words and [
        {**w, "start": w["start"] - start, "end": w["end"] - start} for w in words if start <= w["start"] < end]


LOADERS = {"LoadImage": "image", "LoadVideo": "file", "LoadAudio": "audio", "C2V_AudioTrack": "src"}


def linked_media(wf: dict, comp: str, place: Place) -> dict[str, list[str]]:
    out: dict = {}
    joined = [n["inputs"].get("complete_audio") for n in wf.values() if n["class_type"] == "ConcatenateVideo"]
    for k, n in upstream(wf, comp, *(v[0] for v in joined if isinstance(v, list))).items():
        file = n["inputs"].get(LOADERS.get(n["class_type"], ""))
        if isinstance(file, list) and is_primitive(wf[file[0]]):
            file = wf[file[0]]["inputs"]["value"]
        if n["class_type"] == "C2V_AudioTrack" and isinstance(n["inputs"].get("audio"), list):
            continue
        if isinstance(file, str) and file:
            out.setdefault(file, [])
            if n["class_type"] == "LoadImage" and (made := place.described(wf, [[k, 0], [k, 1]])):
                from ..nodes.common import image_ref
                out[file] += [image_ref(made[0]), image_ref(*made)]
    return out


def _speech(wf: dict, comp: str, place: Place) -> list[Finding]:
    out: list[Finding] = []
    token = known_only.set(True)
    try:
        for k, n in upstream(wf, comp).items():
            links = {i: v for i, v in n["inputs"].items() if isinstance(v, list)}
            if n["class_type"] == "C2V_Transcribe" and n["inputs"].get("language") and (made := place.described(wf, list(links.values()))):
                from ..nodes.audio import Transcribe
                try:
                    out += language_findings(k, Transcribe.said(**{**n["inputs"], **dict(zip(links, made))}))
                except NotHeard:
                    continue
    finally:
        known_only.reset(token)
    return out


def check(wf: dict, place: Place, *, node: str | None = None, section: str | None = None,
          span: tuple[float, float] | None = None, brief: dict | None = None, step: float = 0.25,
          rendered: bool = True) -> Checked:
    comp, section, render = target(wf, node, section)
    refused = _refused(wf, (brief or {}).get("code_layers"))
    if refused:
        return refused
    film = film_of(wf, place, comp, render)
    wf, values = film.wf, film.values(comp)
    engine = render_engine(wf, comp)
    if place.here:
        from ..nodes.render import composition_findings
        made, = compositions(wf, place, [comp])
        found, report = composition_findings(drawn_with(made, engine or PER_SCENE), values or None, place.resolver.exists)
        out = Checked(report, found + _speech(wf, comp, place), made)
    else:
        tools = {"1": {"class_type": "C2V_CheckComposition", "inputs": {"composition": ["@comp", 0], **_values(values)}},
                 "2": {"class_type": "C2V_CompositionToJSON", "inputs": {"composition": ["@comp", 0]}},
                 "3": {"class_type": "PreviewAny", "inputs": {"source": ["@2", 0]}}}
        h = place.comfy().run(with_tools(wf, comp, tools))
        spoken = [f for k, o in (h.get("outputs") or {}).items() for said in o.get("speech") or [] for f in language_findings(k, said)]
        out = Checked(ui_text(h, "1"), [Finding(**f) for f in ui_items(h, "1", "findings")] + spoken, json.loads(ui_text(h, "3")))
    out.named = lambda found: place.on_nodes(wf, comp, found)
    if not out.ok or not rendered or place.resolver is None:
        return out
    from . import brief as briefs
    from . import look
    from .sections import resolve
    t0 = time.monotonic()
    out.span = resolve(out.composition, section, span)
    words = None
    if brief is not None:
        brief, words = _own_brief(brief, wf, place, comp, float(out.composition["canvas"]["duration"]))
    with place.naming_nodes(wf, comp):
        out.look = look.run(out.composition, place.resolver, step=step, values=values, words=words, span=out.span,
                            bare_end=bool((brief or {}).get("bare_end")), beat=place.beat, engine_3d=engine)
    out.look.three_d = [{**x, "scene": with_nodes(x["scene"], place.node_at(wf, comp))} for x in out.look.three_d]
    if brief is not None and out.span is None:
        out.brief = briefs.check(out.composition, brief, out.look, linked_media(wf, comp, place))
    out.seconds = time.monotonic() - t0
    return out


def save_check(done: Checked, folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    if done.composition is not None:
        (folder / "composition.json").write_text(json.dumps(done.composition, ensure_ascii=False, indent=2), encoding="utf-8")
    if done.look is not None:
        name = "look.json" if done.span is None else f"look-{done.span[0]:g}-{done.span[1]:g}.json"
        (folder / name).write_text(json.dumps(done.look_json(), indent=1, ensure_ascii=False), encoding="utf-8")


@dataclass
class Frames:
    sheet: Path | None
    frames: list[Path]
    times: list[float]
    page_errors: list
    warnings: list


def _drawn(comp: dict, place: Place, sheet: Path, times: list[float] | None, each: Path | None, values: dict,
           engine_3d: str | None) -> Frames:
    from PIL import Image

    from ..nodes.render import auto_times
    from ..render import render_frames
    at = sorted(set(times)) if times else auto_times(comp)
    r = render_frames(drawn_with(comp, engine_3d or PER_SCENE), at, values=values or None, resolver=place.resolver)
    files = [each / f"frame_{i:02d}.png" for i in range(len(r.images))] if each else []
    for img, file in zip([r.contact_sheet, *r.images], [sheet, *files]):
        file.parent.mkdir(parents=True, exist_ok=True)
        Image.fromarray(img[..., :3]).save(file)
    return Frames(sheet, files, at, r.page_errors, r.warnings)


def frames(wf: dict, place: Place, sheet: Path, *, node: str | None = None, section: str | None = None,
           times: list[float] | None = None, each: Path | None = None, engine_3d: str | None = None) -> Frames:
    comp, section, render = target(wf, node, section)
    film = film_of(wf, place, comp, render)
    wf, values = film.wf, film.values(comp)
    if section is not None and not times:
        from .sections import resolve
        from .video import even_times
        a, b = resolve(compositions(wf, place, [comp])[0], section)
        times = [round(a + t, 3) for t in even_times(b - a, 8)]
    if place.here:
        made, = compositions(wf, place, [comp])
        with place.naming_nodes(wf, comp):
            return _drawn(made, place, sheet, times, each, values, engine_3d)
    at = ",".join(f"{t:g}" for t in sorted(set(times))) if times else "auto"
    tools = {"1": {"class_type": "C2V_RenderFrames", "inputs": {
                 "composition": ["@comp", 0], "times": at, **_values(values), **({"engine_3d": engine_3d} if engine_3d else {})}},
             "2": {"class_type": "PreviewAny", "inputs": {"source": ["@1", 2]}}}
    if each:
        tools["3"] = {"class_type": "PreviewImage", "inputs": {"images": ["@1", 0]}}
    run = place.comfy()
    h = run.run(with_tools(wf, comp, tools))
    made = ui_items(h, "1", "images")
    rep = json.loads(ui_text(h, "2") or "{}")
    return Frames(run.fetch(made[0], sheet) if made else None,
                  [run.fetch(it, each / f"frame_{i:02d}.png") for i, it in enumerate(ui_items(h, "3", "images"))],
                  rep.get("times"), rep.get("page_errors"), rep.get("warnings"))


@dataclass
class Rendered:
    item: dict
    video: Path
    sheet: Path
    inspected: dict
    seconds: float
    sections: list[dict] = field(default_factory=list)
    masters: list[dict] = field(default_factory=list)

    @property
    def drawn(self) -> list[str]:
        return [s["name"] for s in self.sections if not s["reused"]]


def video_in(outputs: dict | None) -> dict | None:
    hit = next((it for v in (outputs or {}).values() if isinstance(v, (list, tuple)) for it in v
                if isinstance(it, dict) and str(it.get("filename", "")).endswith((".mp4", ".webm"))), None)
    return hit and _item(hit)


def _item(hit: dict) -> dict:
    return {"filename": hit["filename"], "subfolder": hit.get("subfolder", ""), "type": str(getattr(
        hit.get("type"), "value", hit.get("type") or "output"))}


def _video(outputs: dict | None) -> dict:
    if (item := video_in(outputs)) is None:
        raise RuntimeError("render finished but no video was returned")
    return item


def _look_at(item: dict, place: Place, dest: Path | None, sheet: Path | None,
             still: float | None = None, expected: Expected | None = None) -> tuple[Path, Path, dict]:
    from .video import inspect
    if dest:
        video = place.comfy().fetch(item, dest)
    elif place.resolver:
        video = place.resolver.roots[item["type"]] / item["subfolder"] / item["filename"]
    else:
        raise ValueError("a render without dest is read from ComfyUI's output folder: give the place a resolver")
    sheet = sheet or video.with_suffix(".sheet.jpg")
    sheet.parent.mkdir(parents=True, exist_ok=True)
    return video, sheet, inspect(video, still=still, out=sheet, expected=expected)


def render(wf: dict, place: Place, *, dest: Path | None = None, sheet: Path | None = None, quality: str | None = None,
           section: str | None = None, still: float | None = None, engine_3d: str | None = None, master: str | None = None) -> Rendered:
    film = film_of(wf, place)
    whole = wf = film.wf
    for k in [k for k, n in wf.items() if n["class_type"] == "C2V_RenderComposition"]:
        wf[k]["inputs"].update({name: v for name, v in (("quality", quality), ("engine_3d", engine_3d), ("master", master)) if v})
    parts = sections(wf)
    if section is not None:
        comp = target(wf, None, section)[0]
        parts = [p for p in parts if p["path"] == comp]
        if not parts:
            raise ValueError(f"no section {section!r}: the workflow is one composition")
        last = parts[0]["render"]
        wf = upstream(wf, last)
    else:
        last = output_node(wf)
        if last is None:
            raise ValueError("the workflow has no Render Composition, or its film no Save Video")
    t0 = time.monotonic()
    with place.naming_nodes(wf):
        h = place.comfy().run(wf)
    seconds = time.monotonic() - t0
    msgs = (h.get("status") or {}).get("messages") or []
    cached = set(next((m[1]["nodes"] for m in msgs if m[0] == "execution_cached"), []))
    outputs = h.get("outputs") or {}
    shown = parts or [{"n": 1, "name": "", "render": last}]
    done = [{"n": p["n"], "name": p["name"], "reused": p["render"] in cached or
             list((outputs.get(p["render"]) or {}).get("reused") or []) == [True],
             "item": _video(outputs[p["render"]]) if outputs.get(p["render"]) else None} for p in shown]
    item, renders = _video(outputs.get(last)), [p["render"] for p in shown]
    comps = [dict(film.uses)[k] for k in renders] if place.here else []
    expected = Expected.of(zip(compositions(whole, place, comps), map(film.values, renders), [render_engine(whole, c) for c in comps])) if comps else None
    return Rendered(item, *_look_at(item, place, dest, sheet, still, expected), seconds, done,
                    [_item(x) for p in shown for x in (outputs.get(p["render"]) or {}).get("master") or []])


def render_composition(wf: dict, place: Place, *, dest: Path | None = None, sheet: Path | None = None,
                       node: str | None = None, quality: str = "draft") -> Rendered:
    comp = root_composition(wf, node)
    film = film_of(wf, place, comp)
    wf, values = film.wf, film.values(comp)
    tools = {"1": {"class_type": "C2V_RenderComposition", "inputs": {
        "composition": ["@comp", 0], "filename_prefix": "c2v-agent/render", "quality": quality, **_values(values)}}}
    t0 = time.monotonic()
    h = place.comfy().run(with_tools(wf, comp, tools))
    seconds = time.monotonic() - t0
    item = _video((h.get("outputs") or {}).get(f"{TOOL}1"))
    return Rendered(item, *_look_at(item, place, dest, sheet), seconds)


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


@dataclass
class Delivered:
    video: Path | None
    sha256: str
    problems: list[str]
    review: dict | None = None


def next_version(path: Path) -> Path:
    stem = re.sub(r"_v\d+$", "", path.stem)
    taken = [int(m[1]) for p in (path.parent.iterdir() if path.parent.is_dir() else ())
             if (m := re.fullmatch(re.escape(stem) + r"_v(\d+)\..+", p.name, re.I))]
    return path.with_name(f"{stem}_v{max(taken, default=0) + 1}{path.suffix}")


def deliver(video: Path, out: Path, reviews: list[dict] | None = None, workflow: dict | None = None,
            accept: bool = False) -> Delivered:
    from .build import dumps
    from .video import inspect
    sha = sha256(video)
    review = next((r for r in reversed(reviews or []) if r.get("sha256") == sha), None)
    problems = [] if review or accept else inspect(video)["problems"]
    if problems:
        return Delivered(None, sha, problems)
    out.parent.mkdir(parents=True, exist_ok=True)
    out = next_version(out)
    shutil.copyfile(video, out)
    if workflow is not None:
        out.with_suffix(".json").write_text(dumps(workflow), encoding="utf-8")
    return Delivered(out, sha, [], review)


def cancel(comfy: Comfy, prompt: str | None = None) -> dict[str, str]:
    mine = comfy.queued()
    if prompt is None:
        stop = {k: v for k, v in mine.items() if v == comfy.tag}
    elif prompt in mine:
        stop = {prompt: mine[prompt]}
    else:
        raise ValueError(f"no prompt {prompt} of these tools is running or waiting" +
                         "".join(f"\n  {k}: {v}" for k, v in mine.items()))
    for pid in stop:
        comfy.cancel(pid)
    return stop


def film_payload(wf: dict, place: Place, film: str, title: str, *,
                 poster: float | None = None, video: dict | None = None, findings: list[Finding] | None = None) -> dict:
    from ..preview.film import payload
    parts = [(k, c) for k, c, _ in film_sections(wf)] or [(root_composition(wf),) * 2]
    uses, comps = map(list, zip(*parts))
    laid = film_of(wf, place, comps[0])
    made = [(c, laid.values(k)) for k, c in zip(uses, compositions(laid.wf, place, comps))]
    return {**payload(film, title, laid.wf, made, laid.fields(uses), poster_t=poster, video=video, findings=findings),
            "transparent": bool(transparent_renders(wf))}


def output_node(wf: dict) -> str | None:
    own = film_renders(wf)
    return next((k for k, n in wf.items() if n["class_type"] == "SaveVideo"), None) if sections(wf) else (own or [None])[0]


def compositions(wf: dict, place: Place, nodes: list[str]) -> list[dict]:
    made = place.described(wf, [[c, 0] for c in nodes])
    if made:
        return json.loads(json.dumps(made))
    run = upstream(wf, *nodes)
    for i, c in enumerate(nodes):
        run[f"{TOOL}j{i}"] = {"class_type": "C2V_CompositionToJSON", "inputs": {"composition": [c, 0]}}
        run[f"{TOOL}p{i}"] = {"class_type": "PreviewAny", "inputs": {"source": [f"{TOOL}j{i}", 0]}}
    h = place.comfy().run(place.sent(run))
    return [json.loads(ui_text(h, f"p{i}")) for i in range(len(nodes))]

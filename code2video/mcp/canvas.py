from __future__ import annotations

import asyncio
import json
import threading
import uuid
from dataclasses import dataclass
from urllib.parse import quote

from ..agent import workflow
from ..agent.api_to_workflow import canvas_numbers, convert
from ..agent.client import Comfy
from . import changes, films, kept, pages, server
from .films import Film

KEPT = 12
RENDER = "C2V_RenderComposition"
EDITORS = ("C2V_COMPOSITION_EDITOR", "C2V_KEYFRAMES", "C2V_EASING", "C2V_FILL", "C2V_PATH", "C2V_CODE")
_lock = threading.RLock()
_info: dict = {}


@dataclass
class Shown:
    sid: str
    title: str
    mark: dict | None
    prompt: dict
    graph: dict


def object_info(*workflows: dict) -> dict:
    comfy = Comfy(server.address())
    kinds = {n["class_type"] for wf in workflows for n in wf.values()}
    for ct in kinds - set(_info):
        _info.update(json.loads(comfy.get(f"/object_info/{quote(ct, safe='')}")))
    return {ct: _info[ct] for ct in kinds if ct in _info}


def settings() -> dict:
    file = films.user_folder() / "comfy.settings.json"
    return json.loads(file.read_text(encoding="utf-8")) if file.is_file() else {}


def editors_on() -> frozenset:
    known = settings()
    return frozenset(t for t in EDITORS if known.get("Code2Video.Editors." + t.split("_")[1].title()))


def _read(sid: str, op: str = "read", wait: float = pages.WAIT, **message) -> Shown | None:
    r = pages.ask(sid, op, wait, **message)
    return Shown(sid, r["title"], r.get("mark"), r["prompt"], r["graph"]) if r and r.get("shown") else None


def _step(film: Film, mark: dict, prompt: dict) -> None:
    copies = film.read("page.json") or {}
    steps = [*copies.pop(mark["copy"], {}).items(), (str(mark["step"]), prompt)]
    film.put("page.json", dict([*copies.items(), (mark["copy"], dict(steps[-KEPT:]))][-KEPT:]))


def _known(film: Film, mark: dict | None) -> dict | None:
    return ((film.read("page.json") or {}).get(mark["copy"]) or {}).get(str(mark["step"])) if mark else None


def _mark(film: str, copy: str | None = None, step: int = 1) -> dict:
    return {"film": film, "copy": copy or uuid.uuid4().hex, "step": step}


def shows(film: Film) -> Shown | None:
    return next((s for sid in pages.live() if (s := _read(sid, film=film.name))), None)


def _to_page(wf: dict, shown: dict, info: dict) -> dict:
    d = changes.diff(shown, wf, info)
    if not any(n["class_type"] == RENDER for n in shown.values()):
        d["add"] = {k: n for k, n in d["add"].items() if n["class_type"] != RENDER or len(d["add"]) > 1}
    d["set"] = {k: v for k, v in d["set"].items() if v is not None or not k.endswith((".quality", ".engine_3d", ".master")) or
                wf[changes.owner(k, wf)]["class_type"] != RENDER}
    return d


def _apply(film: Film, s: Shown, d: dict, info: dict, delivers: bool = False, joins: bool = False) -> Shown:
    mark = _mark(film.name, s.mark["copy"] if s.mark else None, s.mark["step"] + 1 if s.mark else 1)
    after = changes.merged(s.prompt, d)
    done = _read(s.sid, "apply", copy=s.mark and s.mark["copy"], mark=mark, delivers=delivers, joins=joins,
                 **changes.steps(d, s.prompt, info, editors_on()))
    if done is None:
        raise ValueError(f"the ComfyUI page did not take the change of film {film.name}: call the tool again")
    _step(film, mark, after)
    return done


def take(film: Film, s: Shown) -> tuple[Film, dict]:
    base = _known(film, s.mark) or film.workflow()
    info = object_info(base, s.prompt, film.workflow())
    theirs = changes.diff(base, s.prompt, info)
    theirs["add"] = {k: n for k, n in theirs["add"].items() if k not in film.workflow()}
    before = film.workflow()
    after = changes.merged(before, changes.with_fields(base, theirs, before))
    said = changes.told(before, after, info)
    records = kept.marked(film.meta.get("set") or {}, kept.values_of(before), kept.values_of(after), "user") if said else {}
    return (films.save(film, after, film.rev, set=records), said) if said else (film, {})


def _broken(wf: dict) -> bool:
    return any(f.level == "error" for f in workflow.problems(wf))


def push(film: Film, s: Shown, delivered: dict | None = None) -> Shown:
    info = object_info(s.prompt, film.workflow())
    shown = s.prompt if _broken(film.workflow()) else film.workflow()
    d = changes.diff(s.prompt, delivered, info) if delivered else _to_page(shown, s.prompt, info)
    known = _known(film, s.mark)
    if not delivered and not any(d.values()) and known is not None and not any(changes.diff(known, s.prompt, info).values()):
        return s
    joins = not (d["remove"] or d["add"] or d["parts"] or d["titles"]) and all(film.workflow()[changes.owner(k, film.workflow())]["class_type"] == RENDER for k in d["set"])
    return _apply(film, s, d, info, delivered is not None, joins)


def _pushed(film: Film, s: Shown) -> str:
    try:
        push(film, s)
    except ValueError as e:
        return f"the film is changed, the page still shows it as it was: {e}"
    return ""


def sync(film: Film) -> tuple[Film, dict]:
    if server.host():
        return film, {}
    with _lock:
        s = shows(film)
        if s is None:
            return film, {}
        film, theirs = take(film, s)
        behind = _pushed(film, s)
        return film, ({"changed_on_the_page": theirs} if theirs else {}) | ({"page": behind} if behind else {})


async def current(name: str) -> tuple[Film, dict]:
    film, page = await asyncio.to_thread(sync, films.open_film(name))
    film, card = await kept.sync(film)
    return film, page | card


def as_text(theirs: dict) -> str:
    return json.dumps(theirs, ensure_ascii=False)


def after_edit(film: Film) -> str:
    if server.host():
        return "the app shows this change when c2v_deliver hands the film over"
    with _lock:
        live = pages.live()
        if not live:
            return "no ComfyUI page is open; the user sees the film where c2v_deliver puts it"
        s = shows(film)
        if s is None:
            return "the ComfyUI page shows another workflow; the user sees this change when c2v_deliver puts the film on the page"
        try:
            film, theirs = take(Film(film.name), s)
        except films.Moved:
            return after_edit(film)
        kept_theirs = f"the user changed film {film.name} on the page: {as_text(theirs)} while this edit was made. That stays, also over a " \
                      f"value this edit has for the same input. The film is now at rev {film.rev}: read it again before you send another " \
                      "edit, keeping what the user changed. " if theirs else ""
        behind = _pushed(film, s)
        if _broken(film.workflow()):
            return kept_theirs + "the page keeps the film as it was until the errors are fixed"
        return kept_theirs + (behind or f"the change is on the page, in the tab {s.title!r}, new nodes clear of those that were there; this edit is one undo step")


def _nobody() -> ValueError:
    return ValueError(f"no ComfyUI page is open: ask the user to open {server.public()} in a browser with the workflow in front, "
                      "then call this again")


def adopt(name: str | None) -> tuple[Film, dict]:
    if server.host():
        if not name:
            raise ValueError("the film here belongs to the app that hands it over: name it with film (op list has the names); the tabs of "
                             "ComfyUI are the user's own")
        return films.open_film(name), {}
    with _lock:
        live = pages.live()
        if not live:
            raise _nobody()
        known = Film(name) if name else None
        s = (shows(known) if known and known.exists else None) or next((x for sid in live if (x := _read(sid))), None)
        if s is None:
            raise ValueError(f"the ComfyUI page did not answer: ask the user to bring {server.public()} to the front, then call this again")
        on = s.mark["film"] if s.mark else None
        if known and on != name and (on or known.exists):
            raise ValueError(f"the page shows the workflow {s.title!r}" + (f", film {on}" if on else "") + f", not film {name}: ask "
                             f"the user to bring the tab of film {name} to the front, or leave film out to take what is shown")
        if on and Film(on).exists:
            film, theirs = take(Film(on), s)
            behind = _pushed(film, s)
            return film, ({"changed_on_the_page": theirs} if theirs else {}) | ({"page": behind} if behind else {})
        info = object_info(s.prompt)
        wf = {k: changes.trimmed(n, info) for k, n in s.prompt.items()}
        if not wf:
            raise ValueError(f"the workflow {s.title!r} on the page is empty: write the film with op write, c2v_deliver opens it in a tab")
        film = Film(name or films.slug(s.title))
        film = films.save(film, films.with_render(films.parsed(wf, "the page"), film.name), None, title=s.title)
        _apply(film, s, {"remove": [], "add": {}, "set": {}, "parts": {}}, info)
        return film, {}


def laid_out(film: Film, wf: dict) -> dict:
    num = canvas_numbers(wf, film.meta.get("numbers"))
    films.remember(film.name, numbers=num)
    graph = convert(wf, object_info(wf), film.name, num, editors_on())
    mark = _mark(film.name)
    graph["extra"]["code2video"] = mark
    _step(film, mark, wf)
    return graph


def numbered(film: Film, wf: dict) -> tuple[dict, dict, dict]:
    graph, num = laid_out(film, wf), Film(film.name).meta["numbers"]
    ids = {k: str(num[k]) for k in wf}
    return {ids[k]: {**n, "inputs": {name: [ids[v[0]], v[1]] if changes.is_link(v) and v[0] in ids else v
                                     for name, v in n["inputs"].items()}} for k, n in wf.items()}, graph, ids


def show(film: Film, delivered: dict, name: str) -> tuple[Film, dict, Shown | None]:
    names = {"was": film.meta.get("delivered"), "name": name}
    with _lock:
        s = next((x for sid in pages.live() if (x := _read(sid, "show", pages.OPEN_WAIT, film=film.name, **names))), None)
        if s is None:
            return film, {}, None
        now, theirs = take(film, s)
        if now.rev != film.rev:
            _pushed(now, s)
            return now, theirs, None
        try:
            return film, {}, push(film, s, delivered)
        except ValueError:
            return film, {}, None


def open_tab(graph: dict, name: str) -> str:
    with _lock:
        live = pages.live()
        if not live:
            return ""
        s = _read(live[0], "open", pages.OPEN_WAIT, title=f"Code2Video/{name}", graph=graph)
        return s.title if s else ""

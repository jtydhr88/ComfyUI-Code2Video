from __future__ import annotations

import asyncio
import contextvars
import time
from itertools import chain

from .. import example_media
from ..agent import work, workflow
from ..agent.client import _links, film_renders, film_sections, levels, part_of, root_composition, transparent_renders, upstream
from ..findings import Finding
from ..media import ANNOTATED
from ..preview.describe import describe_checked
from ..preview.evaluate import NotRun
from ..preview.prompt import DescribeError
from ..preview.engine import PreviewError
from ..preview.fields import GIVEN, BadInput, alike
from ..preview.routes import DESCRIBE
from . import allowance, canvas, faults, films, jobs, kept, models, papers, scope, server, telling
from .films import Film

LEVELS = {"error": 0, "warning": 1, "info": 2}
EMPTY = ("ending", "transition")
LEVEL_NODES = 86
WHOLE = ("title", "poster", "brief")
BESIDE = ("papers", "allowance")
TAKEN_BY = {"part": ("get", "edit"), "papers": ("write", "edit", "get"), "allowance": ("edit",)}
GROUPS = ("C2V_Group", "C2V_Sequence", "C2V_3DGroup", "C2V_3DScene")


def ordered(findings: list[dict], wf: dict) -> list[dict]:
    over = transparent_renders(wf)
    return sorted((f for f in findings if not (over and f["level"] == "warning" and f["where"] in EMPTY)),
                  key=lambda f: LEVELS[f["level"]])


def told(findings: list[dict], section: int | None) -> list[dict]:
    quiet = ("renderer",) if section is None else ("renderer", "audio")
    return [{**f, **({} if section is None else {"section": section})} for f in findings
            if f["level"] != "info" or f["where"] not in quiet]


def _media_names(wf: dict) -> list[Finding]:
    out = []
    for nid, n in wf.items():
        for k, v in n["inputs"].items():
            if k.endswith("src") and isinstance(v, str) and v.strip() and "{{" not in v and not (
                    (m := ANNOTATED.fullmatch(v)) and m[2] == "input"):
                name = v.split(":", 1)[-1]
                out.append(Finding("info", None, f"node {nid} ({n['class_type']})", f"{k} {v!r} is not sent along when the "
                                   "film runs on another ComfyUI", f"write it as '{name} [input]', a file in the input folder"))
    return out


def given_values(wf: dict) -> tuple[dict, list[Finding]]:
    film = work.film_of(wf, server.place())
    try:
        stray = film.stray()
    except BadInput as e:
        if e.input not in GIVEN.values():
            return wf, []
        rest = {**wf[e.node], "inputs": {k: v for k, v in wf[e.node]["inputs"].items() if k != e.input}}
        return {**wf, e.node: rest}, [Finding("error", None, e.where, e.problem, f'c2v_film op edit with set {{"{e.node}.{e.input}": '
                                              "null} takes it away")]
    except (RuntimeError, OSError):
        return wf, []
    for node, name, _ in stray:
        film.take_away(node, name)
    return film.wf, [Finding("error", None, f"node {node} ({(ct := wf[node]['class_type'])})", f"{GIVEN[ct]} gives {name!r}: {why}",
                             f'c2v_film op edit with values {{"{node}.{name}": null}} takes it away') for node, name, why in stray]


def of_section(wf: dict, section: str | None) -> dict:
    return upstream(wf, work.target(wf, None, section)[2]) if section is not None and film_sections(wf) else wf


def broken(wf: dict, section: str | None) -> list[Finding]:
    wf = of_section(wf, section)
    return [f for f in workflow.problems(wf) if f.level == "error"] or given_values(wf)[1]


def usable(wf: dict, section: str | None) -> None:
    bad = broken(wf, section)
    if bad:
        raise ValueError("\n".join(f"{f.where}: {f.problem}" + (f". {f.fix}" if f.fix else "") for f in bad))


def on_canvas(wf: dict) -> dict[str, int]:
    paths = dict.fromkeys(["", *(path for n in wf.values() for path in levels(part_of(n)))])
    held = [part_of(n) for n in wf.values()] + [path.rpartition("/")[0] for path in paths if path]
    return {path: held.count(path) for path in paths}


def _own(wf: dict, group: str, users: dict[str, set[str]]) -> int:
    own, todo = {group}, [group]
    while todo:
        for _, v in _links(wf[todo.pop()]):
            if v[0] in users and v[0] not in own and users[v[0]] <= own:
                own.add(v[0])
                todo.append(v[0])
    return len(own)


def _crowded(wf: dict) -> list[Finding]:
    out = []
    for path, count in on_canvas(wf).items():
        if count <= LEVEL_NODES:
            continue
        level = [k for k, n in wf.items() if part_of(n) == path]
        users: dict[str, set[str]] = {k: set() for k in level}
        for k, n in wf.items():
            for _, v in _links(n):
                if v[0] in users:
                    users[v[0]].add(k)
        groups = sorted(((_own(wf, k, users), k) for k in level if wf[k]["class_type"] in GROUPS), reverse=True)
        out.append(Finding("warning", None, f"part {path}" if path else "outer canvas", f"{count} nodes on one level of the canvas; a person "
                           "who opens the film sees them all at once", "give each thing a viewer would name its own part: c2v_film op edit with "
                           "parts {\"<node id>\": \"<name>\"}" + (". Groups here, with the number of nodes that only they use: " + ", ".join(
                               f"{k} {size}" for size, k in groups if size > 1) if groups else "")))
    return out


def _apart(wf: dict) -> list[Finding]:
    made = {r: link[0] for r in film_renders(wf) if isinstance(link := wf[r]["inputs"].get("composition"), list)}
    main = next(iter(made.values()), None)
    other = [f"{r} (composition {c})" for r, c in made.items() if c != main]
    return [Finding("info", None, "film", f"the film is composition {main}; not part of it: render {', '.join(other)}",
                    "join the renders with ConcatenateVideo to make them sections of one film, or write each as a film of its own")] if other else []


def _once(findings: list[Finding]) -> list[dict]:
    out: list[dict] = []
    for f in (x.to_json() for x in findings):
        out += [f] if f not in out else []
    return out


def structure(wf: dict) -> dict:
    static = workflow.problems(wf)
    found, bad = [f.to_json() for f in (*static, *models.loose_assets(wf))], {m[1] for f in static if f.level == "error" and (m := faults.NAMED.match(f.where))}
    if any(f.level == "error" for f in static):
        ends = [r for r, _, _ in film_sections(wf)] or film_renders(wf)
        return {"findings": found + _once([f for end in ends for f in faults.rest(server.sent(wf), end, bad)])}
    wf, given = given_values(wf)
    found += [f.to_json() for f in given]
    found += [f.to_json() for f in _crowded(wf)]
    parts = film_sections(wf)
    try:
        users = [(render, title) for render, _, title in parts] or [(next(iter(film_renders(wf)), None) or root_composition(wf), "")]
    except ValueError as e:
        return {"findings": [Finding("error", None, "film", f"{e}: it is no film yet", "add a C2V_Composition that holds the layers with "
                                     "op edit; its layers link to the nodes that are here, a picture made here goes into the image input "
                                     "of a C2V_ImageLayer").to_json()]}
    if not parts:
        found += [f.to_json() for f in _apart(wf)]
    out: dict = {}
    table, fields, t, sent = [], {}, 0.0, server.sent(wf)
    for i, (user, title) in enumerate(users, 1):
        at = i if parts else None
        try:
            d = describe_checked(sent, user, placeholders=False, thumbnail=False)
        except NotRun as e:
            found += told([Finding("info", None, f"node {e.extra['node']} ({e.extra['class_type']})", "runs in ComfyUI's queue; the "
                                   "size, duration and findings that depend on it come with its next check", "call c2v_check").to_json()], at)
            fields |= {(f["node"], f["name"]): f for f in e.extra.get("fields", [])}
            if parts:
                table.append({"n": i, "name": title, "composition": parts[i - 1][1]})
            t = None
            continue
        except (DescribeError, PreviewError) as e:
            nid = e.extra.get("node")
            more = faults.rest(sent, user, {nid}) if nid else []
            found += told([f.to_json() for f in (faults.of_node(e), *more)], at)
            continue
        found += told(d["checks"], at)
        fields |= {(f["node"], f["name"]): f for f in d["fields"]}
        out = out or {k: d[k] for k in ("width", "height", "fps")}
        length = d["duration"] or 0.0
        if parts:
            table.append({"n": i, "name": title, "composition": d["node"],
                          **({} if t is None else {"start": round(t, 3), "end": round(t + length, 3)})})
        t = None if t is None else t + length
    found += [f.to_json() for f in alike(list(fields.values()))]
    if server.host():
        found += [f.to_json() for f in _media_names(wf)]
    return {**out, **({} if t is None else {"duration": round(t, 3)}), **({"sections": table} if table else {}),
            "fields": list(fields.values()), "findings": ordered(found, wf)}


def _head(film: Film, part: str | None) -> dict:
    return {"film": film.name, "title": film.title, "rev": film.rev,
            **({} if part is None else {"part": {"name": part, "rev": film.rev_of(part)}}), **({"script": film.script} if film.script else {}),
            **({"set_by_the_user": mine} if (mine := kept.by_user(film)) else {})}


def _state(film: Film, part: str | None = None) -> dict:
    wf = film.workflow()
    return {**_head(film, part), "nodes": len(wf),
            "canvas": {"outer": (at := on_canvas(wf)).pop(""), "parts": at}, **structure(wf)}


def _mine(film: Film) -> bool:
    return film.meta.get("made_by") is not None and film.meta["made_by"] == server.session()


def _held(film: Film) -> str | None:
    if _mine(film):
        return None
    if film.meta.get("made_by") is None:
        return "no session of an agent made it"
    return "a session that is still open works on it" if server.in_use(film.name, film.meta["made_by"]) else None


def _delete(film: Film, rev: int | None = None) -> dict:
    if held := _held(film):
        raise ValueError(f"film {film.name} was not made in this session and {held}, so it stays; op list names the films that can go (can_be_deleted)")
    if not _mine(film) and rev != film.rev:
        raise ValueError(f"film {film.name} ({film.title}) was made in another session, which is over: read it with c2v_film op get, and when nothing "
                         f"in it is needed, delete it with rev={film.rev}")
    for j in jobs.stop(film.name):
        j.done.exception(60)
    return {"film": film.name, "deleted": True, "deleted_renders": films.remove(film),
            **({"stays": "its delivered videos, the models they show, and the workflow in the Workflows list"} if film.meta.get("delivered") else {})}


def listed() -> list[dict]:
    out = []
    for name in films.names():
        f = Film(name)
        folder = films.deliveries(name)
        out.append({"film": name, "title": f.title, "rev": f.rev, "made_in_this_session": _mine(f), "can_be_deleted": _held(f) is None,
                    "changed": time.strftime("%Y-%m-%d %H:%M", time.localtime(f.meta.get("changed", 0))),
                    "delivered": sorted(p.name for p in folder.glob("*_v*.*") if p.suffix in (".mp4", ".webm")) if folder.is_dir() else []})
    return out


def _around(film: Film, wf: dict, part: str | None) -> dict:
    parts, given = [path for path in sorted(papers.parts_of(film, wf)) if path.rpartition("/")[0] == (part or "")], jobs.allowances(film.name, part)
    return {**({"part_revs": {path: film.rev_of(path) for path in (*([""] if part is None else []), *parts)}} if parts else {}), **({"allowance": given} if given else {})}


def _papers(film: Film, a: dict) -> dict:
    wf, part = film.workflow(), a.get("part")
    if both := [k for k in ("nodes", "section") if k in a]:
        raise ValueError(f"op get gives papers or nodes, one of them: papers came with {' and '.join(both)}")
    papers.check_part(film, wf, part)
    if a["papers"]:
        shown, more = papers.read(film, a["papers"], a.get("offset", 0))
    else:
        items, more = films.page(papers.listed(film, wf, part), a.get("offset", 0))
        shown = dict(items)
    return {**_head(film, part), **_around(film, wf, part), "papers": shown, **({"next_offset": more} if more else {})}


def _get(film: Film, a: dict) -> dict:
    if "papers" in a:
        return _papers(film, a)
    wf = film.workflow()
    part = a.get("part")
    papers.check_part(film, wf, part)
    nodes, offset = list(films.pick(wf, a.get("nodes"), a.get("section"), part).items()), a.get("offset", 0)
    shown, more = films.page(chain(nodes, papers.listed(film, wf, part)), offset)
    laid = max(len(nodes) - offset, 0)
    return {**_head(film, part), **_around(film, wf, part), **({"papers": dict(shown[laid:])} if shown[laid:] else {}),
            "nodes": len(wf), "brief": film.brief(),
            "sections": [{"n": p["n"], "name": p["name"], "composition": p["path"]} for p in workflow.sections(wf)],
            "workflow": dict(shown[:laid]), **({"next_offset": more} if more else {})}


def _laid(wf: dict, name: str, values: dict | None, before: dict | None = None) -> tuple[dict, dict]:
    example_media.give_for(wf)
    if not values:
        return wf, {"before_values": before or {}}
    laid = work.film_of(wf, server.place(name)).change(values, before)
    return laid.wf, {"before_values": laid.before}


def _only_beside(a: dict) -> bool:
    return a["op"] == "edit" and any(k in a for k in BESIDE) and a.keys() <= {"op", "film", "part", "rev", *BESIDE}


def _check_beside(film: Film, wf: dict, a: dict) -> None:
    if "allowance" in a:
        if a.get("part"):
            raise ValueError("allowance: of the whole film, send this in an edit with part \"\"")
        allowance.check(film, wf, a["allowance"])
    if "papers" in a:
        papers.check(film, wf, a["papers"], a.get("part"))


def _put_beside(film: Film, a: dict) -> dict:
    if "allowance" in a:
        allowance.put(film, a["allowance"])
    return {**({"papers": papers.put(film, a["papers"], a.get("part"))} if "papers" in a else {}),
            **({"allowance": jobs.allowances(film.name)} if "allowance" in a else {})}


def _beside(film: Film, a: dict) -> dict:
    wf, part = film.workflow(), a.get("part")
    papers.check_part(film, wf, part)
    _check_beside(film, wf, a)
    return {**_head(film, part), **_put_beside(film, a)}


def _changed(film: Film, wf: dict, a: dict, rev: int | None, **meta) -> dict:
    values, part = a.get("values"), a.get("part")
    now, records, said = kept.rewritten(film.meta.get("set") or {}, wf, a.get("set") or {})
    was = kept.values_of(now) if values else {}
    wf, before = _laid(now, film.name, values, film.meta.get("before_values") if a["op"] == "edit" else None)
    if part is not None:
        scope.held(part, now, wf, {})
    records, lost = kept.laid(records, was, kept.values_of(wf), values) if values else (records, {})
    given = {k: a.get(k) for k in WHOLE}
    _check_beside(film, wf, a)
    now = films.save(film, wf, rev, **given, **before, **meta, set=records)
    return {**_state(now, part), **kept.told(said, lost), **_put_beside(now, a)}


def _edit(now: Film, a: dict) -> dict:
    name, part = now.name, a.get("part")
    rev, whose = now.rev_of(part), f"film {name}" if part is None else f"part {part!r} of film {name}"
    if "rev" not in a:
        raise ValueError(f"op edit needs the rev your change was made against; {whose} is at rev {rev}")
    if part is not None:
        if given := [k for k in WHOLE if k in a]:
            raise ValueError(f"{', '.join(given)}: of the whole film, send this in an edit without part")
        if a["rev"] != rev:
            if not scope.exists(wf := now.workflow(), part):
                raise ValueError(f"{scope.unknown(sorted(papers.parts_of(now, wf)), part)}. An edit with rev={rev} makes a new part of that name")
            raise ValueError(f"{whose} is at rev {rev}, not {a['rev']}: read what changed with c2v_film op get and this part, then send "
                             f"your change with rev={rev}")
    wf = films.with_render(films.parsed(films.edited(now.workflow(), a), "workflow"), name)
    named = films.named(wf, name, a.get("title") or now.title, now)
    if part is None:
        return _changed(now, named, a, a["rev"])
    return _changed(now, {k: named[k] if scope.inside(part_of(n), part) else n for k, n in wf.items()}, a, now.rev)


def film(a: dict) -> dict:
    op, name = a["op"], a.get("film")
    for k, ops in TAKEN_BY.items():
        if k in a and op not in ops:
            raise ValueError(f"op {op} takes no {k}: {k} goes with op {' and op '.join(ops)}")
    if op == "list":
        shown, more = films.page([(f["film"], f) for f in listed()], a.get("offset", 0))
        return {"films": [f for _, f in shown], **({"next_offset": more} if more else {})}
    if op == "write":
        if ("workflow" in a) == ("src" in a):
            raise ValueError("op write takes the film as workflow (the JSON itself) or as src (input:<path> of a JSON file)")
        if not name and not a.get("title"):
            raise ValueError("op write needs a film name or a title")
        name = Film(name or films.slug(a["title"])).name
        wf = films.parsed(a["workflow"], "workflow") if "workflow" in a else films.from_input(a["src"])
        wf = films.named(films.with_render(wf, name), name, a.get("title") or Film(name).title)
        return _changed(Film(name), wf, a, a.get("rev"), made_by=server.session(), script=films.build_script(a["src"]) if "src" in a else None)
    if not name:
        raise ValueError(f"op {op} needs film; films: {', '.join(films.names()) or 'none'}")
    now = films.open_film(name)
    if op == "delete":
        return _delete(now, a.get("rev"))
    if op == "get":
        return _get(now, a)
    if op == "canvas":
        return {**_get(now, a), **_state(now)}
    if _only_beside(a):
        return _beside(now, a)
    try:
        return _edit(now, a)
    except films.Moved:
        if "part" not in a:
            raise
        return film(a)


def _front(a: dict) -> tuple[dict, dict]:
    if a["op"] == "canvas":
        now, page = canvas.adopt(a.get("film"))
        return {**a, "film": now.name}, page
    if a["op"] in ("get", "edit") and a.get("film"):
        before = films.open_film(a["film"])
        now, page = canvas.sync(before)
        part = a.get("part")
        rev = now.rev_of(part)
        if a["op"] == "edit" and a.get("rev") == before.rev_of(part) != rev:
            raise ValueError(f"the user changed film {now.name} on the page: {canvas.as_text(page['changed_on_the_page'])}. "
                             f"{'It' if part is None else f'Part {part!r}'} is now at rev {rev}; send your change again with rev={rev}, "
                             "keeping what the user changed")
        return a, page
    return a, {}


async def _card(a: dict) -> tuple[dict, dict]:
    name = a.get("film")
    others = await kept.elsewhere(name) if a["op"] in ("write", "list") else {}
    if not name or a["op"] in ("list", "delete") or not Film(name).exists:
        return a, others
    before = Film(name)
    now, card = await kept.sync(before)
    part = a.get("part")
    return ({**a, "rev": now.rev_of(part)} if a.get("rev") == before.rev_of(part) else a), {**card, **others}


async def run(a: dict) -> dict:
    if _only_beside(a) or a["op"] == "get" and "papers" in a:
        return await asyncio.to_thread(film, a)
    a, page = await asyncio.to_thread(_front, a)
    a, card = await _card(a)
    ctx = contextvars.copy_context()
    out = await asyncio.get_running_loop().run_in_executor(DESCRIBE, lambda: ctx.run(film, a))
    if a["op"] == "edit":
        page = {"page": await asyncio.to_thread(canvas.after_edit, films.open_film(out["film"]))}
    return {**(telling.tell(out["film"], out, a["op"] == "canvas") if "film" in out else out), **page, **card}

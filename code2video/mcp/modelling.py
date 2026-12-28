from __future__ import annotations

import asyncio
import os
import re
import sys
import threading
import time
from collections import defaultdict
from contextlib import contextmanager
from pathlib import Path

from .. import apps3d
from ..agent.build import _close
from ..agent.client import Stopped, film_sections, levels, root_composition
from ..apps3d import results
from ..render.reuse import pack
from . import canvas, films, jobs, models, papers, publishing, scope, server
from .films import Film
from .models import SCRIPT, Model

SETTING = "Code2Video.ModelScripts"
AT_ONCE = 2
FROM = ("script", "src", "replace", "back")
SLOTS = threading.Semaphore(AT_ONCE)
OWN: dict[tuple[str, ...], threading.Lock] = defaultdict(threading.Lock)
MODULE = re.compile(r"[A-Za-z_]\w{0,63}")


def _plain(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _named(film: Film, a: dict) -> Model:
    part, mine = a["part"], [m.name for m in models.of_film(film, a["part"]) if m.part == a["part"]]
    if "name" not in a and len(mine) != 1:
        raise ValueError(f"name: say which model of part {part!r}: {', '.join(mine)}" if mine else
                         f"name: part {part!r} has no model yet, give the new one a name")
    return Model(film, part, a.get("name") or mine[0])


def _modules(given: dict) -> dict[str, str | None]:
    out = {}
    for name, text in given.items():
        stem = name.removesuffix(".py")
        if not MODULE.fullmatch(stem) or f"{stem}.py" == SCRIPT:
            raise ValueError(f"modules {name!r}: a module is named as Python imports it, letters, digits and _, and not script")
        if stem in sys.stdlib_module_names:
            raise ValueError(f"modules {name!r}: Python has a module of its own called {stem}; name yours {stem}_parts")
        if text is not None and not isinstance(text, str):
            raise ValueError(f"modules {name!r}: give the module's text, or null to take it away")
        out[f"{stem}.py"] = text
    return out


def _with(texts: dict[str, str], modules: dict) -> dict[str, str]:
    given = _modules(modules)
    for name, text in given.items():
        if text is None and name not in texts:
            raise ValueError(f"modules: no module {name}{_close(name, texts)}; kept: {', '.join(texts.keys() - {SCRIPT}) or 'none'}")
    return {k: _plain(v) for k, v in {**texts, **given}.items() if v is not None}


def _replaced(texts: dict[str, str], changes: list[dict]) -> dict[str, str]:
    texts = dict(texts)
    for i, c in enumerate(changes):
        old, new = _plain(c["old"]), _plain(c["new"])
        at = {name: text.count(old) for name, text in texts.items() if old and old in text}
        if sum(at.values()) != 1:
            where = ", ".join(f"{n} in {name}" for name, n in at.items())
            raise ValueError(f"replace[{i}]: old is in the kept text {sum(at.values())} times{f' ({where})' if where else ''}, and it must be there once; "
                             "nothing was changed. read true gives the text")
        name = next(iter(at))
        texts[name] = texts[name].replace(old, new)
    return texts


def _from_input(src: str) -> str:
    from ..media import MediaResolver, plain_ref
    ref = plain_ref(src)
    if not ref.startswith("input:"):
        raise ValueError(f"src {src!r}: name a script file in ComfyUI's input folder, input:<path>")
    return MediaResolver(allow_files=False).resolve(ref).read_text(encoding="utf-8-sig")


def _asked(m: Model, a: dict) -> dict[str, str]:
    given = [k for k in FROM if k in a]
    if len(given) > 1:
        raise ValueError(f"{' and '.join(given)}: give one of them")
    if "back" in a:
        if "modules" in a:
            raise ValueError("back takes the modules of that run too: give it without modules")
        return m.of_run(a["back"])
    texts = models.texts_in(m.folder)
    if "script" in a or "src" in a:
        texts[SCRIPT] = _plain(a["script"] if "script" in a else _from_input(a["src"]))
    if "modules" in a:
        texts = _with(texts, a["modules"])
    if SCRIPT not in texts:
        raise ValueError(f"model {m.name} has no script yet: give script, or src")
    return _replaced(texts, a["replace"]) if "replace" in a else texts


def _facts(film: Film, part: str) -> dict:
    wf = film.workflow()
    parts, comps = scope.names(wf), [c for _, c, _ in film_sections(wf)]
    at, near = scope.section_of(wf, part), next((path for path in reversed(levels(part)) if path in parts), None)
    timed = bool(at) or not scope.inside(part, models.ASSETS) and (not comps or near is not None and (
        near == part or not any(near in levels(name) for _, _, name in film_sections(wf))))
    try:
        comps = [comps[int(at) - 1]] if at else comps or [root_composition(wf)]
        made = [c["canvas"] for c in server.place(film.name).described(wf, [[c, 0] for c in comps])]
        return {"fps": made[0]["fps"], "frames": sum(round(c["duration"] * c["fps"]) for c in made) if timed else None}
    except (RuntimeError, ValueError, OSError):
        said = next((v for c in comps if type(v := wf[c]["inputs"].get("fps")) in (int, float)), 30)
        return {"fps": said, "frames": None}


def _versions(app: apps3d.App) -> dict[str, str]:
    return {app.name: app.found()["version"], "pack": pack()}


def _pinned(film: Film, now: dict[str, str]) -> list[str]:
    with films._lock:
        held = Film(film.name).meta.get("pinned") or {}
        if now.keys() - held.keys():
            films.remember(film.name, pinned={**now, **held})
    return [f"this run used {k} {v}, and the film is pinned to {k} {held[k]}: what it makes can differ from the rest of the film. The film's lead moves "
            "the film to the versions of today with part \"\" and pin true" for k, v in now.items() if k in held and held[k] != v]


def _where(error: dict, folder: Path, shared: Path) -> dict:
    for file, line, code in reversed(error["at"]):
        if Path(file).parent in (folder, shared):
            return {"problem": error["problem"], "file": Path(file).name, "line": line, "code": code}
    return {"problem": error["problem"]}


def _settle(made: Path, to: Path, job: jobs.Job) -> None:
    end = time.monotonic() + 30
    while True:
        job.beat()
        try:
            return os.replace(made, to)
        except PermissionError:
            if time.monotonic() > end:
                raise
            time.sleep(0.2)


def _make(film: Film, m: Model, app: apps3d.App, texts: dict, shared: Path, job: jobs.Job) -> dict:
    begun, now = time.monotonic(), _versions(app)
    n = m.begin(texts, films.version(models.texts_in(shared)), app=app.name, app_version=now[app.name], pack=now["pack"])
    state, out, made = "stopped", {}, None
    try:
        m.files(n).mkdir(parents=True, exist_ok=True)
        other = _pinned(film, now)
        facts = {**_facts(film, m.part), "cache": str(m.files(n))}
        made = app.run(m.folder / SCRIPT, m.folder, shared, m.made, facts, job)
        head = {"name": m.name, "part": m.part, "app": app.name, "run": n}
        if made.error:
            state, before = "failed", m.last
            error = _where(made.error, m.folder, shared)
            out = {"ok": False, **head, "error": error, "printed": made.log[-4000:], "seconds": round(time.monotonic() - begun, 1),
                   **({"still_there": f"{before['src']} of run {before['run']}"} if before else {}), **({"notes": other} if other else {})}
            return out
        job.beat("the script is done, reading what it made")
        told = results.told(results.read(made.file, job), results.space(models.contracts(film, m.part), m.part), facts["fps"])
        _settle(made.file, m.made / f"{m.name}{made.file.suffix}", job)
        out = {"ok": True, **head, "format": made.file.suffix, "src": m.src(made.file.suffix), **told, "printed": made.log[-2000:],
               "seconds": round(time.monotonic() - begun, 1), **({"notes": [*told.get("notes", []), *other]} if other else {})}
        with films._lock:
            film.put(f"models/{m.at}/result.json", out)
        state = "ok"
        return out
    except Stopped:
        raise
    except Exception as e:
        state, out = "failed", {"error": {"problem": str(e)}, "seconds": round(time.monotonic() - begun, 1)}
        raise
    finally:
        if made and made.file:
            made.file.unlink(missing_ok=True)
        m.keep_files((m.last or {}).get("run"))
        m.end(n, state=state, **{k: out[k] for k in ("error", "triangles", "instances", "seconds") if k in out})


@contextmanager
def _turn(lock, text: str, job: jobs.Job):
    while not lock.acquire(timeout=0.2):
        job.beat(text)
    try:
        yield
    finally:
        lock.release()


def _work(film: Film, m: Model, app: apps3d.App, texts: dict, shared: Path, job: jobs.Job) -> dict:
    with _turn(OWN[film.name, m.at], "waiting for the run before to stop", job), _turn(SLOTS, f"waiting: {AT_ONCE} scripts run at once on this machine", job):
        return _make(film, m, app, texts, shared, job)


def _publish(m: Model, asset: str, job: jobs.Job) -> dict:
    with _turn(OWN[m.film.name, m.at], "waiting for the script that runs", job), _turn(OWN[(asset.lower(),)], "waiting for another version of the asset", job):
        return publishing.publish(Model(m.film, m.part, m.name), asset, job)


def _paged(out: dict, first: int = 0) -> dict:
    shown, more = films.page([(o["name"], o) for o in out.get("objects") or []])
    return out if more is None else {**out, "objects": [o for _, o in shown], "more_objects": f"c2v_model with read true and offset {first + more}"}


def _listed(film: Film, part: str) -> list[dict]:
    return [m.summary() for m in models.of_film(film, part)]


def _read(film: Film, a: dict) -> dict:
    part, offset = a["part"], a.get("offset", 0)
    if not part:
        items, head = [(f"module {k}", v) for k, v in models.texts_in(film.folder / "shared").items()], {"models": _listed(film, part), "pinned": film.meta.get("pinned") or {}}
    else:
        under = _listed(film, part)
        if not under:
            papers.check_part(film, film.workflow(), part)
        if "name" not in a and [m["part"] for m in under].count(part) != 1:
            return {"film": film.name, "part": part, "models": under}
        m = _named(film, a)
        if not m.meta:
            raise ValueError(f"no model {m.name!r}; part {part!r} has: {', '.join(x['name'] for x in under) or 'none'}")
        last, texts = m.last or {}, models.texts_in(m.folder)
        items = [("script" if k == SCRIPT else f"module {k}", texts[k]) for k in sorted(texts, key=lambda k: (k != SCRIPT, k))]
        items += [(f"object {i}", o) for i, o in enumerate(last.pop("objects", []))]
        head = {**m.summary(), "history": m.told()[-20:],
                **({"last_result": last} if last else {})}
    shown, more = films.page(items, offset)
    own = dict(shown)
    return {"film": film.name, **head, **({"script": own.pop("script")} if "script" in own else {}),
            **({"modules": mods} if (mods := {k.removeprefix("module "): v for k, v in own.items() if k.startswith("module ")}) else {}),
            **({"objects": objects} if (objects := [v for k, v in own.items() if k.startswith("object ")]) else {}),
            **({"next_offset": more} if more else {})}


def _remove(film: Film, a: dict) -> dict:
    part = a["part"]
    if extra := a.keys() - {"film", "part", "remove", "wait"}:
        raise ValueError(f"remove names the models itself: give it without {', '.join(sorted(extra))}")
    known = {f"{m.part}/{m.name}".removeprefix(f"{part}/"): m for m in models.of_film(film, part)}
    if gone := [name for name in a["remove"] if name not in known]:
        raise ValueError(f"remove: no model {gone[0]!r}{_close(gone[0], known)} in {scope.called(part) if part else 'the film'}; it has: {', '.join(known) or 'none'}")
    mine = {name: known[name] for name in a["remove"]}
    if used := [f"{name} is shown by {', '.join(by)}" for name, m in mine.items() if (by := m.shown_by())]:
        raise ValueError(f"remove: {'; '.join(used)}. Nothing was removed: take the node away or give it another src first")
    out = []
    for m in mine.values():
        if job := m.job():
            job.stop.set()
            job.done.exception(60)
        with OWN[film.name, m.at]:
            m.remove()
        out.append({"name": m.name, "part": m.part, **({"stopped": "its script was running"} if job else {}),
                    **({"published_versions_stay": m.meta["published"]} if "published" in m.meta else {})})
    return {"film": film.name, "part": part, "removed": out, "models": _listed(film, part)}


def _share(film: Film, a: dict) -> dict:
    if wrong := [k for k in ("name", "script", "src", "back", "publish") if k in a]:
        raise ValueError(f"{', '.join(wrong)}: part \"\" keeps the modules that every script of the film can import, nothing runs there; give modules, or "
                         "replace to change them. A script belongs to a part with a name")
    if not a.keys() & {"modules", "replace", "pin"}:
        raise ValueError("part \"\": give modules, or replace, or read true, or pin true")
    if a.get("pin"):
        films.remember(film.name, pinned=_versions(apps3d.pick(a.get("app"))))
    folder = film.folder / "shared"
    with films._lock:
        texts = _with(models.texts_in(folder), a.get("modules") or {})
        texts = _replaced(texts, a["replace"]) if "replace" in a else texts
        models.lay(folder, texts)
    now = films.version(texts)
    older = [{"name": m.name, "part": m.part} for m in models.of_film(film) if m.runs and m.runs[-1]["shared"] != now]
    return {"film": film.name, "part": "", "shared": sorted(texts), **({"pinned": Film(film.name).meta["pinned"]} if a.get("pin") else {}), **({"ran_with_other_shared_modules": older} if older else {})}


def _prepared(film: Film, a: dict) -> tuple[Model, apps3d.App, dict]:
    app, m = apps3d.pick(a.get("app")), _named(film, a)
    with films._lock:
        texts = _asked(m, a)
        models.lay(m.folder, texts)
        m.change()
    return m, app, texts


def _open(a: dict) -> Film:
    if not canvas.settings().get(SETTING, True):
        raise ValueError("c2v_model is turned off in ComfyUI's settings: Code2Video, 3D applications. Only the user turns it on")
    films.part_path("part", a["part"])
    return films.open_film(a["film"])


async def _publishing(film: Film, m: Model, ask: dict, a: dict) -> dict:
    asset, extra = publishing.named(a["publish"]), ask.keys() - {"part", "name", "publish"}
    if extra:
        raise ValueError(f"publish takes the model of its last good run: give it without {', '.join(sorted(extra))}")
    if m.running():
        raise ValueError(f"the script of model {m.name} runs: publish it when it has ended")
    return await jobs.settle(film.name, "model", asset, ask, a.get("wait"), lambda job: _publish(m, asset, job), f"{m.part}/{m.name} as {asset}", ask)


async def run(a: dict) -> dict:
    film = await asyncio.to_thread(_open, a)
    if a.get("read"):
        return await asyncio.to_thread(_read, film, a)
    if "remove" in a:
        film, page = await canvas.current(film.name)
        return {**await asyncio.to_thread(_remove, film, a), **page}
    if not a["part"]:
        return await asyncio.to_thread(_share, film, a)
    m = await asyncio.to_thread(_named, film, a)
    ask = {**{k: v for k, v in a.items() if k not in ("film", "wait")}, "name": m.name}
    if "pin" in a:
        raise ValueError("pin is for the whole film: give it with part \"\"")
    if "publish" in a:
        return await _publishing(film, m, ask, a)
    bare = not ask.keys() & {*FROM, "modules"}
    again = {"part": m.part, "name": m.name}
    job = jobs.known(film.name, "model", lambda known: "publish" not in known and (known["part"], known["name"]) == (m.part, m.name) and (bare or known == ask))
    shared, does = film.folder / "shared", {"name": m.name}
    if job:
        out = await jobs.settle(film.name, "model", job.version, ask, a.get("wait"), lambda job: {}, job.scope, does, again)
    else:
        await asyncio.to_thread(jobs.afford, film.name, m.part)
        m, app, texts = await asyncio.to_thread(_prepared, film, a)
        version = films.version(m.name, app.name, texts, models.texts_in(shared))
        out = await jobs.settle(film.name, "model", version, ask, a.get("wait"), lambda job: _work(film, m, app, texts, shared, job), m.part, does, again)
    return _paged(out, len(models.texts_in(m.folder)))

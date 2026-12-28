from __future__ import annotations

import asyncio
import json
from typing import Any

from ..agent import work, workflow
from . import films, media, server
from .films import Film

LOOK = "another file is another picture: look at it with c2v_frames before anything is placed or timed on it"
STAYS = ("these were changed after the film was first written and this edit held an earlier value, so they stay as they are; "
         "values {\"<node>.<name>\": value} changes one")
BACK = ("the user had set these. Where the request is not about that very field, put it back before you render: values "
        "{\"<node>.<name>\": value}, a file with set")
THOSE = "where this film says or shows the same thing, it takes these. The user can have run that card since, so its video may show them already"


def _broken(wf: dict) -> bool:
    return any(f.level == "error" for f in workflow.problems(wf))


def values_of(wf: dict) -> dict[str, Any]:
    try:
        laid = work.film_of(wf, server.place())
        return {f"{f['node']}.{f['name']}": f["value"] for f in laid.fields([user or comp for user, comp in laid.uses])}
    except (ValueError, RuntimeError, KeyError, OSError):
        return {}


def _plain(wf: dict, key: str) -> tuple[str, str] | None:
    node = max((k for k in wf if key.startswith(k + ".")), key=len, default=None)
    return (node, key[len(node) + 1:]) if node else None


def _held(wf: dict, now: dict, key: str) -> Any:
    at = _plain(wf, key)
    return now[key] if key in now else at and wf[at[0]]["inputs"].get(at[1])


def _written(wf: dict, now: dict, key: str, value: Any) -> dict:
    if key in now:
        return work.film_of(wf, server.place()).change({key: value}).wf
    node, name = _plain(wf, key)
    return {**wf, node: {**wf[node], "inputs": {**wf[node]["inputs"], name: value}}}


def _record(records: dict, key: str, was: list, value: Any, by: str) -> dict:
    earlier = [*was, *(records.get(key) or {"was": []})["was"]]
    return {"value": value, "by": by, "was": [x for i, x in enumerate(earlier) if x != value and x not in earlier[:i]]}


def marked(records: dict, before: dict, after: dict, by: str) -> dict:
    return {**records, **{k: _record(records, k, [before[k]], v, by) for k, v in after.items() if k in before and before[k] != v}}


def by_user(film: Film) -> dict[str, Any]:
    return {k: r["value"] for k, r in (film.meta.get("set") or {}).items() if r["by"] == "user"}


def _place_of(key: str, wf: dict, now: dict) -> str | None:
    if key in now or _plain(wf, key) and _held(wf, now, key) is not None:
        return key
    name = key.rpartition(".")[2]
    same = [k for k in now if k.rpartition(".")[2] == name]
    return same[0] if len(same) == 1 else None


def rewritten(records: dict, wf: dict, asked: dict) -> tuple[dict, dict, dict]:
    if not records or _broken(wf):
        return wf, records, {}
    now, out, stays, lost, gone = values_of(wf), {}, {}, {}, {}
    for key, r in records.items():
        at, mine = _place_of(key, wf, now), r["by"] == "user"
        if at is None:
            gone |= {key: r["value"]} if mine else {}
            continue
        held = _held(wf, now, at)
        if held != r["value"] and held in r["was"] and (at in now or at not in asked):
            try:
                wf = _written(wf, now, at, r["value"])
                held = stays[at] = r["value"]
            except ValueError:
                pass
        if held == r["value"]:
            out[at] = r
        elif mine:
            lost[at] = {"the_user_set": r["value"], "now": held}
    return wf, out, {k: v for k, v in {"stays": stays, "lost": lost, "gone": gone}.items() if v}


def laid(records: dict, before: dict, after: dict, values: dict) -> tuple[dict, dict]:
    changed = {k for k in after if k in before and before[k] != after[k]}
    lost = {k: {"the_user_set": records[k]["value"], "now": after[k]} for k in changed if (records.get(k) or {}).get("by") == "user"}
    back = {k for k in changed if values.get(k, values.get(k.rpartition(".")[2])) is None}
    return {k: r for k, r in marked(records, before, after, "agent").items() if k not in back}, lost


def told(said: dict, lost: dict) -> dict:
    lost = {**said.get("lost", {}), **lost}
    return {**({"stays": said["stays"], "stays_because": STAYS} if said.get("stays") else {}),
            **({"changed_what_the_user_set": lost, "about_that": BACK} if lost else {}),
            **({"gone_with_a_value_of_the_user": said["gone"]} if said.get("gone") else {})}


def _name(item: dict) -> str:
    path = item.get("path")
    return item["input"] if not path else path[-2] if len(path) > 1 else path[0]


def _at(item: dict) -> str:
    return json.dumps([str(item["node"]), item["input"], *(item.get("path") or [])], ensure_ascii=False)


def on_card(payload: dict) -> dict[str, Any]:
    return {_at(x): x["value"] for x in (*payload["fields"], *payload["media"])}


def take(film: Film, shown: list[dict]) -> tuple[Film, dict]:
    wf, known = film.workflow(), film.meta.get("card") or {}
    if _broken(wf):
        return film, {}
    ids = {str(num): k for k, num in (film.meta.get("numbers") or {}).items()}
    now, records, news, refused = values_of(wf), dict(film.meta.get("set") or {}), {}, {}
    seen, files = dict(known), {_at(m): m["value"] for m in media.used(wf)}
    for x in shown:
        own = {**x, "node": ids.get(str(x["node"]), str(x["node"]))}
        key, value, at = f"{own['node']}.{_name(x)}", x["value"], _at(x)
        if own["node"] not in wf or x.get("path") and key not in now:
            continue
        held = files.get(_at(own), _held(wf, now, key))
        if isinstance(held, list):
            continue
        seen[at] = value
        if value == known.get(at, held):
            continue
        if value != held:
            try:
                wf = _written(wf, now, key, value)
            except ValueError as e:
                refused[key] = f"the card has {json.dumps(value, ensure_ascii=False)} and the film cannot take it: {e}"
                continue
        records[key] = _record(records, key, [held], value, "user")
        news[key] = {"was": held, "now": value, **({"file": LOOK} if _at(own) in files else {})}
    if news:
        film = films.save(film, wf, film.rev, set=records, card=seen)
    elif seen != known:
        films.remember(film.name, card=seen)
        film = Film(film.name)
    said = {**({"changed": news} if news else {}), **({"not_taken": refused} if refused else {})}
    return film, {"changed_on_the_card": said} if said else {}


async def sync(film: Film) -> tuple[Film, dict]:
    read = server.host_values()
    try:
        shown = await read(film.name) if read else None
    except (ValueError, RuntimeError) as e:
        return film, {"card_not_read": f"what the user set there since the last call is not known: {e}"}
    return (film, {}) if shown is None else await asyncio.to_thread(take, film, shown)


async def elsewhere(name: str | None) -> dict:
    out = {}
    for film in map(Film, films.names()) if server.host_values() else ():
        if film.name != name and film.meta.get("delivered") and film.meta.get("made_by") == server.session():
            now, said = await sync(film)
            if "card_not_read" in said:
                return said
            out |= {now.name: mine} if (mine := by_user(now)) else {}
    return {"set_by_the_user_in_other_films": out, "about_those": THOSE} if out else {}

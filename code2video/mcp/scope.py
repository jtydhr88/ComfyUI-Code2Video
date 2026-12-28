from __future__ import annotations

import json

from ..agent.build import _close
from ..agent.client import _links, film_renders, film_sections, levels, part_of
from ..agent.work import target

SCENE = "C2V_3DScene"
EITHER = "give part or section, one of them"


def inside(path: str, part: str) -> bool:
    return path == part or path.startswith(part + "/")


def owner(key: str, wf: dict) -> str | None:
    return max((k for k in wf if key.startswith(k + ".")), key=len, default=None)


def called(path: str) -> str:
    return f"part {path!r}" if path else "the outer canvas"


def names(wf: dict) -> list[str]:
    return sorted({path for n in wf.values() for path in levels(part_of(n))})


def unknown(wf: dict, part: str) -> str:
    known = names(wf)
    return f"no part {part!r}{_close(part, known)}; the film's parts: {', '.join(known) or 'none'}"


def exists(wf: dict, part: str) -> bool:
    return not part or part in names(wf)


def nodes(wf: dict, part: str) -> dict:
    if not exists(wf, part):
        raise ValueError(unknown(wf, part))
    return {k: n for k, n in wf.items() if inside(part_of(n), part)}


def changed(old: dict, new: dict) -> dict[str, set[str]]:
    return {k: {part_of(wf[k]) for wf in (old, new) if k in wf} for k in {**old, **new} if old.get(k) != new.get(k)}


def counted(counts: dict[str, int], old: dict, new: dict) -> dict[str, int]:
    touched = {path for at in changed(old, new).values() for part in at for path in levels(part) or [""]}
    return {**counts, **{path: counts.get(path, 0) + 1 for path in touched}}


def held(part: str, old: dict, new: dict, add: dict) -> None:
    for k in add:
        if k in old and not inside(part_of(old[k]), part):
            raise ValueError(f"add {k}: this id is taken by a {old[k]['class_type']} in {called(part_of(old[k]))}; give your node another id")
    for k, at in changed(old, new).items():
        for path in at:
            if not inside(path, part):
                raise ValueError(f"node {k} belongs to {called(path)}, outside {called(part)}. An edit with part {json.dumps(part, ensure_ascii=False)} changes "
                                 "the nodes of that part and may link to any other; a change across parts is an edit without part")


def reached(wf: dict, *roots: str) -> dict:
    out, todo = {}, [*roots]
    while todo:
        k = todo.pop()
        if k in wf and k not in out:
            out[k] = wf[k]
            todo += [v[0] for _, v in _links(wf[k])]
    return out


def users(wf: dict, own: dict) -> set[str]:
    out, todo = set(), set(own)
    while todo:
        out |= todo
        todo = {k for k, n in wf.items() if k not in out and any(v[0] in todo for _, v in _links(n))}
    return out


def section_of(wf: dict, part: str) -> str | None:
    top = part.split("/")[0]
    at = [str(i) for i, (render, _, _) in enumerate(film_sections(wf), 1) if top and part_of(wf[render]).split("/")[0] == top]
    return at[0] if len(at) == 1 else None


def of_work(wf: dict, a: dict) -> tuple[str | None, dict, dict]:
    part, section, renders = a.get("part"), a.get("section"), [render for render, _, _ in film_sections(wf)]
    if part is not None:
        if section is not None:
            raise ValueError(EITHER)
        nodes(wf, part)
        at, n = part, section_of(wf, part)
    elif section is None or not renders:
        return section, wf, a
    else:
        render = target(wf, None, section)[2]
        at, n = part_of(wf[render]).split("/")[0] or render, str(renders.index(render) + 1)
    return at, reached(wf, renders[int(n) - 1]) if n else wf, {**{k: v for k, v in a.items() if k != "part"}, "section": n}


def told_on(wf: dict, part: str) -> set[str]:
    own, section = nodes(wf, part), section_of(wf, part)
    ends = [(render, comp) for i, (render, comp, _) in enumerate(film_sections(wf), 1) if section in (None, str(i))] or [
        (render, *(v[0] for _, v in _links(wf[render]))) for render in film_renders(wf)]
    return {*own, *(k for end in ends for k in end), *(k for k in users(wf, own) if wf[k]["class_type"] == SCENE)}

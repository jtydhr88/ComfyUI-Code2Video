from __future__ import annotations

import hashlib
import json

from ..agent.build import _close
from . import films, scope
from .films import Film

INDEX = "papers.json"
PIECE = 4000


def _index(film: Film) -> dict[str, dict]:
    return film.read(INDEX) or {}


def _shown(entry: dict) -> dict:
    return {k: entry[k] for k in ("rev", "length")}


def listed(film: Film) -> dict[str, dict]:
    return {name: _shown(e) for name, e in sorted(_index(film).items())}


def _unknown(name: str, known: dict) -> str:
    return f"no paper {name!r}{_close(name, known)}; the film's papers: {', '.join(sorted(known)) or 'none'}"


def _held(name: str, part: str, wf: dict) -> None:
    owner = max((path for path in scope.names(wf) if name.startswith(path + "/")), key=len, default="")
    if name.startswith(part + "/") if part else not owner:
        return
    raise ValueError(f"paper {name!r} belongs to {scope.called(owner) if owner else 'the whole film'}, outside {scope.called(part)}. An edit with part "
                     f"{json.dumps(part, ensure_ascii=False)} writes the papers {f'under {part}/' if part else 'of the whole film'}; any paper can be read")


def check(film: Film, wf: dict, given: dict, part: str | None) -> None:
    if not isinstance(given, dict):
        raise ValueError("papers: to write, give {\"<name>\": \"<text>\"}; null takes a paper away")
    known = _index(film)
    for name, text in given.items():
        if not all(word and word == word.strip() for word in name.split("/")):
            raise ValueError("papers: a paper's name is a name, or names joined by / (\"contract\", \"Card 1/report\"); "
                             f"got {json.dumps(name, ensure_ascii=False)}")
        if part is not None:
            _held(name, part, wf)
        if text is None and name not in known:
            raise ValueError(_unknown(name, known))
        if text is not None and not isinstance(text, str):
            raise ValueError(f"papers {name}: a paper is a text, got {json.dumps(text, ensure_ascii=False)[:80]}")


def put(film: Film, given: dict) -> dict:
    folder = film.folder / "papers"
    with films._lock:
        known = _index(films.open_film(film.name))
        for name, text in given.items():
            if text is None:
                if gone := known.pop(name, None):
                    (folder / gone["file"]).unlink(missing_ok=True)
                continue
            text = text.replace("\r\n", "\n").replace("\r", "\n")
            file = f"{films.file_name(name, 'paper')}-{hashlib.sha256(name.encode()).hexdigest()[:8]}.md"
            films._put(folder / file, text)
            known[name] = {"file": file, "rev": known.get(name, {}).get("rev", 0) + 1, "length": len(text)}
        film.put(INDEX, known)
    return {name: _shown(known[name]) if name in known else None for name in given}


def read(film: Film, names: list[str], offset: int) -> tuple[dict, int | None]:
    with films._lock:
        known = _index(film)
        for name in names:
            if name not in known:
                raise ValueError(_unknown(name, known))
        texts = {name: (film.folder / "papers" / known[name]["file"]).read_text(encoding="utf-8") for name in names}
    pieces = [(name, (at, text[at:at + PIECE])) for name, text in texts.items() for at in range(0, len(text) or 1, PIECE)]
    shown, more = films.page(pieces, offset, lambda text: len(text.encode()))
    out: dict[str, dict] = {}
    for name, (at, text) in shown:
        if name in out:
            out[name]["text"] += text
        else:
            out[name] = {**_shown(known[name]), **({"from": at} if at else {}), "text": text}
    return out, more

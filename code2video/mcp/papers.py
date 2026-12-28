from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Iterator, NamedTuple

from ..agent.build import _close
from ..agent.client import levels
from . import films, scope
from .films import Film

INDEX = "papers.json"
PIECE = 4000
NAMED = 30
VERSIONS = "versions.txt"
ROW = 48
TAIL = 1 << 16
ASKED = ("papers: to read, give the names, [\"<name>\", ...], or {\"<name>\": {\"rev\": 3}} for a version of before, "
         "{\"<name>\": {\"last\": 40}} for its last 40 lines, {\"<name>\": {}} for the whole text of now")


class Version(NamedTuple):
    rev: int
    base: int
    size: int
    length: int

    def shown(self) -> dict:
        return {"rev": self.rev, "length": self.length}


def _plain(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _index(film: Film) -> dict[str, str]:
    return film.read(INDEX) or {}


def _folder(film: Film, name: str) -> Path:
    return film.folder / "papers" / f"{films.file_name(name, 'paper')[:40]}-{hashlib.sha256(name.encode()).hexdigest()[:16]}"


def _version(folder: Path, rev: int | None = None) -> Version:
    with films._lock, open(folder / VERSIONS, "rb") as f:
        last = f.seek(0, 2) // ROW
        rev = rev or last
        if rev > last:
            raise ValueError(f"it is at rev {last}, there is no rev {rev}")
        f.seek((rev - 1) * ROW)
        return Version(rev, *map(int, f.read(ROW).split()))


def _write(path: Path, at: int, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "r+b" if path.exists() else "wb") as f:
        f.seek(at)
        f.write(data)
        f.truncate()


def _whole(folder: Path, was: Version, text: str) -> Version:
    data = _plain(text).encode()
    _write(folder / f"{was.rev + 1}.md", 0, data)
    return Version(was.rev + 1, was.rev + 1, len(data), len(_plain(text)))


def _longer(folder: Path, was: Version, text: str) -> Version:
    text = _plain(text)
    text += "" if text.endswith("\n") else "\n"
    if not was.base:
        return _whole(folder, was, text)
    file = folder / f"{was.base}.md"
    if was.size:
        with open(file, "rb") as f:
            f.seek(was.size - 1)
            text = text if f.read(1) == b"\n" else "\n" + text
    data = text.encode()
    _write(file, was.size, data)
    return Version(was.rev + 1, was.base, was.size + len(data), was.length + len(text))


def parts_of(film: Film, wf: dict) -> set[str]:
    return {*scope.names(wf), *(path for part in _index(film).values() for path in levels(part))}


def _owner(name: str, parts: set[str]) -> str:
    return next((path for path in reversed(levels(name)[:-1]) if path in parts), "")


def exists(film: Film, wf: dict, part: str) -> bool:
    return scope.exists(wf, part) or any(name.startswith(part + "/") for name in _index(film))


def check_part(film: Film, wf: dict, part: str | None) -> None:
    if part is not None and not exists(film, wf, part):
        raise ValueError(scope.unknown(sorted(parts_of(film, wf)), part))


def listed(film: Film, wf: dict, part: str | None) -> Iterator[tuple[str, dict]]:
    parts = parts_of(film, wf) if part == "" else set()
    for name in sorted(_index(film)):
        if name.startswith(part + "/") if part else part is None or not _owner(name, parts):
            if (v := _version(_folder(film, name))).base:
                yield name, v.shown()


def _unknown(film: Film, name: str) -> str:
    known = [name for name in sorted(_index(film)) if _version(_folder(film, name)).base]
    return (f"no paper {name!r}{_close(name, known)}; the film's papers: {', '.join(known[:NAMED]) or 'none'}"
            + (f" and {len(known) - NAMED} more, listed by op get with papers []" if len(known) > NAMED else ""))


def _held(name: str, part: str, parts: set[str]) -> None:
    owner = _owner(name, parts)
    if name.startswith(part + "/") if part else not owner:
        return
    raise ValueError(f"paper {name!r} belongs to {scope.called(owner) if owner else 'the whole film'}, outside {scope.called(part)}. An edit with part "
                     f"{json.dumps(part, ensure_ascii=False)} writes the papers {f'under {part}/' if part else 'of the whole film'}; any paper can be read")


def check(film: Film, wf: dict, given: dict, part: str | None) -> None:
    if not isinstance(given, dict):
        raise ValueError("papers: to write, give {\"<name>\": \"<text>\"}, or {\"<name>\": {\"append\": \"<lines>\"}} to add lines at its end; null takes a paper away")
    known, parts = _index(film), set() if part is None else parts_of(film, wf)
    for name, text in given.items():
        if not all(word and word == word.strip() for word in name.split("/")):
            raise ValueError("papers: a paper's name is a name, or names joined by / (\"contract\", \"Card 1/report\"); "
                             f"got {json.dumps(name, ensure_ascii=False)}")
        if part is not None:
            _held(name, part, parts)
        if text is None:
            _found(film, name, known, None)
        lines = text["append"] if isinstance(text, dict) and text.keys() == {"append"} else text
        if text is not None and not isinstance(lines, str):
            raise ValueError(f"papers {name}: a paper is a text, or {{\"append\": \"<lines>\"}}, got {json.dumps(text, ensure_ascii=False)[:80]}")


def put(film: Film, given: dict, part: str | None) -> dict:
    out = {}
    with films._lock:
        known = _index(films.open_film(film.name))
        owners = {name: max(known.get(name, ""), part or "", key=len) for name in given}
        for name, text in given.items():
            folder = _folder(film, name)
            was = _version(folder) if (folder / VERSIONS).is_file() else Version(0, 0, 0, 0)
            if text is None:
                now = Version(was.rev + 1, 0, 0, 0)
            else:
                now = _longer(folder, was, text["append"]) if isinstance(text, dict) else _whole(folder, was, text)
            _write(folder / VERSIONS, was.rev * ROW, f"{now.base} {now.size} {now.length}".ljust(ROW - 1).encode() + b"\n")
            out[name] = now.shown() if now.base else None
        if owners.items() - known.items():
            film.put(INDEX, known | owners)
    return out


def _asked(names) -> dict[str, dict]:
    wanted = {name: {} for name in names} if isinstance(names, list) else names
    for how in wanted.values():
        if not isinstance(how, dict) or how.keys() - {"rev", "last"} or any(type(v) is not int or v < 1 for v in how.values()):
            raise ValueError(f"{ASKED}; got {json.dumps(how, ensure_ascii=False)[:80]}")
    return wanted


def _found(film: Film, name: str, known: dict, rev: int | None) -> Version:
    if name not in known:
        raise ValueError(_unknown(film, name))
    try:
        v = _version(_folder(film, name), rev)
    except ValueError as e:
        raise ValueError(f"paper {name!r}: {e}") from None
    if not v.base:
        raise ValueError(f"paper {name!r} was taken away at rev {v.rev}; the text of before is rev {v.rev - 1}")
    return v


def _text(file: Path, size: int, last: int | None) -> str:
    with films._lock, open(file, "rb") as f:
        if last is None:
            return f.read(size).decode()
        back, data = TAIL, b""
        while len(data) < size and data[:-1].count(b"\n") < last:
            f.seek(max(size - back, 0))
            data = f.read(min(back, size))
            back *= 2
    return b"".join(data.splitlines(True)[-last:]).decode()


def read(film: Film, names, offset: int) -> tuple[dict, int | None]:
    wanted, known, pieces, heads = _asked(names), _index(film), [], {}
    for name, how in wanted.items():
        v = _found(film, name, known, how.get("rev"))
        text = _text(_folder(film, name) / f"{v.base}.md", v.size, how.get("last"))
        start = v.length - len(text)
        heads[name] = v.shown()
        pieces += [(name, (start + at, text[at:at + PIECE])) for at in range(0, len(text) or 1, PIECE)]
    shown, more = films.page(pieces, offset, lambda text: len(text.encode()))
    out: dict[str, dict] = {}
    for name, (at, text) in shown:
        if name in out:
            out[name]["text"] += text
        else:
            out[name] = {**heads[name], **({"from": at} if at else {}), "text": text}
    return out, more

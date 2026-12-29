from __future__ import annotations

import json
import os
import re
import threading
from functools import cached_property
from pathlib import Path

import numpy as np

from .native.code.store import SET, linked, packed, unpacked

FILM = re.compile(r"code2video/([^/]+)/([^/]+)$")
UNFIT = re.compile(r'[<>:"|?*\\\x00-\x1f]+')
VERSION = re.compile(r"v(\d+)")
RECORD = "shot.json"


def folder_of(output: Path, prefix: str, part: str) -> Path | None:
    found = FILM.match(prefix.replace("\\", "/"))
    if not found:
        return None
    names = [UNFIT.sub("-", x).strip(" .") for x in (part or found[2]).split("/")]
    return output / "code2video" / found[1] / "shots" / Path(*[x or "-" for x in names])


def versions(folder: Path) -> list[tuple[int, Path]]:
    if not folder.is_dir():
        return []
    return sorted((int(m[1]), Path(e.path)) for e in os.scandir(folder) if (m := VERSION.fullmatch(e.name)) and e.is_dir() and not linked(e))


class Shot:
    def __init__(self, folder: Path, facts: dict):
        self.folder, self.facts, self.at = folder, facts, 0
        self.used: dict[str, list[str]] = {}
        self.layers: dict[str, str] = {}
        self.lock = threading.Lock()
        made = versions(folder)
        self.files = {e.name: Path(e.path) for _, v in made for e in os.scandir(v) if SET.fullmatch(e.name) and e.is_file()}
        self.last = next((json.loads((v / RECORD).read_text(encoding="utf-8")) for _, v in reversed(made) if (v / RECORD).is_file()), None)
        unfinished = made and not (made[-1][1] / RECORD).is_file()
        self.version = made[-1][1] if unfinished else folder / f"v{(made[-1][0] if made else 0) + 1}"
        self.film = next(p for p in (folder, *folder.parents) if p.name == "shots")

    @cached_property
    def elsewhere(self) -> dict[str, Path]:
        return {f: Path(at, f) for at, _, files in os.walk(self.film) if VERSION.fullmatch(Path(at).name) for f in files if SET.fullmatch(f)}

    def _note(self, name: str, layer: str) -> None:
        with self.lock:
            self.layers[name] = layer
            names = self.used.setdefault(str(self.at), [])
            if name not in names:
                names.append(name)

    def get(self, name: str, w: int, h: int) -> np.ndarray | None:
        file = self.files.get(name) or self.elsewhere.get(name)
        got = file and unpacked(file, w, h)
        if got:
            self.files[name] = file
            self._note(name, got[0]["layer"])
        return got[1] if got else None

    def _place(self, name: str, layer: str, write) -> None:
        self.version.mkdir(parents=True, exist_ok=True)
        part = self.version / f"{name}.{os.getpid()}-{threading.get_ident()}"
        write(part)
        os.replace(part, self.version / name)
        self.files[name] = self.version / name
        self._note(name, layer)

    def put(self, name: str, picture: np.ndarray, layer: str) -> None:
        self._place(name, layer, lambda part: part.write_bytes(packed({"layer": layer}, picture)))


    def close(self) -> None:
        if not self.used:
            return
        frames = {k: self.used[k] for k in sorted(self.used, key=int)}
        record = json.loads(json.dumps({**self.facts, "frames": frames, "layers": {n: self.layers[n] for names in frames.values() for n in names}}))
        if self.last and {k: self.last.get(k) for k in record} == record:
            return
        self.version.mkdir(parents=True, exist_ok=True)
        where = {n: self.files[n].parent.relative_to(self.film).as_posix() for names in frames.values() for n in names if self.files[n].parent != self.version}
        (self.version / RECORD).write_text(json.dumps({**record, "kept_in": where}, indent=1), encoding="utf-8")

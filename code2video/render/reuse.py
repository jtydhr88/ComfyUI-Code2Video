from __future__ import annotations

import hashlib
import json
import os
import re
from functools import lru_cache
from importlib import metadata
from pathlib import Path

from .blender.find import find_blender

PACK = Path(__file__).resolve().parents[2]
SOURCES = ("code2video/*.py", "code2video/render/**/*", "code2video/kinds/**/*", "code2video/schema/**/*",
           "code2video/data/**/*", "code2video/vendor/**/*", "web/runtime/**/*")
LIBRARIES = ("av", "numpy", "pillow", "scipy", "torch")
PROMPTS = 16
BLENDER = re.compile(r'"engine": "blender"|\.blend\b', re.I)
_held: dict[str, set[str]] = {}


def _version(name: str) -> str | None:
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return None


@lru_cache(maxsize=1)
def renderer() -> list:
    files = sorted((p.relative_to(PACK).as_posix(), p.stat().st_size, p.stat().st_mtime_ns)
                   for s in SOURCES for p in PACK.glob(s) if p.is_file() and p.suffix != ".pyc")
    listed = [re.match(r"[\w.-]+", x).group()
              for x in (PACK / "requirements.txt").read_text(encoding="utf-8").splitlines() if x[:1].isalpha()]
    return [files, {n: _version(n) for n in (*LIBRARIES, *listed)}]


@lru_cache(maxsize=1)
def digest() -> str:
    h = hashlib.sha256()
    for p in sorted({p for s in SOURCES for p in PACK.glob(s) if p.is_file() and p.suffix != ".pyc"}):
        h.update(p.relative_to(PACK).as_posix().encode() + b"\0" + p.read_bytes().replace(b"\r\n", b"\n"))
    return h.hexdigest()[:16]


@lru_cache(maxsize=1024)
def _sha256(path: str, size: int, mtime_ns: int) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def content(path: str | Path) -> str | None:
    try:
        st = os.stat(path)
    except OSError:
        return None
    return _sha256(str(path), st.st_size, st.st_mtime_ns)


def blender(composition: dict) -> tuple[int, ...] | None:
    if not BLENDER.search(json.dumps(composition)):
        return None
    try:
        return find_blender().version
    except FileNotFoundError:
        return None


def key(composition: dict, resolver, *settings) -> str:
    folders = {k: str(v) for k, v in resolver.roots.items() if k != "temp"}
    return hashlib.sha256(json.dumps([composition, settings, folders, renderer(), blender(composition)], sort_keys=True).encode()).hexdigest()


def _folder(name: str) -> Path:
    import folder_paths
    return Path(folder_paths.get_system_user_directory("code2video")) / name


def layers() -> Path:
    return _folder("layers")


def held() -> set[str]:
    from comfy_execution.utils import get_executing_context
    context = get_executing_context()
    if context is None:
        return set()
    sets = _held.setdefault(context.prompt_id, set())
    while len(_held) > PROMPTS:
        _held.pop(next(iter(_held)))
    return sets


def _entry(key: str) -> Path:
    return _folder("renders") / f"{key}.json"


def find(key: str) -> Path | None:
    f = _entry(key)
    if not f.is_file():
        return None
    e = json.loads(f.read_text(encoding="utf-8"))
    same = all(content(p) == h for p, h in e["files"].items()) and _stamps(e.get("made") or ()) == (e.get("stamps") or [])
    return Path(e["video"]) if same else None


def _stamps(made) -> list:
    files = [f for p in map(Path, made) for f in (sorted(p.iterdir()) if p.is_dir() else [p])]
    return [[f.name, f.stat().st_size, f.stat().st_mtime_ns] for f in files if f.is_file()]


def keep(key: str, video: str | Path, resolver, made=()) -> None:
    f = _entry(key)
    f.parent.mkdir(parents=True, exist_ok=True)
    read = [p for p in resolver.used if p.parent != resolver.store]
    tmp = f.with_suffix(f".{os.getpid()}")
    tmp.write_text(json.dumps({"video": str(video), "files": {str(p): content(p) for p in (Path(video), *read)},
                               "made": [str(p) for p in made], "stamps": _stamps(made)}), encoding="utf-8")
    os.replace(tmp, f)

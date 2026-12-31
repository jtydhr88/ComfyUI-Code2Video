from __future__ import annotations

import hashlib
import json
import os
import re
from functools import lru_cache
from importlib import metadata
from pathlib import Path

from ..media import plain_ref
from .blender.find import find_blender

PACK = Path(__file__).resolve().parents[2]
SOURCES = {"film": ("code2video/*.py", "code2video/render/**/*", "code2video/kinds/**/*", "code2video/schema/**/*",
                    "code2video/data/**/*", "code2video/vendor/**/*", "web/runtime/**/*"),
           "code": ("code2video/render/native/*.py", "code2video/render/native/code/**/*", "code2video/render/native/text/**/*",
                    "code2video/data/**/*", "code2video/vendor/**/*"),
           "blender": tuple(f"code2video/render/blender/{n}.py" for n in (
               "apply", "build", "dense", "finish", "gltf_file", "handler", "instances", "lights", "living", "looks", "models", "moving", "nodes", "optics",
               "post", "sprites", "stage", "timed_file")) + ("code2video/render/native/three_d/studio.py",),
           "convert": tuple(f"code2video/render/blender/{n}.py" for n in ("export", "gltf_file", "moving", "source", "timed_file"))}
LIBRARIES = ("av", "numpy", "pillow", "scipy", "torch")
TEXT = (".py", ".js", ".json", ".glsl", ".frag", ".css", ".html", ".md", ".txt", ".svg")
REF = re.compile(r"(?:input|output|temp|sha256|file):[^\x00]+")
PROMPTS = 16
BLENDER = re.compile(r'"engine": "blender"|\.blend\b', re.I)
_held: dict[str, set[str]] = {}


def _version(name: str) -> str | None:
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return None


def _read(of: str):
    h = hashlib.sha256()
    for p in sorted({p for s in SOURCES[of] for p in PACK.glob(s) if p.is_file() and p.suffix != ".pyc"}, key=lambda p: p.relative_to(PACK).as_posix()):
        data = p.read_bytes()
        data = data.replace(b"\r\n", b"\n") if p.suffix in TEXT else data
        h.update(f"{p.relative_to(PACK).as_posix()} {len(data)}\n".encode() + data)
    return h


@lru_cache(maxsize=None)
def digest(of: str) -> str:
    h = _read(of)
    if of in ("film", "code"):
        listed = [re.match(r"[\w.-]+", x).group()
                  for x in (PACK / "requirements.txt").read_text(encoding="utf-8").splitlines() if x[:1].isalpha()]
        h.update(json.dumps({n: _version(n) for n in (*LIBRARIES, *listed)}).encode())
    return h.hexdigest()


@lru_cache(maxsize=1)
def pack() -> str:
    return _read("film").hexdigest()[:16]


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


def by_content(v, known: dict[str, str]):
    if isinstance(v, str):
        return known.get(v, v)
    if isinstance(v, dict):
        return {k: by_content(x, known) for k, x in v.items()}
    return [by_content(x, known) for x in v] if isinstance(v, (list, tuple)) else v


def known(prep) -> dict[str, str]:
    return {ref: content(prep.files[url.lstrip("/")]) for ref, url in prep.options.get("media", {}).items()}


def _refs(v):
    if isinstance(v, str):
        if REF.fullmatch(plain_ref(v)):
            yield v
    elif isinstance(v, (dict, list)):
        for x in v.values() if isinstance(v, dict) else v:
            yield from _refs(x)


def blender(composition: dict) -> tuple[int, ...] | None:
    if not BLENDER.search(json.dumps(composition)):
        return None
    try:
        return find_blender().version
    except FileNotFoundError:
        return None


def key(composition: dict, resolver, *settings) -> str:
    found = {ref: content(resolver.resolve(ref)) for ref in sorted(set(_refs(composition))) if resolver.exists(ref)}
    return hashlib.sha256(json.dumps([by_content(composition, found), settings, digest("film"), blender(composition)], sort_keys=True).encode()).hexdigest()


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
    read = [p for p in resolver.used if not (p.is_relative_to(resolver.store) or p.is_relative_to(resolver.models))]
    tmp = f.with_suffix(f".{os.getpid()}")
    tmp.write_text(json.dumps({"video": str(video), "files": {str(p): content(p) for p in (Path(video), *read)},
                               "made": [str(p) for p in made], "stamps": _stamps(made)}), encoding="utf-8")
    os.replace(tmp, f)

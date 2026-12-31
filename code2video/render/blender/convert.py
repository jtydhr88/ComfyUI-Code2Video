from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path

from ... import modelcache
from ...kinds.core_3d import BLENDER_EXT
from ...media import _one_at_a_time
from .. import shaders
from ..reuse import content, digest
from ..workers import WorkerError, watched
from .find import find_blender
from .pool import BLENDER

def _tag(*of) -> str:
    return hashlib.sha256(json.dumps(of).encode()).hexdigest()[:16]


def _listed(src: Path, folder: Path) -> Path:
    return folder / f"{src.stem}-{_tag(str(src), content(src))}.json"


def identity(src: Path, folder: Path) -> str:
    own = [content(f) for f in files_of(src, folder) if f != src]
    return _tag(content(src), sorted(own, key=str), digest("convert"), list(find_blender().version))


def files_of(src: Path, folder: Path) -> list[Path]:
    if src.suffix.lower() not in BLENDER_EXT:
        return []
    listed = _listed(src, folder)
    return [Path(f) for f in json.loads(listed.read_text(encoding="utf-8"))] if listed.is_file() else []


@_one_at_a_time
def converted(src: Path, folder: Path, owner=None) -> tuple[Path, Path, Path]:
    try:
        blender = ".".join(map(str, find_blender().version))
    except FileNotFoundError as e:
        raise FileNotFoundError(f"{src.name} is opened with Blender; without it, use a GLB model. {e}") from None
    listed, text = _listed(src, folder), f"converting {src.name} with Blender"

    def named() -> tuple[Path, Path, Path]:
        stem = f"{listed.stem}-{_tag([(str(f), content(f)) for f in files_of(src, folder)], digest('convert'))}-{blender}"
        return folder / f"{stem}.glb", folder / f"{stem}.blend", folder / f"{stem}.time"
    if listed.is_file() and modelcache.hold(named(), owner):
        return named()
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        made = [Path(tmp, name) for name in ("made.glb", "made.blend", "made.time", "files.json")]
        while not BLENDER.lock.acquire(timeout=0.1):
            shaders.asked(text)
        try:
            BLENDER.start()
            args = {"src": str(src), "glb": str(made[0]), "blend": str(made[1]), "time": str(made[2])}
            files = watched(BLENDER, "Blender", "convert", args, None, lambda: shaders.asked(text))[0]["files"]
        except WorkerError as e:
            raise ValueError(f"{src.name}: Blender could not convert it to GLB: {str(e).splitlines()[0]}") from None
        finally:
            BLENDER.lock.release()
        made[3].write_text(json.dumps(files), encoding="utf-8")
        os.replace(made[3], listed)
        out = named()
        modelcache.hold(out, owner)
        for f, dst in zip(made, out):
            os.replace(f, dst)
    modelcache.trim(folder)
    return out

from __future__ import annotations

import gc
import os
import shutil
import tempfile
import threading
import time
import weakref
from collections import defaultdict
from contextlib import suppress
from pathlib import Path

import psutil

from .media import settings

SETTING, GB = "Code2Video.ModelCache", 10
MADE = (".time", ".blend", ".glb")
_lock = threading.Lock()


def hold(files, owner) -> bool:
    mark = files[0].with_name(f"{files[0].stem}.{os.getpid()}-{id(owner):x}.hold")
    with _lock:
        if owner is not None and not mark.exists():
            mark.touch()
            weakref.finalize(owner, mark.unlink, missing_ok=True)
        there = all(f.is_file() for f in files)
        for f in files if there else ():
            os.utime(f, ns=(time.time_ns(), f.stat().st_mtime_ns))
    return there


def making(folder: Path) -> tempfile.TemporaryDirectory:
    return tempfile.TemporaryDirectory(prefix=f"made.{os.getpid()}-", suffix=".hold", dir=folder)


def _running(pid: int, since: float) -> bool:
    try:
        return psutil.Process(pid).create_time() <= since
    except psutil.Error:
        return False


def _models(folder: Path) -> tuple[dict[str, list], set[str]]:
    models, held = defaultdict(list), set()
    for f in folder.glob("*"):
        try:
            if f.suffix in MADE:
                models[f.stem].append((MADE.index(f.suffix), f, f.stat()))
            elif f.suffix == ".hold":
                name, _, by = f.stem.rpartition(".")
                if _running(int(by.split("-")[0]), f.stat().st_mtime):
                    held.add(name)
                elif f.is_dir():
                    shutil.rmtree(f)
                else:
                    f.unlink()
        except OSError:
            continue
    return models, held


def trim(folder: Path) -> None:
    with _lock:
        models, held = _models(folder)
        over = sum(st.st_size for files in models.values() for *_, st in files) - settings().get(SETTING, GB) * (1 << 30)
        if over > 0:
            from .render.blender.timed_file import _opened
            _opened.cache_clear()
            gc.collect()
            held = _models(folder)[1]
        for name, files in sorted(models.items(), key=lambda m: max(st.st_atime_ns for *_, st in m[1])):
            if over <= 0:
                return
            if name in held:
                continue
            try:
                for _, f, st in sorted(files):
                    f.unlink()
                    over -= st.st_size
            except OSError:
                continue


def tidy(folder: Path) -> None:
    trim(folder)
    there = {f.name.rsplit("-", 2)[0] for f in folder.glob("*.glb")}
    for f in folder.glob("*.json"):
        if f.stem not in there:
            with suppress(OSError):
                f.unlink()

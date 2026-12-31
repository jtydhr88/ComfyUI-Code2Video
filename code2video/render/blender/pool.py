from __future__ import annotations

from pathlib import Path

import psutil

from ..workers import KeptWorker
from .find import find_blender

LEAST, SHARE = 4 << 30, 16


def command() -> list[str]:
    return [find_blender().path, "--background", "--factory-startup", "--disable-autoexec", "--python-exit-code", "1",
            "--python", str(Path(__file__).with_name("worker.py").resolve()), "--"]


BLENDER = KeptWorker("blender.handler:Handler", "info", name="c2v-blender", start_timeout=120, exit_timeout=2, command=command)


def make_room() -> None:
    if BLENDER.loaded and BLENDER.rss() > max(LEAST, psutil.virtual_memory().total // SHARE):
        BLENDER.stop()

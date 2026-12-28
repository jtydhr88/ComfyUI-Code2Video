from __future__ import annotations

from pathlib import Path

from ..workers import KeptWorker
from .find import find_blender


def command() -> list[str]:
    return [find_blender().path, "--background", "--factory-startup", "--disable-autoexec", "--python-exit-code", "1",
            "--python", str(Path(__file__).with_name("worker.py").resolve()), "--"]


BLENDER = KeptWorker("blender.handler:Handler", "info", name="c2v-blender", start_timeout=120, exit_timeout=2,
                     command=command, protocol_stream="stderr")

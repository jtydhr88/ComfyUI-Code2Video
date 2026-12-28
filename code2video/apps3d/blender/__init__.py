from __future__ import annotations

import json
import os
import queue
import subprocess
import tempfile
import threading
from pathlib import Path

from ...render.blender.find import find_blender
from ...render.tree import Tree
from ..app import App, Made

HERE = Path(__file__).resolve().parent
THREADS = 8
BEGIN, END = "c2v:script begins", "c2v:script ends"


def _own(lines: list[str]) -> list[str]:
    if BEGIN not in lines:
        return []
    own = lines[lines.index(BEGIN) + 1:]
    return own[:own.index(END)] if END in own else own


def _listen(out, got: queue.Queue) -> None:
    for line in out:
        got.put(line.decode("utf-8", "replace").rstrip())


class Blender(App):
    name = "blender"
    language = ("Python, import bpy. The scene is empty at the start and is saved for you at the end. bpy.app.driver_namespace['c2v'] has fps, "
                "frames (the length of the section the part is in, or of the film, from frame 0; None for an asset, a part under assets/ that is in no section, and while the film cannot be drawn) and cache, an empty folder that stays with this run's model, for baked caches and other files")
    makes = (".blend",)

    def __init__(self):
        self._trees: dict[int, Tree] = {}

    def found(self) -> dict | None:
        try:
            at = find_blender()
        except FileNotFoundError:
            return None
        return {"version": ".".join(map(str, at.version)), "run_by": f"the Blender installed at {at.path}"}

    def _process(self, scripts: list[Path], args: dict, cwd: Path, job, *more: str) -> tuple[int, list[str]]:
        lines: list[str] = []
        got: queue.Queue = queue.Queue()
        with tempfile.TemporaryDirectory(prefix="c2v-model-", ignore_cleanup_errors=True) as tmp:
            command = [find_blender().path, "--background", "--factory-startup", *more, "--python-exit-code", "1", "-t", str(THREADS),
                       *(x for s in scripts for x in ("--python", str(s))), "--", json.dumps(args)]
            tree = self._trees[id(job)] = Tree(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, cwd=cwd,
                                               env={**os.environ, "TEMP": tmp, "TMP": tmp, "TMPDIR": tmp})
            reader = threading.Thread(target=_listen, args=(tree.proc.stdout, got), daemon=True)
            reader.start()
            try:
                while reader.is_alive() or not got.empty():
                    job.beat()
                    try:
                        lines.append(got.get(timeout=0.1))
                    except queue.Empty:
                        continue
                    if lines[-1] and BEGIN in lines and lines[-1] not in (BEGIN, END):
                        job.beat(lines[-1][:300])
                return tree.proc.wait(), lines
            finally:
                self.stop(job)
                reader.join(5)
                tree.finish(5)

    def run(self, script: Path, modules: Path, shared: Path, folder: Path, facts: dict, job) -> Made:
        made, failed = (folder / f".{modules.name}-{id(job):x}{ext}" for ext in (".blend", ".json"))
        try:
            code, lines = self._process([HERE / "before.py", script, HERE / "after.py"], {
                "paths": [str(modules), str(shared)], "facts": facts, "made": str(made), "failed": str(failed)}, Path(facts["cache"]), job, "--enable-autoexec")
            log = "\n".join(_own(lines))
            if failed.is_file():
                return Made(log, json.loads(failed.read_text(encoding="utf-8")))
            if code or not made.is_file():
                return Made(log or "\n".join(lines), {"problem": f"Blender ended before the script was finished, exit code {code}: the script "
                                                      "ended it (sys.exit, quit_blender), or it crashed", "at": []})
            return Made(log, None, made)
        except BaseException:
            made.unlink(missing_ok=True)
            raise
        finally:
            failed.unlink(missing_ok=True)

    def stop(self, job) -> None:
        if tree := self._trees.pop(id(job), None):
            tree.kill()


def _told(script: str, args: dict, cwd: Path, job) -> list | dict:
    out = cwd / f".told-{id(job):x}.json"
    try:
        code, lines = Blender()._process([HERE / script], {**args, "out": str(out)}, cwd, job, "--disable-autoexec")
        if code or not out.is_file():
            raise RuntimeError(f"Blender could not read {Path(args['file']).name} back: " + "\n".join(lines[-12:]))
        return json.loads(out.read_text(encoding="utf-8"))
    finally:
        out.unlink(missing_ok=True)


def read(file: Path, job) -> dict:
    return _told("look.py", {"file": str(file)}, file.parent, job)


def publish(file: Path, to: Path, files_before: Path, files: Path, job) -> list[str]:
    return _told("publish.py", {"file": str(file), "to": str(to), "files_before": str(files_before), "files": str(files)}, to.parent, job)

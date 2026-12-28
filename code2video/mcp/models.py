from __future__ import annotations

import hashlib
import json
import re
import shutil
from pathlib import Path
from typing import Iterator

from ..findings import Finding
from . import films, jobs, scope
from .films import Film

SCRIPT = "script.py"
RUNS = "runs.json"
FILES = ".files"
ASSETS = "assets"
UNSAFE = re.compile(r"[^\w .-]")
SRC = re.compile(r"code2video/([\w-]+)/models/([^\"\[\]\\]+)/([\w-]+)\.\w+")


def texts_in(folder: Path) -> dict[str, str]:
    return {p.name: p.read_text(encoding="utf-8") for p in sorted(folder.glob("*.py"))}


def lay(folder: Path, texts: dict[str, str]) -> None:
    for name in texts_in(folder).keys() - texts.keys():
        (folder / name).unlink()
    for name, text in texts.items():
        films._put(folder / name, text)


def _folder(name: str) -> str:
    safe = UNSAFE.sub("-", films.file_name(name, "part"))
    return safe if safe == name else f"{safe[:40].strip(' .-') or 'part'}-{hashlib.sha256(name.encode()).hexdigest()[:8]}"


def folder_of(part: str) -> str:
    return "/".join(map(_folder, part.split("/")))


class Model:
    def __init__(self, film: Film, part: str, name: str):
        if not films.SLUG.fullmatch(name) or films.DEVICE.match(name) or name.lower() == "runs":
            raise ValueError(f"name {name!r}: a model's name is 1-64 letters, digits, - and _, no device name of Windows and not runs")
        self.film, self.part, self.name, self.at = film, part, name, f"{folder_of(part)}/{name}"
        self.folder = film.folder / "models" / self.at
        self.meta: dict = film.read(f"models/{self.at}/{RUNS}") or {}
        if self.meta and self.meta["part"] != part:
            raise ValueError(f"part {part!r} and part {self.meta['part']!r} differ in upper and lower case alone, and a folder on this machine holds one of them")

    @property
    def runs(self) -> list[dict]:
        return self.meta.get("runs") or []

    @property
    def last(self) -> dict | None:
        return self.film.read(f"models/{self.at}/result.json")

    @property
    def made(self) -> Path:
        return films.produced(self.film.name) / folder_of(self.part)

    def files(self, run: int) -> Path:
        return self.made / f"{self.name}{FILES}" / str(run)

    def keep_files(self, run: int | None) -> None:
        kept = self.made / f"{self.name}{FILES}"
        for of_run in kept.glob("*"):
            if of_run.name != str(run) or not any(of_run.iterdir()):
                shutil.rmtree(of_run, ignore_errors=True)
        if kept.is_dir() and not any(kept.iterdir()):
            kept.rmdir()

    def src(self, suffix: str) -> str:
        return f"input:code2video/{self.film.name}/models/{self.at}{suffix}"

    def change(self, **meta) -> None:
        with films._lock:
            self.meta = Model(self.film, self.part, self.name).meta | {"part": self.part} | meta
            self.film.put(f"models/{self.at}/{RUNS}", self.meta)

    def begin(self, texts: dict[str, str], shared: str, **by) -> int:
        with films._lock:
            runs = Model(self.film, self.part, self.name).runs
            n = len(runs) + 1
            for name, text in texts.items():
                films._put(self.folder / "runs" / (f"{n}.py" if name == SCRIPT else f"{n}.{name}"), text)
            self.change(runs=[*runs, {"run": n, "script": films.version(texts), "shared": shared, "state": "running", **by}])
            return n

    def end(self, n: int, **said) -> None:
        with films._lock:
            self.change(runs=[{**r, **said} if r["run"] == n else r for r in Model(self.film, self.part, self.name).runs])

    def of_run(self, n: int) -> dict[str, str]:
        script = self.folder / "runs" / f"{n}.py"
        if not script.is_file():
            raise ValueError(f"back: model {self.name} has no run {n}; it has {len(self.runs)}")
        return {SCRIPT: script.read_text(encoding="utf-8"),
                **{p.name.partition(".")[2]: p.read_text(encoding="utf-8") for p in (self.folder / "runs").glob(f"{n}.*.py")}}

    def job(self) -> jobs.Job | None:
        job = jobs.known(self.film.name, "model", lambda ask: "publish" not in ask and (ask["part"], ask["name"]) == (self.part, self.name))
        return job if job and not job.done.done() else None

    def running(self) -> bool:
        return self.job() is not None

    def _named_in(self, data) -> bool:
        return f"code2video/{self.film.name}/models/{self.at}.".lower() in re.sub(r"\\+", "/", json.dumps(data, ensure_ascii=False)).lower()

    def shown_by(self) -> list[str]:
        return [f"node {k} ({n['class_type']})" + (f" in {scope.called(at)}" if (at := scope.part_of(n)) else "") for k, n in self.film.workflow().items() if self._named_in(n["inputs"])] + [
            f"the delivered {p.name}" for p in sorted(films.deliveries(self.film.name).glob("*.json")) if self._named_in(json.loads(p.read_text(encoding="utf-8")))]

    def remove(self) -> None:
        self.keep_files(None)
        for file in (*self.made.glob(f"{self.name}.*"), *self.folder.glob("runs/*.py"), *self.folder.glob("*.py"), self.folder / "result.json", self.folder / RUNS):
            if file.is_file():
                file.unlink()
        for folder, top in ((self.made, films.produced(self.film.name).parent), (self.folder / "runs", self.film.folder), (self.folder, self.film.folder)):
            while folder != top and folder.is_dir() and not any(folder.iterdir()):
                folder.rmdir()
                folder = folder.parent

    def told(self) -> list[dict]:
        live = self.running()
        return [{**{k: v for k, v in r.items() if k not in ("script", "shared")},
                 "state": "ended with ComfyUI" if r["state"] == "running" and not (live and r is self.runs[-1]) else r["state"]} for r in self.runs]

    def summary(self) -> dict:
        runs = self.told()
        return {"name": self.name, "part": self.part, "runs": len(runs), "state": runs[-1]["state"] if runs else "not run",
                **({"src": last["src"], "src_is_of_run": last["run"]} if (last := self.last) else {}),
                **({"published": self.meta["published"]} if "published" in self.meta else {})}


def of_film(film: Film, part: str = "") -> list[Model]:
    found = [(film.read(p.relative_to(film.folder).as_posix())["part"], p.parent.name) for p in sorted((film.folder / "models").rglob(RUNS))]
    return [Model(film, at, name) for at, name in found if not part or scope.inside(at, part)]


def contracts(film: Film, part: str) -> Iterator[tuple[str, str]]:
    for name in sorted(film.read("papers.json") or {}):
        if name.split("/")[0] != "contract" and not (name.endswith("/contract") and part.startswith(name.removesuffix("contract"))):
            continue
        for folder in (film.folder / "papers").glob(f"*-{hashlib.sha256(name.encode()).hexdigest()[:16]}"):
            with films._lock:
                base, size = map(int, (folder / "versions.txt").read_text(encoding="utf-8").splitlines()[-1].split()[:2])
                text = (folder / f"{base}.md").read_bytes()[:size].decode() if base else ""
            yield name, text


def loose_assets(wf: dict) -> list[Finding]:
    out = []
    for nid, n in wf.items():
        part = folder_of(scope.part_of(n))
        for v in n["inputs"].values():
            m = SRC.search(v.replace("\\", "/")) if isinstance(v, str) else None
            if m and scope.inside(m[2], ASSETS) and not scope.inside(part, m[2]):
                out.append(Finding("error", None, f"node {nid} ({n['class_type']})", f"shows the working file of the asset {m[2]!r}, which changes with every run "
                                   "of its script", "publish it with c2v_model (publish) and name the src of a version"))
    return out

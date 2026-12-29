from __future__ import annotations

import json
import re
import shutil
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlencode

from ..apps3d import results
from ..media import MediaResolver
from ..render.blender import convert
from ..render.reuse import content
from . import films, jobs, server
from .models import ASSETS, FILES, Model

FACTS = ("box", "box_in_the_film", "axes", "triangles", "instances", "objects", "animation", "caches", "notes")
SCAN = 120


def folder(asset: str) -> Path:
    import folder_paths
    return Path(folder_paths.get_input_directory()) / "code2video" / ASSETS / asset


def named(asset: str) -> str:
    if not films.SLUG.fullmatch(asset) or films.DEVICE.match(asset) or asset.lower() == "models":
        raise ValueError(f"publish {asset!r}: an asset's name is 1-64 letters, digits, - and _, no device name of Windows and not models")
    return asset


def versions(asset: str) -> list[int]:
    return sorted(int(m[1]) for p in folder(asset).glob("*.json") if (m := re.fullmatch(re.escape(asset) + r"\.v(\d+)\.json", p.name)))


def _src(asset: str, n: int, suffix: str) -> str:
    return f"input:code2video/{ASSETS}/{asset}/{asset}.v{n}{suffix}"


def _ask(path: str, method: str = "GET", body: dict | None = None) -> tuple[int, dict]:
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(server.address() + path, data, {"Content-Type": "application/json"}, method=method)
    try:
        with urllib.request.urlopen(request, timeout=SCAN) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, {}


def _record(name: str, at: str) -> dict | None:
    found = _ask("/api/assets?" + urlencode({"name_contains": name, "limit": 100}))[1].get("assets") or []
    return next((a for a in found if at in (a.get("loader_path"), a.get("display_name"), a["name"])), None)


def tag(asset: str, n: int, kind: str | None, files: list[Path], facts: dict, job: jobs.Job) -> bool:
    if _ask("/api/assets?limit=1")[0] != 200:
        return False
    end = time.monotonic() + SCAN
    while _ask("/api/assets/seed?wait=true", "POST", {"roots": ["input"]})[0] == 409 and time.monotonic() < end:
        job.beat("waiting for ComfyUI to list its input folder")
        time.sleep(0.5)
    tags = ["code2video", f"asset:{asset}", *([f"kind:{kind}"] if kind else []), f"v:{n}"]
    done = []
    for file in files:
        if record := _record(file.name, f"code2video/{ASSETS}/{asset}/{file.name}"):
            _ask(f"/api/assets/{record['id']}", "PUT", {"user_metadata": {**(record.get("user_metadata") or {}), "code2video": facts}})
            done.append(_ask(f"/api/assets/{record['id']}/tags", "POST", {"tags": tags})[0] == 200)
    return len(done) == len(files) and all(done)


def _answer(asset: str, n: int, facts: dict, **more) -> dict:
    return {"asset": asset, "version": n, "made_from_run": facts["made_from"]["run"], "src": _src(asset, n, facts["format"]), "glb": _src(asset, n, ".glb"), "facts": _src(asset, n, ".json"), **more}


def publish(m: Model, asset: str, job: jobs.Job) -> dict:
    last, at = m.last, folder(asset)
    if not last:
        raise ValueError(f"model {m.name} of part {m.part!r} has no run that ended well: there is nothing to publish")
    made = m.made / f"{m.name}{last['format']}"
    sha, known = content(made), versions(asset)
    if known and (before := json.loads((at / f"{asset}.v{known[-1]}.json").read_text(encoding="utf-8")))["made_from"]["sha256"] == sha:
        return _answer(asset, known[-1], before, already="this model is that version")
    n = (known or [0])[-1] + 1
    stem, run, own_files = f"{asset}.v{n}", next(r for r in m.runs if r["run"] == last["run"]), m.files(last["run"])
    file, files, glb = at / f"{stem}{made.suffix}", at / f"{stem}{FILES}", at / f"{stem}.glb"
    draft = at / f".{stem}{made.suffix}"
    at.mkdir(parents=True, exist_ok=True)
    for left in (file, glb, draft):
        left.unlink(missing_ok=True)
    try:
        shutil.rmtree(files, ignore_errors=True)
        if own_files.is_dir():
            shutil.copytree(own_files, files)
        job.beat(f"writing {stem}")
        outside = results.publish(made, draft, own_files, files, job)
        draft.replace(file)
        media = MediaResolver(allow_files=False)
        shutil.copyfile(convert.converted(file, media.cache / "blend", media)[0], glb)
        facts = {"asset": asset, "version": n, "format": made.suffix, **{k: last[k] for k in FACTS if k in last},
                 "made_from": {"film": m.film.name, "part": m.part, "name": m.name, "run": run["run"], "script": run["script"], "shared": run["shared"],
                               "app": last["app"], "app_version": run["app_version"], "sha256": sha},
                 "published": time.strftime("%Y-%m-%d %H:%M:%S"), **({"reads_outside": outside} if outside else {})}
        films._put(at / f"{stem}.json", json.dumps(facts, ensure_ascii=False, indent=1))
    except BaseException:
        for left in (file, glb, draft):
            left.unlink(missing_ok=True)
        shutil.rmtree(files, ignore_errors=True)
        raise
    m.change(published={**(m.meta.get("published") or {}), asset: n})
    own = m.part.split("/")
    kind = own[1] if own[0] == ASSETS and len(own) > 2 else None
    short = {k: facts[k] for k in ("version", "box_in_the_film", "triangles", "made_from") if k in facts}
    tagged = tag(asset, n, kind, [file, glb, at / f"{stem}.json"], short, job)
    return _answer(asset, n, facts, **({"tagged": True} if tagged else {}), **({"reads_outside": outside} if outside else {}))

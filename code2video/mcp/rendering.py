from __future__ import annotations

import asyncio
import hashlib
import re
import shutil
import tempfile
import time
from dataclasses import replace
from pathlib import Path

from PIL import Image

from ..agent import longform, review, work
from ..agent.api_to_workflow import dumps
from ..agent.client import Comfy, Stopped, part_of
from ..findings import Finding
from ..kinds.core_3d import ENGINES
from ..media import probe_video
from ..nodes.render import ENCODE
from ..preview.fields import path_of
from ..render.backend import PER_SCENE
from ..render.master import MASTERS
from . import canvas, films, handed, in_app, jobs, kept, media, models, scope, server
from .editing import usable
from .films import Film
from .looking import compared, compared_looks, jpeg

NODE = re.compile(r"\bnode (\S+) (?=\(C2V_)")
FIELDS = ("level", "t", "where", "problem", "fix")
SETTINGS = {"quality": ("final", ENCODE), "engine_3d": (PER_SCENE, (PER_SCENE, *ENGINES)), "master": ("none", MASTERS)}


def _on_disk(item: dict) -> Path:
    return server.place().resolver.roots[item["type"]] / item["subfolder"] / item["filename"]


def _long(film: Film, video: Path) -> dict:
    brief = film.brief()
    measures = longform.measure(video) | longform.speech_rate(review.spoken_words(film.read("composition.json"), brief))
    return {"measures": measures, **compared(brief, measures, "the film has no timed narration words")}


def _set_to(wf: dict, name: str) -> list[str]:
    return sorted({n["inputs"].get(name, SETTINGS[name][0]) for n in wf.values() if n["class_type"] == "C2V_RenderComposition"})


def render(film: Film, wf: dict, a: dict, job: jobs.Job) -> dict:
    usable(wf, a.get("section"))
    kind = review.kind_of(film.brief())
    with tempfile.TemporaryDirectory(prefix="c2v-mcp-") as tmp:
        r = work.render(server.sent(wf), server.place(film.name, job), sheet=Path(tmp) / "sheet.jpg", quality=a.get("quality"),
                        section=a.get("section"), still=review.longest_still(kind), engine_3d=a.get("engine_3d"), master=a.get("master"))
        with Image.open(r.sheet) as im:
            picture = jpeg(im)
    films.rendered(film.name, r.item, *(s["item"] for s in r.sections if s["item"]), *r.masters)
    out = {"video": r.item, "seconds": round(r.seconds, 1), **{k: a.get(k) or ", ".join(_set_to(wf, k)) for k in SETTINGS},
           "sections": [{"n": s["n"], "name": s["name"], "rendered": not s["reused"]} for s in r.sections],
           "checks": r.inspected, **({"master_files": [str(_on_disk(x)) for x in r.masters]} if r.masters else {})}
    if a.get("section") is None:
        out |= _long(film, r.video) if kind in longform.HUMAN_LONG else compared_looks(
            film.brief(), (film.of_now("check.json") or {}).get("looked_at"), "",
            "c2v_check measures it and has not looked at this version")
        film.put("render.json", {"version": film.version(wf), **out})
    else:
        out |= compared(film.brief(), None, "only one section was rendered")
    return {**out, "video": server.file_link(r.item), "_images": [picture]}


def _as_rendered(film: Film, wf: dict) -> dict:
    made = film.of_now("render.json") or {}
    used = {name: made[name] for name, (_, options) in SETTINGS.items() if made.get(name) in options}
    return {k: {**n, "inputs": {**n["inputs"], **used}} if n["class_type"] == "C2V_RenderComposition" else n for k, n in wf.items()}


def _editor_file(film: Film, name: str, graph: dict) -> tuple[str, str | None]:
    text = dumps(graph)
    folder = films.user_folder() / "workflows" / "Code2Video"
    wrote = film.meta.get("editor") or {}
    k, kept = 1, None
    while True:
        path = folder / (f"{name}.json" if k == 1 else f"{name} ({k}).json")
        if not path.exists() or hashlib.sha256(path.read_bytes()).hexdigest() in wrote.values():
            break
        kept, k = path.name, k + 1
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode())
    films.remember(film.name, delivered=name, before_values={}, editor={**wrote, path.name: hashlib.sha256(text.encode()).hexdigest()})
    return path.name, kept


def _changed_settings(film: Film, made: dict) -> dict:
    used = {name: made.get(name, default) for name, (default, _) in SETTINGS.items()}
    was = {name: [x for x in _set_to(film.workflow(), name) if x != used[name]] for name in SETTINGS}
    changed = "; ".join(f"{name} {', '.join(values)} -> {used[name]}" for name, values in was.items() if values)
    return {"changed_in_the_workflow": f"{changed} on Render Composition, as rendered: tell the user in their language"} if changed else {}


def _findings(film: Film, ids: dict) -> list[Finding]:
    found = [Finding(**{k: f[k] for k in FIELDS}) for f in (film.of_now("check.json") or {}).get("findings") or []]
    return [replace(f, where=NODE.sub(lambda m: f"node {ids.get(m[1], m[1])} ", f.where)) for f in found]


def _payload(film: Film, wf: dict) -> dict:
    made = film.of_now("render.json")
    numbered, graph, ids = canvas.numbered(film, wf)
    out = work.film_payload(numbered, server.place(film.name), film.name, film.title, poster=film.meta.get("poster"),
                            video=made and made["video"], findings=_findings(film, ids))
    fields = [{**f, "path": path_of(f)} for f in out["fields"]]
    return {**out, "fields": handed.with_more(film, numbered, ids, fields), "graph": graph,
            "output": work.output_node(numbered), "media": media.used(numbered)}


def _changed(film: Film, theirs: dict, where: str = "page") -> str:
    return (f"the user changed film {film.name} on the {where}: {canvas.as_text(theirs)}. It is now at rev {film.rev}: check and render it, "
            "then deliver it")


def _delivered_masters(made: dict, out: Path) -> list[str]:
    done = []
    for file in map(Path, made.get("master_files") or []):
        name = out.stem if len(made["sections"]) == 1 else f"{out.stem} {file.stem}"
        to = out.with_name(name + file.suffix)
        shutil.copytree(file, to) if file.is_dir() else shutil.copyfile(file, to)
        done.append(str(to))
    return done


def _deliver(film: Film, wf: dict, a: dict) -> dict:
    import folder_paths
    name = films.file_name(film.title, film.name)
    made = film.of_now("render.json")
    if made is None:
        raise ValueError(f"film {film.name} has no render of its present version: call c2v_render first, without section")
    item = made["video"]
    video = Path(folder_paths.get_directory_by_type(item["type"])) / item["subfolder"] / item["filename"]
    if not video.is_file():
        raise ValueError(f"the render {item['filename']} is no longer in ComfyUI's output folder: call c2v_render again")
    problems = made["checks"]["problems"]
    if problems and not a.get("accept"):
        raise ValueError("the render's checks found: " + "; ".join(problems) + ". Change the film and render it again; when the "
                         "brief asks for exactly this, call c2v_deliver again with accept = the brief's words that ask for it")
    now, theirs, shown = canvas.show(film, wf, name)
    if now.rev != film.rev:
        raise ValueError(_changed(now, theirs))
    out = work.deliver(video, films.deliveries(film.name) / f"{name}{video.suffix}", workflow=wf, accept=True).video
    if film.script:
        shutil.copyfile(film.script["file"], out.with_suffix(".py"))
    masters = _delivered_masters(made, out)
    graph = shown.graph if shown else canvas.laid_out(film, wf)
    editor, kept = _editor_file(film, name, graph)
    tab = shown.title if shown else canvas.open_tab(graph, editor.removesuffix(".json"))
    where = {"filename": out.name, "subfolder": f"code2video/{film.name}", "type": "output"}
    return {"film": film.name, "rev": film.rev, "delivered": server.file_link(where), "file": str(out), "quality": made["quality"],
            "workflow": f"Code2Video/{editor}", "tell_the_user": f"in the user's language: the video is {out.name} in ComfyUI's output folder, "
            f"code2video/{film.name}; its workflow is " + (f"open on the ComfyUI page in the tab {tab!r} and " if tab else "") +
            f"Code2Video/{editor} in the Workflows list of ComfyUI" + (
                "; a part of it opens with the Enter subgraph button at the bottom of its node (进入子图 on a Chinese page)" if any(map(part_of, wf.values())) else ""),
            "page": f"the film is on the page, in the tab {tab!r}" if tab else
            "no ComfyUI page is open: the user finds the workflow in the Workflows list",
            **({"master_files": masters} if masters else {}),
            **({"kept": f"Code2Video/{kept} was changed in the editor and stays as the user saved it"} if kept else {}),
            **({"accepted": problems} if problems else {}), **({"sound": f"the film's sound: {low}"} if (low := made["checks"].get("sound", {}).get("quiet")) else {}), **_changed_settings(film, made)}


async def deliver(a: dict) -> dict:
    before, place_in_app = films.open_film(a["film"]), server.host()
    was = before.workflow()
    wf = _as_rendered(before, was)
    payload = place_in_app and await asyncio.to_thread(_payload, before, wf)
    film, theirs = await canvas.current(before.name)
    if "changed_on_the_page" in theirs:
        raise ValueError(_changed(film, theirs["changed_on_the_page"]))
    if film.workflow() != was:
        raise ValueError(_changed(film, theirs["changed_on_the_card"], "card"))
    if place_in_app:
        films.remember(film.name, delivered=film.title, before_values={})
        placed = await place_in_app(payload)
        films.remember(film.name, card=kept.on_card(payload))
        return {**placed, "tell_the_user": in_app.delivered(film.title), **theirs}
    return await asyncio.to_thread(_deliver, film, wf, a)


def _written(comfy: Comfy, prompt: str | None) -> dict:
    h = comfy.ended(prompt) if prompt else None
    if not h or (h.get("status") or {}).get("status_str") != "success":
        return {}
    items = [item for out in (h.get("outputs") or {}).values() if (item := work.video_in(out))]
    if not items:
        return {}
    item = items[-1]
    return {"frames": probe_video(_on_disk(item))["frames"], "video": server.file_link(item)}


def _outcome(j: jobs.Job, comfy: Comfy) -> tuple[str, dict]:
    at = {"what": j.kind, "at": j.text, **({"prompt": j.prompt} if j.prompt else {})}
    if j.kind == "render" and (made := _written(comfy, j.prompt)):
        return "finished", {"what": j.kind, **made}
    if not j.done.done():
        return "ending", at
    e = j.done.exception()
    if e is None:
        return "finished", {"what": j.kind}
    return "stopped", at if isinstance(e, Stopped) else {**at, "error": str(e)}


MEANS = {"finished": "complete before the stop reached it: nothing of it was stopped, and a video named here is written",
         "ending": "told to stop, and the step it is in has not ended yet"}


def cancel(a: dict) -> dict:
    film, part = films.open_film(a["film"]), a.get("part")
    comfy, mine, end = server.place(film.name).comfy(), jobs.stop(film.name, part), time.monotonic() + 10
    if part is not None and not mine and not models.of_film(film, part):
        scope.nodes(film.workflow(), part)
    while any(_outcome(j, comfy)[0] == "ending" for j in mine) and time.monotonic() < end:
        time.sleep(0.1)
    ended = [_outcome(j, comfy) for j in mine]
    for prompt in work.cancel(comfy).keys() - {j.prompt for j in mine} if part is None else ():
        comfy.finished(prompt)
        made = _written(comfy, prompt)
        ended.append(("finished", {"what": "render", **made}) if made else ("stopped", {"what": "render", "prompt": prompt}))
    out: dict = {"film": film.name, "stopped": [x for k, x in ended if k == "stopped"]}
    for kind, means in MEANS.items():
        if found := [x for k, x in ended if k == kind]:
            out |= {kind: found, f"{kind}_means": means}
    return out

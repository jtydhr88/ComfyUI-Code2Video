from __future__ import annotations

import asyncio
import json
import threading
import time
from concurrent.futures import Future
from contextlib import nullcontext
from contextvars import copy_context
from dataclasses import dataclass, field
from typing import Any, Callable

from ..agent.client import Stopped
from ..media import reading
from ..render.native import thread as drawing
from ..vendor.agentkit import shared_tools
from . import allowance
from .scope import inside

WAIT = 110


@dataclass
class Job:
    film: str
    kind: str
    version: str
    scope: str | None = None
    asks: list[dict] = field(default_factory=list)
    stop: threading.Event = field(default_factory=threading.Event)
    done: Future = field(default_factory=Future)
    text: str = "starting"
    prompt: str | None = None
    notes: list[str] = field(default_factory=list)
    started: float = field(default_factory=time.monotonic)

    @property
    def spends(self) -> bool:
        return self.scope is not None and any(ask.get("part") is not None for ask in self.asks)

    def say(self, text: str) -> None:
        self.notes.append(text.removeprefix("note: "))

    def beat(self, text: str | None = None, prompt: str | None = None) -> None:
        if self.stop.is_set():
            raise Stopped(f"the {self.kind} of film {self.film} was cancelled")
        self.prompt = prompt or self.prompt
        self.text = text or prompt and _queue_text(prompt) or self.text


_jobs: dict[tuple, Job] = {}
_lock = threading.Lock()


def _queue_text(prompt: str) -> str | None:
    from comfy_execution.progress import NodeState, get_progress_state
    from server import PromptServer
    running, waiting = PromptServer.instance.prompt_queue.get_current_queue_volatile()
    mine = next((x for x in waiting if x[1] == prompt), None)
    if mine:
        return f"waiting in ComfyUI's queue, {len(running) + sum(x[0] < mine[0] for x in waiting)} ahead"
    now = get_progress_state()
    if now.prompt_id != prompt:
        return None
    for nid, s in list(now.nodes.items()):
        if s["state"] == NodeState.Running:
            return f"node {nid}, frame {s['value']:.0f} of {s['max']:.0f}" if s["max"] > 1 else f"node {nid}"
    return None


def _run(job: Job, work: Callable[[Job], Any]) -> None:
    reading.set(job.beat)
    try:
        try:
            job.beat()
            with nullcontext() if job.kind in ("render", "model") else drawing.urgent():
                out = work(job)
        finally:
            if job.spends:
                allowance.charge(job.film, job.scope, time.monotonic() - job.started)
        job.done.set_result(out)
    except BaseException as e:
        job.done.set_exception(e)


def _allowances(film: str) -> dict[str, dict]:
    now, live = time.monotonic(), [j for j in _jobs.values() if j.film == film and j.spends and not j.done.done()]
    out = {}
    for part, x in allowance.of(film).items():
        used = x["used"] + sum(now - j.started for j in live if inside(j.scope, part))
        out[part] = {"seconds": x["seconds"], "used": round(used, 1), "left": round(max(x["seconds"] - used, 0), 1)}
    return out


def allowances(film: str, part: str | None = None) -> dict[str, dict]:
    with _lock:
        return {path: x for path, x in _allowances(film).items() if part is None or inside(part, path)}


def _left(film: str, ask: dict) -> dict:
    own = allowances(film, ask["part"]) if ask.get("part") is not None else {}
    return {"left": min(x["left"] for x in own.values())} if own else {}


def _spent(film: str, part: str) -> None:
    for path, x in _allowances(film).items():
        if inside(part, path) and not x["left"]:
            raise ValueError(f"part {path!r} of film {film} has used up its allowance of {x['seconds']:g} s: hand back what you have now")


def afford(film: str, part: str) -> None:
    with _lock:
        _spent(film, part)


def running(film: str, kind: str, ask: dict) -> bool:
    with _lock:
        return any(j.film == film and j.kind == kind and ask in j.asks and not j.done.done()
                   and not j.stop.is_set() for j in _jobs.values())


def known(film: str, kind: str, asked: Callable[[dict], bool]) -> Job | None:
    with _lock:
        return next((j for j in _jobs.values() if j.film == film and j.kind == kind and not j.stop.is_set() and any(map(asked, j.asks))), None)


def attach(film: str, kind: str, version: str, ask: dict, work: Callable[[Job], Any], scope: str | None = None,
           does: dict | None = None) -> tuple[tuple, Job]:
    key = (film, kind, version, scope, json.dumps(does or ask, sort_keys=True))
    with _lock:
        job = _jobs.get(key)
        if ask.get("part") is not None and (job is None or job.stop.is_set()):
            _spent(film, ask["part"])
        for k, j in list(_jobs.items()):
            if j.film == film and j.kind == kind and j.scope == scope and j.version != version:
                j.stop.set()
                del _jobs[k]
        if job is None or job.stop.is_set():
            job = _jobs[key] = Job(film, kind, version, scope, [ask])
            threading.Thread(target=copy_context().run, args=(_run, job, work), daemon=True, name=f"c2v-{kind}-{film}").start()
        else:
            job.asks.append(ask)
        return key, job


async def settle(film: str, kind: str, version: str, ask: dict, wait: float | None, work: Callable[[Job], Any],
                 scope: str | None = None, does: dict | None = None, again: dict | None = None) -> dict:
    key, job = attach(film, kind, version, ask, work, scope, does)
    end = time.monotonic() + (WAIT if wait is None else wait)
    try:
        while not job.done.done() and time.monotonic() < end:
            shared_tools.report(f"{kind} of {film}: {job.text}")
            await asyncio.sleep(0.1)
    except asyncio.CancelledError:
        job.stop.set()
        raise
    if not job.done.done():
        return {"film": film, "state": "running", "doing": kind, "progress": job.text, **_left(film, ask),
                "next": f"not finished, there is no result yet. Call c2v_{kind} {json.dumps({'film': film, **(again or ask)}, ensure_ascii=False)} "
                        "now: it joins this work and answers when it is done"}
    with _lock:
        if _jobs.get(key) is job:
            del _jobs[key]
    out = job.done.result()
    return {"film": film, "state": "done", **out, **({"notes": job.notes} if job.notes else {}), **_left(film, ask)}


def stop(film: str, part: str | None = None) -> list[Job]:
    with _lock:
        mine = [j for j in _jobs.values() if j.film == film and not j.done.done() and (
            part is None or j.scope is not None and inside(j.scope, part))]
    for j in mine:
        j.stop.set()
    return mine

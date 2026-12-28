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
        job.beat()
        with nullcontext() if job.kind in ("render", "model") else drawing.urgent():
            out = work(job)
        job.done.set_result(out)
    except BaseException as e:
        job.done.set_exception(e)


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
        for k, j in list(_jobs.items()):
            if j.film == film and j.kind == kind and j.scope == scope and j.version != version:
                j.stop.set()
                del _jobs[k]
        job = _jobs.get(key)
        if job is None or job.stop.is_set():
            job = _jobs[key] = Job(film, kind, version, scope)
            threading.Thread(target=copy_context().run, args=(_run, job, work), daemon=True, name=f"c2v-{kind}-{film}").start()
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
        return {"film": film, "state": "running", "doing": kind, "progress": job.text,
                "next": f"not finished, there is no result yet. Call c2v_{kind} {json.dumps({'film': film, **(again or ask)}, ensure_ascii=False)} "
                        "now: it joins this work and answers when it is done"}
    with _lock:
        if _jobs.get(key) is job:
            del _jobs[key]
    out = job.done.result()
    return {"film": film, "state": "done", **out, **({"notes": job.notes} if job.notes else {})}


def stop(film: str, part: str | None = None) -> list[Job]:
    with _lock:
        mine = [j for j in _jobs.values() if j.film == film and not j.done.done() and (
            part is None or j.scope is not None and inside(j.scope, part))]
    for j in mine:
        j.stop.set()
    return mine

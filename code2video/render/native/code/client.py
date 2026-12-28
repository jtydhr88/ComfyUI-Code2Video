from __future__ import annotations

import itertools
import json
import time
from collections import deque
from dataclasses import dataclass, field

from ....media import kept as kept_folder
from ... import reuse
from ...workers import KeptWorker, WorkerError, WorkerTimeout
from ..surfaces import MAX_SIDE
from ..values import pixel_size
from .engine import SECONDS, CodeError, NeedsBrowser
from .store import QUEUED

MEMORY = 2 << 30
KEPT = 300 << 20
GRACE = 1.0
STALLED = 60.0
_ids = itertools.count(1)
HOST = KeptWorker("code2video.render.native.code.worker:Handler", "warm", name="c2v-code", start_timeout=120,
                  exit_timeout=1)


def named(fn, *args):
    try:
        return fn(*args)
    except WorkerError as e:
        raise CodeError(f"the drawing process stopped: {str(e).splitlines()[0]}") from None
    except MemoryError as e:
        raise CodeError(str(e)) from None


def call(op: str, args: dict, timeout: float, frame=None, interrupt=None):
    script, begun, cpu = op in ("open", "run", "draw"), time.monotonic(), HOST.cpu()

    def check():
        if interrupt:
            interrupt()
        if script and min(time.monotonic() - begun, HOST.cpu() - cpu) > timeout:
            raise WorkerTimeout(op)
        if HOST.rss() > MEMORY:
            raise CodeError(f"it used more than {MEMORY >> 30} GB of memory")

    def ask():
        try:
            return HOST.call(op, args, STALLED if script else timeout, frame, check)
        except WorkerTimeout:
            if op != "draw":
                raise CodeError(f"the code ran longer than {SECONDS:g} s for one frame (an endless loop?)") from None
            raise CodeError(f"drawing one frame took longer than {SECONDS:g} s; draw fewer or simpler paths, less text, "
                            "smaller off-screen canvases or milder blurs") from None
    reply, img = named(ask)
    if reply.get("browser"):
        raise NeedsBrowser(reply["browser"])
    if reply.get("failed"):
        raise CodeError(reply["failed"])
    return reply, img


@dataclass
class Run:
    ordered: bool
    draws: bool = False
    group: str = ""
    last: str = ""
    names: dict[str, deque] = field(default_factory=dict)
    past: list = field(default_factory=list)


class CodeLayers:
    def __init__(self, session, store=None):
        self.session, self.id, self.worker, self.loaded = session, next(_ids), None, set()
        self.store, self.first, self.coming, self.reads = store, None, deque(), {}
        self.runs: dict[str, Run] | None = None

    def frame(self, node, st, ctx, size: tuple[int, int]):
        try:
            return self._frame(str(id(node)), node, st, ctx, size)
        except BaseException:
            self.loaded.discard(str(id(node)))
            raise

    def _ask(self, st, ctx, size: tuple[int, int]) -> tuple:
        p = st.params
        return (p["code"], p.get("assets") or [], *size, ctx.fps, ctx.duration, not st.data.get("no_text"),
                max(st.ct, 0.0), st.frame, p.get("params") or {})

    def _next(self, last: str, node, ask: tuple) -> str:
        s = self.session
        if not last:
            media = [reuse.content(s.media_path(r)) for r in (*s.prepared.options.get("fonts", []), *ask[1])]
            last = self.store.key(reuse.digest("code"), s.raster.kind, media, ask[0], node.key)
        return self.store.key(last, ask[2:])

    def _ordered(self, node) -> bool:
        if not self.first:
            return self.first == 0
        up = node.parent
        while up is not None and not up.remapped:
            up = up.parent
        return up is None and node.startF >= self.first + bool(self.session.blur)

    def _asked(self, items):
        from ..compositor import clamp01, ctx_of
        todo = deque(items)
        while todo:
            it = todo.popleft()
            if clamp01(it.st.tr["opacity"] * it.st.mod["opacity"]) <= 0:
                continue
            todo.extend((*it.children, *it.st.data.get("mattes", ())))
            if it.node.kind == "code":
                yield it.node, self._ask(it.st, ctx_of(it, self.session), pixel_size(it.st.params, it.node.scope))

    def plan(self) -> None:
        if self.store is None or self.runs is not None:
            return
        s, runs = self.session, {}
        if '"kind": "code"' in json.dumps(s.composition.get("layers")):
            for n in range(s.frames):
                if s.interrupt:
                    s.interrupt()
                for node, ask in self._asked(s.shown(n)):
                    run = runs.setdefault(str(id(node)), Run(self._ordered(node)))
                    run.last = self._next(run.last, node, ask)
                    run.names.setdefault(self.store.key(ask[2:]), deque()).append(run.last)
        for run in runs.values():
            run.group, run.last = run.last, ""
            self.store.held.add(run.group)
            run.draws = run.ordered and self.store.names(run.group) < {x for names in run.names.values() for x in names}
        self.runs = runs

    def ahead(self, items: list) -> None:
        self.reads.clear()
        self.coming.clear()
        if self.store is None:
            return
        for node, ask in self._asked(items):
            key = str(id(node))
            run = self.runs.get(key)
            if run and not run.draws and key not in self.loaded and (names := run.names.get(self.store.key(ask[2:]))):
                self.coming.append((run.group, names[0], ask[2], ask[3]))
        self._read_on()

    def _read_on(self) -> None:
        while self.coming and len(self.reads) < QUEUED:
            group, name, w, h = self.coming.popleft()
            self.reads[name] = self.store.get(group, name, w, h)

    def _frame(self, key: str, node, st, ctx, size: tuple[int, int]):
        w, h = size
        if max(w, h) > MAX_SIDE:
            raise CodeError(f"the layer is {w} x {h} pixels; the limit is {MAX_SIDE} on a side")
        ask = self._ask(st, ctx, size)
        run = self.runs.get(key) if self.store is not None else None
        if run is None:
            return self._drawn(key, node, ask)
        if run.ordered:
            name = run.last = self._next(run.last, node, ask)
        else:
            names = run.names.get(self.store.key(ask[2:])) or [None]
            name = names.popleft() if len(names) > 1 else names[0]
        kept = None
        if name and not run.draws and key not in self.loaded:
            kept = (self.reads.pop(name, None) or self.store.get(run.group, name, w, h)).result()
            self._read_on()
        if kept is None:
            kept = self._drawn(key, node, ask, run.past)
            if run.ordered:
                self.store.put(run.group, name, *kept)
        run.past.append(ask)
        return kept

    def _drawn(self, key: str, node, ask: tuple, past=()):
        s = self.session
        with HOST.lock:
            named(lambda: HOST.start(raster=s.raster.kind, fonts=str(kept_folder("fonts"))))
            if self.worker is not HOST.worker:
                self.worker, self.loaded = HOST.worker, set()
                HOST.open.add(self)
        at = {"session": self.id, "key": key}
        if key not in self.loaded:
            code, refs, w, h, fps, duration = (past or [ask])[0][:6]
            assets = [(r, str(s.media_path(r))) for r in refs]
            fonts = {r: str(s.media_path(r)) for r in s.prepared.options.get("fonts", [])}
            call("load", {"assets": assets, "fonts": fonts}, 60, interrupt=s.interrupt)
            call("open", {**at, "code": code, "assets": assets, "setup": {
                "width": w, "height": h, "fps": fps, "duration": duration, "locale": "en-US"}},
                SECONDS + GRACE, interrupt=s.interrupt)
            self.loaded.add(key)
            for before in past:
                self._run(at, node, before)
        return self._run(at, node, ask)

    def _run(self, at: dict, node, ask: tuple):
        _, _, w, h, _, _, text, ct, frame, params = ask
        interrupt = self.session.interrupt
        call("run", {**at, "frame": [ct, frame, node.key, w, h, params]}, SECONDS + GRACE, interrupt=interrupt)
        return call("draw", {**at, "w": w, "h": h, "text": text}, SECONDS + GRACE, frame=(h, w), interrupt=interrupt)

    def restart(self) -> None:
        self.loaded.clear()

    def close(self) -> None:
        if self.store is not None:
            self.store.close()
        if self.worker is None:
            return
        with HOST.lock:
            HOST.open.discard(self)
            if self.worker is HOST.worker and self.worker.alive():
                try:
                    call("forget", {"session": self.id}, 10)
                    if not HOST.open and HOST.rss() > HOST.fresh + KEPT:
                        HOST.stop()
                except CodeError:
                    HOST.stop()
        self.worker = None

from __future__ import annotations

import threading
from collections import deque
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
from typing import Any, Callable

_pool: ThreadPoolExecutor | None = None
_lock = threading.Lock()
_urgent: deque = deque()
_wake = threading.Event()
_caller = threading.local()
NAME = "c2v-render"


def on_render_thread() -> bool:
    return threading.current_thread().name.startswith(NAME)


def _executor() -> ThreadPoolExecutor:
    global _pool
    with _lock:
        if _pool is None:
            _pool = ThreadPoolExecutor(1, thread_name_prefix=NAME)
    return _pool


@contextmanager
def urgent():
    outer, _caller.urgent = getattr(_caller, "urgent", False), True
    try:
        yield
    finally:
        _caller.urgent = outer


def in_urgent_job() -> bool:
    return getattr(_caller, "inside", False)


def call(fn: Callable[..., Any], *args, **kw) -> Any:
    if on_render_thread():
        return fn(*args, **kw)
    return submit(fn, *args, urgent=getattr(_caller, "urgent", False), **kw).result()


def _run_one() -> bool:
    with _lock:
        if not _urgent:
            return False
        fut, fn, args, kw = _urgent.popleft()
    if fut.set_running_or_notify_cancel():
        outer, _caller.inside = getattr(_caller, "inside", False), True
        try:
            fut.set_result(fn(*args, **kw))
        except BaseException as e:
            fut.set_exception(e)
        finally:
            _caller.inside = outer
    return True


def _drain() -> None:
    while _run_one():
        pass


def submit(fn: Callable[..., Any], *args, urgent: bool = False, **kw) -> Future:
    if not urgent:
        return _executor().submit(fn, *args, **kw)
    fut: Future = Future()
    with _lock:
        _urgent.append((fut, fn, args, kw))
    _wake.set()
    _executor().submit(_drain)
    return fut


def yield_point() -> None:
    if _urgent and on_render_thread():
        _run_one()


def wait(fut: Future) -> Any:
    if not on_render_thread():
        return fut.result()
    fut.add_done_callback(lambda _: _wake.set())
    while not fut.done():
        _wake.clear()
        if _run_one():
            continue
        if not fut.done():
            _wake.wait()
    return fut.result()

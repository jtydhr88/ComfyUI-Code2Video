import subprocess
import sys
import textwrap
import time
from pathlib import Path

import numpy as np
import psutil
import pytest

from code2video.render import workers
from code2video.render.workers import LIVE, LOGS_KEPT, SHM_KEPT, Worker, WorkerError, WorkerTimeout

H = "tests.native.worker_handlers:"


def gone(pid: int, wait: float = 10) -> bool:
    deadline = time.monotonic() + wait
    while time.monotonic() < deadline:
        try:
            if not psutil.pid_exists(pid) or psutil.Process(pid).status() == psutil.STATUS_ZOMBIE:
                return True
        except psutil.NoSuchProcess:
            return True
        time.sleep(0.1)
    return False


def test_frame_round_trip_1080p():
    with Worker(H + "Fill") as w:
        for n in range(10):
            r, img = w.call("fill", {"rgba": [10, 20, 30, 255], "n": n}, frame=(1080, 1920))
            assert img.shape == (1080, 1920, 4) and img[0, 0, 0] == n and (img[5, 5] == [10, 20, 30, 255]).all()
        assert r["pid"] == w.pid
    assert w not in LIVE.values() and gone(w.pid)


def test_errors_and_prints_stay_in_the_worker():
    with Worker(H + "Fill") as w:
        w.call("print")
        with pytest.raises(WorkerError, match="asked to fail"):
            w.call("fail")
        assert w.call("echo", {"a": 1})[0] == {"echo": {"a": 1}}
        assert "hello from the worker" in w.log_tail()


def test_output_before_the_worker_starts_is_skipped():
    def command():
        *python, code, host, pack = workers.python_command()
        return [*python, "print('Blender 5.3.1 (hash 0123456789ab)', flush=True); " + code, host, pack]
    with Worker(H + "Fill", command=command) as w:
        assert w.call("echo", {"a": 1})[0] == {"echo": {"a": 1}}


def test_failed_allocation_leaves_the_worker_usable():
    with Worker(H + "Fill") as w:
        args = {"rgba": [10, 20, 30, 255], "n": 7}
        w.call("fill", args, frame=(90, 160))
        with pytest.raises(MemoryError, match="no memory for a frame of"):
            w.call("fill", args, frame=(3_240_000, 5_760_000))
        for size in ((90, 160), (180, 320)):
            assert (w.call("fill", args, frame=size)[1][5, 5] == [10, 20, 30, 255]).all()


def test_big_block_is_released_by_trim_and_by_a_small_frame():
    with Worker(H + "Fill") as w:
        args, me, it = {"rgba": [10, 20, 30, 255], "n": 7}, psutil.Process(), psutil.Process(w.pid)
        w.call("fill", args, frame=(90, 160))
        before = me.memory_info().rss, it.memory_info().rss
        for free in (w.trim, lambda: w.call("fill", args, frame=(180, 320))):
            assert (w.call("fill", args, frame=(8000, 8000))[1][-1, -1] == [10, 20, 30, 255]).all()
            assert me.memory_info().rss - before[0] > 3 * SHM_KEPT
            free()
            assert me.memory_info().rss - before[0] < SHM_KEPT and it.memory_info().rss - before[1] < SHM_KEPT
        assert w.call("fill", args, frame=(90, 160))[1][0, 0, 0] == 7


def test_old_logs_are_removed(tmp_path, monkeypatch):
    monkeypatch.setattr(workers, "log_folder", lambda: tmp_path)
    for n in range(LOGS_KEPT + 50):
        (tmp_path / f"c2v-code-1-{n}.log").write_text("x")
    (tmp_path / "notes.log").write_text("mine")
    with Worker(H + "Fill") as w:
        w.call("print")
        assert "hello from the worker" in w.log_tail()
    left = {p.name for p in tmp_path.iterdir()}
    assert len(left) == LOGS_KEPT + 2 and "notes.log" in left and "c2v-code-1-49.log" not in left and "c2v-code-1-50.log" in left


def test_timeout_kills_the_worker():
    w = Worker(H + "Fill", call_timeout=1).start()
    with pytest.raises(WorkerTimeout, match="longer than 1s"):
        w.call("sleep", {"s": 60})
    assert gone(w.pid) and not w.alive()


def test_kept_worker_is_reused_replaced_and_closed_when_idle(monkeypatch):
    k = workers.KeptWorker(H + "Fill", "echo")
    k.start(raster="gpu")
    pid = k.worker.pid
    k.loaded["a"] = {}
    k.start(raster="gpu")
    assert k.worker.pid == pid and k.info == {"echo": {"raster": "gpu"}} and k.loaded
    k.start(raster="cpu")
    assert k.worker.pid != pid and gone(pid) and not k.loaded
    pid = k.worker.pid
    k.worker.kill()
    k.start(raster="cpu")
    assert k.worker.pid != pid and k.call("echo", {"a": 1}, 5)[0] == {"echo": {"a": 1}}
    pid, layer = k.worker.pid, Worker(H + "Fill")
    k.open.add(layer)
    time.sleep(workers.IDLE + 1)
    assert k.worker.alive()
    k.open.discard(layer)
    assert gone(pid)
    with k.lock:
        assert k.worker is None


def test_a_worker_that_was_handed_out_waits_for_its_first_call():
    k, layer = workers.KeptWorker(H + "Fill", "echo"), Worker(H + "Fill")
    k.open.add(layer)
    k.start(raster="gpu")
    pid = k.worker.pid
    time.sleep(workers.IDLE + 0.5)
    with k.lock:
        k.open.discard(layer)
        k.start(raster="gpu")
    time.sleep(workers.IDLE + 0.5)
    assert k.call("echo", {"a": 1}, 5)[0] == {"echo": {"a": 1}} and k.worker.pid == pid
    assert gone(pid)
    with k.lock:
        assert k.worker is None


def test_hang_at_exit_is_reaped():
    w = Worker(H + "HangOnClose", exit_timeout=1).start()
    t0 = time.perf_counter()
    w.close()
    assert time.perf_counter() - t0 < 8
    assert gone(w.pid)


def test_whole_tree_is_killed():
    w = Worker(H + "Spawner").start()
    child = w.call("spawn")[0]["child"]
    assert psutil.pid_exists(child)
    w.close()
    assert gone(w.pid) and gone(child)


def test_workers_die_with_their_parent(tmp_path):
    script = tmp_path / "parent.py"
    script.write_text(textwrap.dedent(f"""
        import sys, time
        sys.path.insert(0, {str(Path(__file__).resolve().parents[2])!r})
        from code2video.render.workers import Worker
        w = Worker("{H}Spawner").start()
        print(w.pid, w.call("spawn")[0]["child"], flush=True)
        time.sleep(600)
    """), encoding="utf-8")
    p = subprocess.Popen([sys.executable, str(script)], stdout=subprocess.PIPE, text=True)
    try:
        worker, child = map(int, p.stdout.readline().split())
        assert psutil.pid_exists(worker) and psutil.pid_exists(child)
        p.kill()
        p.wait(10)
        assert gone(worker, 15) and gone(child, 15)
    finally:
        if p.poll() is None:
            p.kill()


def test_pygfx_worker_renders_and_is_reaped():
    pytest.importorskip("pygfx")
    pytest.importorskip("rendercanvas")
    w = Worker(H + "Pygfx", start_timeout=60, call_timeout=60, exit_timeout=1).start()
    try:
        r, img = w.call("frame", {"angle": 0.5}, frame=(180, 320))
    finally:
        w.close()
    assert gone(w.pid)
    assert img[..., 3].min() == 255 and np.abs(img[90, 160, :3].astype(int) - [255, 136, 0]).max() < 100, r


def test_a_frame_shared_memory_cannot_hold_comes_through_the_pipe(monkeypatch):
    def full(nbytes):
        raise OSError(28, "No space left on device")
    with Worker(H + "Fill") as w:
        args = {"rgba": [10, 20, 30, 255], "n": 7}
        shared = w.call("fill", args, frame=(1080, 1920))[1]
        w._release()
        monkeypatch.setattr(workers, "_reserve", full)
        for size in ((1080, 1920), (2160, 3840), (90, 160)):
            img = w.call("fill", args, frame=size)[1]
            assert img.shape == (*size, 4) and tuple(img[0, 0]) == (7, 0, 0, 255) and (img[5:] == [10, 20, 30, 255]).all()
            assert img.flags.writeable
        assert (w.call("fill", args, frame=(1080, 1920))[1] == shared).all()
        assert w.call("print")[1] is None
        monkeypatch.undo()
        assert (w.call("fill", args, frame=(90, 160))[1][5, 5] == [10, 20, 30, 255]).all()

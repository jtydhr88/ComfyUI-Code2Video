from __future__ import annotations

import atexit
import ctypes
import functools
import json
import re
import threading
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
WASM = HERE.parents[2] / "vendor" / "quickjs" / "quickjs.wasm"
MEMORY = 256 << 20
JS_STACK = 256 << 10
WASM_STACK = 1 << 20
SECONDS = 5.0
TICK = 0.05
SETUP, READY, FRAME, FINISH, NEEDED = range(5)
_LINE = re.compile(r"<layer>:(\d+)")
_BROWSER = re.compile(r"@browser (.*)")


class CodeError(ValueError):
    pass


class NeedsBrowser(CodeError):
    def __init__(self, what: str):
        super().__init__(f"{what} exists only in a browser")
        self.what = what


class Worked:
    def __init__(self):
        self.wall, self.cpu = time.perf_counter(), time.process_time()

    def __call__(self) -> float:
        return min(time.perf_counter() - self.wall, time.process_time() - self.cpu)


@functools.cache
def _module():
    import wasmtime
    c = wasmtime.Config()
    c.epoch_interruption = True
    c.max_wasm_stack = WASM_STACK
    try:
        c.cache = True
    except wasmtime.WasmtimeError:
        pass
    engine = wasmtime.Engine(c)
    module = wasmtime.Module.from_file(engine, str(WASM))
    stop = threading.Event()

    def tick():
        due, worked = 0.0, Worked()
        while not stop.wait(TICK):
            due, worked = due + worked(), Worked()
            while due >= TICK:
                engine.increment_epoch()
                due -= TICK

    ticker = threading.Thread(target=tick, name="c2v-code-clock", daemon=True)
    ticker.start()

    @atexit.register
    def close():
        stop.set()
        ticker.join()
        module.close()
        engine.close()
    return engine, module


@functools.cache
def _shim() -> str:
    shim, compat, names = ((HERE / f).read_text("utf-8").strip() for f in ("shim.js", "compat.js", "browser.json"))
    return f"(out, host, gc) => ({shim})(out, host, gc, ({compat}), {names})"


def _explain(text: str) -> CodeError:
    head = text.split("\n", 1)[0].strip()
    m = _LINE.search(text)
    line = f" (line {m.group(1)})" if m else ""
    b = _BROWSER.search(head)
    return NeedsBrowser(b.group(1) + line) if b else CodeError(head + line)


class Sandbox:
    def __init__(self, measure, seconds: float = SECONDS):
        import wasmtime
        engine, module = _module()
        self.seconds = seconds
        self.store = wasmtime.Store(engine)
        self.store.set_limits(memory_size=MEMORY + (32 << 20), instances=1, memories=1, tables=1)
        link = wasmtime.Linker(engine)
        for i in module.imports:
            link.define_func(i.module, i.name, i.type, self._measure(measure) if i.module == "c2v" else self._wasi(i.name))
        self.arm()
        ex = link.instantiate(self.store, module).exports(self.store)
        self.x = {e.name: ex[e.name] for e in module.exports}
        self.mem = self.x["memory"]
        self._run("_initialize")
        self._text(_shim(), lambda p, n: self._run("start", MEMORY, JS_STACK, p, n))

    def _wasi(self, name: str):
        def clock(clock_id, precision, out):
            self.mem.write(self.store, bytes(8), out)
            return 0
        return clock if name == "clock_time_get" else lambda *a: 8

    def _measure(self, measure):
        def f(font, font_len, text, text_len, out):
            m, s = self.mem, self.store
            r = measure(bytes(m.read(s, font, font + font_len)).decode("utf-8", "replace"),
                        bytes(m.read(s, text, text + text_len)).decode("utf-8", "replace"))
            m.write(s, np.array(r, "<f8").tobytes(), out)
        return f

    def arm(self) -> None:
        self.store.set_epoch_deadline(int(self.seconds / TICK) + 1)

    def _run(self, name: str, *args):
        import wasmtime
        try:
            rc = self.x[name](self.store, *args)
        except wasmtime.Trap as e:
            code = e.trap_code
            if code == wasmtime.TrapCode.INTERRUPT:
                raise CodeError(f"the code ran longer than {self.seconds:g} s for one frame (an endless loop?)") from None
            if code == wasmtime.TrapCode.STACK_OVERFLOW:
                raise CodeError("the code nests too deeply (stack overflow)") from None
            raise CodeError(f"the script engine stopped ({code})") from None
        if name in ("start", "eval", "call") and rc:
            p = self.x["error"](self.store)
            b = bytes(self.mem.read(self.store, p, p + 2048)).split(b"\0")[0]
            error = _explain(b.decode("utf-8", "replace") or "out of memory")
            if name != "start" and args[0] != NEEDED and not isinstance(error, NeedsBrowser):
                self.call(NEEDED)
            raise error
        return rc

    def _text(self, s: str, fn) -> None:
        b = s.encode("utf-8", "replace")
        p = self._run("alloc", len(b) + 1)
        if not p:
            raise CodeError("out of memory")
        self.mem.write(self.store, b + b"\0", p)
        fn(p, len(b))
        self._run("release", p)

    def eval(self, code: str, compile_only: bool = False) -> None:
        self._text(code, lambda p, n: self._run("eval", p, n, int(compile_only)))

    def call(self, i: int, arg=None) -> None:
        self._text(json.dumps(arg), lambda p, n: self._run("call", i, p, n))

    def _slot(self, i: int, dtype: str) -> np.ndarray:
        p, n = self.x["out_ptr"](self.store, i) & 0xffffffff, self.x["out_len"](self.store, i) & 0xffffffff
        if p + n > self.mem.data_len(self.store):
            raise CodeError("the script engine returned a bad result")
        base = ctypes.addressof(self.mem.data_ptr(self.store).contents)
        return np.frombuffer(ctypes.string_at(base + p, n), dtype)

    def output(self):
        self.call(FINISH)
        table = json.loads(self._slot(1, "u1").tobytes().decode("utf-8", "replace"))
        return self._slot(0, "<f4"), self._slot(2, "u1"), self._slot(3, "<f4"), *table

    def close(self) -> None:
        self.store.close()


def compile_error(code: str) -> str | None:
    box = Sandbox(lambda font, text: [0.0] * 9)
    try:
        box.eval(code, compile_only=True)
    except CodeError as e:
        return str(e)
    finally:
        box.close()
    return None

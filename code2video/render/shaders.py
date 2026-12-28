from __future__ import annotations

import base64
import hashlib
import re
import threading
import time
from collections import Counter, OrderedDict
from typing import Iterator

from ..media import reading
from ..schema.timing import spans
from .workers import KeptWorker, WorkerError, WorkerTimeout

SECONDS = 60.0
KEPT = 64
HOST = KeptWorker("code2video.render.native.gl.compiler:Compiler", "warm", name="c2v-shader", start_timeout=60, exit_timeout=1)
_lock = threading.Lock()
_made: OrderedDict[str, dict] = OrderedDict()
_slow: dict[str, float] = {}
_COMMENTS = re.compile(r"/\*.*?\*/|//[^\n]*", re.S)
_FUNCTION = re.compile(r"\b\w+\s+(?!if\b)(\w+)\s*\([^;{}()]*\)\s*\{")


def _bodies(src: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for m in _FUNCTION.finditer(src):
        depth, k = 1, m.end()
        while depth and k < len(src):
            depth += {"{": 1, "}": -1}.get(src[k], 0)
            k += 1
        out[m[1]] = out.get(m[1], "") + src[m.end():k]
    return out


def copies(src: str) -> Counter:
    bodies = _bodies(_COMMENTS.sub(" ", src))
    calls = {f: Counter(n for n in re.findall(r"\b(\w+)\s*\(", body) if n in bodies and n != f) for f, body in bodies.items()}
    known: dict[str, Counter] = {}

    def inside(f: str) -> Counter:
        if f not in known:
            known[f] = Counter()
            total = Counter()
            for g, n in calls[f].items():
                total[g] += n
                for h, k in inside(g).items():
                    total[h] += n * k
            known[f] = total
        return known[f]
    top = next((f for f in ("main", "mainImage", "effect") if f in bodies), None)
    return inside(top) if top else Counter()


def costly(src: str) -> str:
    most = [f"{n} of {f}" for f, n in copies(src).most_common(3) if n > 1]
    loops = [m[1] for m in re.finditer(r"\bfor\s*\([^;]*;[^;<]*<=?\s*(\d+)\s*;", _COMMENTS.sub(" ", src))]
    said = []
    if most:
        said.append("with every call written out, as the driver does, it holds " + ", ".join(most))
    if loops:
        said.append(f"its longest loops go {', '.join(sorted(set(loops), key=int, reverse=True)[:4])} steps")
    told = "; ".join(said)
    return f". {told[:1].upper()}{told[1:]}. Fewer calls of functions that call others, and shorter loops round them, compile faster" if said else ""


def too_slow(label: str, src: str, seconds: float) -> str:
    return f"{label}: the graphics driver had not compiled its GLSL after {seconds:g} s, and it was stopped{costly(src)}"


def own(comp: dict) -> Iterator[tuple[str, str, dict | None]]:
    for s in spans(comp, on_screen=False, mattes=True):
        p = s.layer.get("params") or {}
        if s.layer.get("kind") == "shader" and isinstance(src := p.get("code"), str) and src.strip():
            yield f"layers[{s.path}] shader", src, None
        for e in s.layer.get("chain") or []:
            q = e.get("params") or {}
            if e.get("kind") == "effect" and q.get("name") == "custom" and isinstance((q.get("shader") or {}).get("glsl"), str):
                yield f"layers[{s.path}] custom effect", q["shader"]["glsl"], q


def costs(comp: dict) -> str:
    return "".join(f". {label}{said}" for label, src, _ in own(comp) if (said := costly(src)))


def asked(text: str) -> None:
    reading.get()(text)
    try:
        from comfy_execution.utils import get_executing_context
    except ImportError:
        return
    if get_executing_context() is not None:
        from comfy.model_management import throw_exception_if_processing_interrupted
        throw_exception_if_processing_interrupted()


def compiled(label: str, src: str, vert: str, frag: str) -> dict:
    key, came = hashlib.sha256(f"{vert}\0{frag}".encode()).hexdigest(), time.monotonic()
    text = f"compiling the GLSL of {label}"
    while not _lock.acquire(timeout=0.1):
        asked(text)
    try:
        if key in _made:
            _made.move_to_end(key)
            return _made[key]
        if _slow.get(key, 0) > came:
            raise ValueError(too_slow(label, src, SECONDS))
        HOST.start()
        begun, cpu = time.monotonic(), HOST.cpu()

        def check() -> None:
            spent = time.monotonic() - begun
            asked(f"{text}, {spent:.0f} s" if spent > 1 else text)
            if min(spent, HOST.cpu() - cpu) > SECONDS:
                raise WorkerTimeout("compile")
        try:
            made = HOST.call("compile", {"vert": vert, "frag": frag}, 3 * SECONDS, check=check)[0]
        except WorkerTimeout:
            _slow[key] = time.monotonic()
            raise ValueError(too_slow(label, src, SECONDS)) from None
        except WorkerError as e:
            raise ValueError(f"{label}: the process that compiles GLSL stopped: {str(e).splitlines()[0]}") from None
        if made.get("binary"):
            made["binary"] = base64.b64decode(made["binary"])
        _made[key] = made
        while len(_made) > KEPT:
            _made.popitem(last=False)
        return made
    finally:
        _lock.release()


def ready(prep) -> None:
    from .native import missing
    if missing():
        return
    for made in prep.drawn.values():
        ready(made.prep)
    from .native.gl import fx
    from .native.gl.context import VERT as QUAD
    from .native.kinds.effects import custom_def
    from .native.kinds.shader import VERT, wrap
    for label, src, effect in own(prep.composition):
        if effect is None:
            compiled(label, src, VERT, wrap(src)[0])
            continue
        params = custom_def(effect)["params"]
        for original, glsl in fx.split_passes(src):
            compiled(label, src, QUAD, fx.effect_fragment(params, glsl, original))

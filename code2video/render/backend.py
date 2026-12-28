from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

BACKENDS = ("auto", "chrome", "native")
PER_SCENE = "per_scene"


def drawn_with(v: Any, engine: str) -> Any:
    if engine == PER_SCENE or not isinstance(v, (dict, list)):
        return v
    if isinstance(v, list):
        return [drawn_with(x, engine) for x in v]
    out = {k: drawn_with(x, engine) for k, x in v.items()}
    return {**out, "params": {**out["params"], "engine": engine}} if out.get("kind") == "scene3d" else out


def resolve(backend: str | None) -> tuple[str, bool]:
    b = (backend or "auto").strip().lower()
    if b not in BACKENDS:
        raise ValueError(f"backend must be one of {BACKENDS}, got {backend!r}")
    return (b, True) if b != "auto" else ("native", False)


def chrome_available() -> bool:
    from .chrome import find_chrome
    try:
        find_chrome()
        return True
    except FileNotFoundError:
        return False


def blender_available() -> bool:
    from .blender.find import find_blender
    try:
        find_blender()
        return True
    except FileNotFoundError:
        return False


def fall_back(backend: str | None, error, warnings: list[str]) -> None:
    if resolve(backend)[1]:
        raise error
    if not chrome_available():
        error.args = (without_chrome(str(error)),)
        raise error
    warnings.append("native backend: " + "; ".join(f"{i['label']}: {i['what']}" for i in error.items) +
                    "; rendered with Chrome")


def without_chrome(text: str) -> str:
    from .native.check import IN_CHROME
    return text.replace(IN_CHROME, "Chrome, which draws them, is not installed: install it, or remove these layers.")


def choose(backend: str | None, composition: dict, warnings: list[str] | None = None,
           media: Callable[[str], Path | None] | None = None) -> str:
    b, explicit = resolve(backend)
    if b == "chrome":
        return b
    from .native import install_help, missing
    from .native.check import message, uncovered
    gone = missing()
    if gone:
        why = install_help(gone)
        if explicit:
            raise RuntimeError(why)
        if not chrome_available():
            raise RuntimeError(f"{why}, and Chrome is not installed: nothing can draw this composition")
        if warnings is not None:
            warnings.append(f"{why}; rendered with Chrome")
        return "chrome"
    items = uncovered(composition, media)
    if items:
        if explicit:
            from .native.errors import NotCovered
            raise NotCovered(message(items), items)
        if not chrome_available():
            from .native.errors import NotCovered
            raise NotCovered(without_chrome(message(items)), items)
        if warnings is not None:
            warnings.append("native backend: " + "; ".join(f"{i['label']}: {i['what']}" for i in items[:5]) +
                            "; rendered with Chrome")
        return "chrome"
    return "native"

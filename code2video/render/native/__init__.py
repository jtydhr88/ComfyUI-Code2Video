from __future__ import annotations

import sys

from .errors import NotCovered

__all__ = ["NativeSession", "NotCovered", "available", "install_help", "missing"]

REQUIRED = ("skia", "uharfbuzz", "regex", "fontTools")


def missing() -> list[str]:
    import importlib
    pip = {"skia": "skia-python", "uharfbuzz": "uharfbuzz", "regex": "regex", "fontTools": "fonttools"}
    out = []
    for m in REQUIRED:
        try:
            importlib.import_module(m)
        except ModuleNotFoundError:
            out.append(pip[m])
        except ImportError as e:
            out.append(f"{pip[m]} (it is installed but does not load: {e})")
    return out


def install_help(gone: list[str]) -> str:
    if sys.version_info < (3, 11):
        return "the native backend needs Python 3.11 or newer"
    how = "install the system libraries it needs; on Debian and Ubuntu: apt install libgl1 libegl1 libexpat1" \
        if all(".so" in g for g in gone) else "install the pack's packages again: pip install -r requirements.txt"
    return f"the native backend needs {', '.join(gone)} ({how})"


def available() -> bool:
    return not missing()


def __getattr__(name):
    if name == "NativeSession":
        from .session import NativeSession
        return NativeSession
    raise AttributeError(name)

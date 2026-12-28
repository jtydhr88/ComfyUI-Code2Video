from __future__ import annotations

import importlib
import pkgutil


def all_nodes() -> list:
    out = []
    for m in sorted(pkgutil.iter_modules(__path__), key=lambda m: m.name):
        mod = importlib.import_module(f"{__name__}.{m.name}")
        out.extend(getattr(mod, "NODES", []))
    return out

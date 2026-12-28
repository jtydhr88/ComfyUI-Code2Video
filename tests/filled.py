from __future__ import annotations

from code2video.schema.values import resolve_composition


def filled(comp: dict) -> dict:
    out, missing = resolve_composition(comp)
    assert not missing
    return {k: v for k, v in out.items() if k != "params"}

from __future__ import annotations

import re
from functools import lru_cache
from typing import Callable

from ..agent.client import part_of
from ..agent.seen import FULL, PIECE
from . import scope

NODE = re.compile(r"^node (\S+) \(")
MEANS = {"empty": "share of the picture with no object in it: the surroundings or the background show",
         "covers": "share of the picture where the part is what is seen",
         "pieces": f"how many of its pieces show with {PIECE} pixels or more, counted for a picture of 3840 x 2160; smallest_piece_px is the same share "
                   f"of this picture ({PIECE} / {FULL}). A connected piece of a mesh is one, and each instance has its own",
         "moving": "share of the picture covered by what in the part moves, turns, changes shape or plays a video between the frame before and the next",
         "part": "an object is in the part of the node that brought it into the scene: all that a model file holds is in the part of its 3D Model node. "
                 "\"\" is the outer canvas",
         "picture": "the 3D Scene layer alone, without the layers and effects over it"}


def owners(wf: dict, node_at: Callable[[str], str | None], layer: str) -> Callable[[str], str]:
    @lru_cache(maxsize=None)
    def owner(path: str) -> str:
        made = NODE.match(node_at(f"layers[{layer}].params.{path}") or "")
        at = made and made[1]
        while at in wf and isinstance(link := wf[at]["inputs"].get("target"), list):
            at = link[0]
        return part_of(wf[at]) if at in wf else ""
    return owner


def by_part(r: dict, owner: Callable[[str], str]) -> dict:
    rows: dict[str, list[int]] = {}
    for x in r["objects"]:
        row = rows.setdefault(owner(x["object"]), [0, 0, 0])
        for i, v in enumerate((x["px"], x["pieces"], x["moving_px"])):
            row[i] += v
    whole = r["size"][0] * r["size"][1]
    return {"engine": r["engine"], "smallest_piece_px": r["smallest_piece_px"], "empty": round(r["empty_px"] / whole, 5), "by_part": [
        {"part": part, "covers": round(px / whole, 5), "pieces": n, "moving": round(moves / whole, 5)} for part, (px, n, moves) in sorted(rows.items())]}


def of_part(facts: list[dict], part: str) -> list[dict]:
    out = []
    for f in facts:
        r = f["result"]
        mine = [x for x in r["by_part"] if scope.inside(x["part"], part)]
        if mine:
            total = {k: round(sum(x[k] for x in mine), 5) for k in ("covers", "pieces", "moving")}
            out.append({**f, "result": {"engine": r["engine"], "smallest_piece_px": r["smallest_piece_px"], "part": part, **total}})
    if facts and not out:
        have = sorted({x["part"] for f in facts for x in f["result"]["by_part"]})
        raise ValueError(f"{scope.called(part)} has no object in the 3D scenes looked at; those have objects of {', '.join(map(scope.called, have)) or 'no part'}")
    return out

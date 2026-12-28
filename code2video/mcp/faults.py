from __future__ import annotations

import re

from ..agent.client import _links
from ..findings import Finding
from ..preview.describe import describe_checked, outputs
from ..preview.engine import PreviewError
from ..preview.evaluate import NotRun
from ..preview.prompt import DescribeError
from .films import packed

NAMED = re.compile(r"node (\S+) \(")


def of_node(e: DescribeError) -> Finding:
    nid = e.extra.get("node")
    return Finding("error", None, f"node {nid} ({e.extra['class_type']})" if nid else "film",
                   str(e).split(" failed: ", 1)[-1].removeprefix("ValueError: ") if nid else str(e), "")


def without(prompt: dict, gone: str, touched: set[str]) -> dict:
    out, todo = dict(prompt), [gone]
    while todo:
        nid = todo.pop()
        out.pop(nid, None)
        for k, n in list(out.items()):
            cut = {name for name, v in _links(n) if v[0] == nid}
            if any("." not in name for name in cut):
                todo.append(k)
            elif cut:
                touched.add(k)
                out[k] = {**n, "inputs": {name: v for name, v in n["inputs"].items() if name not in cut}}
    return out


def _reached(prompt: dict, root: str) -> dict:
    out, todo = {}, [root]
    while todo:
        k = todo.pop()
        if k in prompt and k not in out:
            out[k] = prompt[k]
            todo += [v[0] for _, v in _links(prompt[k])]
    return out


def _ends(prompt: dict) -> list[str]:
    used = {v[0] for n in prompt.values() for _, v in _links(n)}
    return [k for k in prompt if k not in used]


def rest(prompt: dict, root: str, gone: set[str]) -> list[Finding]:
    found: list[Finding] = []
    touched: set[str] = set()
    sub, todo = _reached(prompt, root), [*gone, *(k for n in prompt.values() for _, (k, _) in _links(n) if k not in prompt)]
    while True:
        while todo:
            sub = packed(without(sub, todo.pop(), touched))
        for end in _ends(sub):
            try:
                if end != root:
                    outputs(sub, [[end, 0]])
                    continue
                checks = describe_checked(sub, root, placeholders=False, thumbnail=False)["checks"]
            except NotRun:
                continue
            except (DescribeError, PreviewError) as e:
                nid = e.extra.get("node")
                if nid is None:
                    continue
                if nid not in touched:
                    found.append(of_node(e))
                todo = [nid]
                break
            found += [Finding(**{**f, "where": f["where"].partition(",")[0]}) for f in checks if f["level"] == "error" and (m := NAMED.match(f["where"])) and m[1] not in touched]
        if not todo:
            return found

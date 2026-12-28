from __future__ import annotations

import hashlib
import json
import os
import re
from functools import lru_cache
from pathlib import Path

from ..media import MediaError, MediaResolver
from ..render.blender.convert import files_of
from ..render.reuse import content

REF_RE = re.compile(r"^(?:(?:input|output|temp|sha256|file):.+|.+ \[(?:input|output|temp)\]$)")
PACK = Path(__file__).resolve().parents[2]


@lru_cache(maxsize=1)
def renderer_stamp() -> str:
    h = hashlib.sha256()
    roots = [PACK / "code2video" / "render", PACK / "code2video" / "schema", PACK / "code2video" / "kinds"]
    files = sorted(p for r in roots for p in r.rglob("*.py"))
    files += sorted((PACK / "web" / "runtime").glob("*.json"))
    for p in files:
        st = p.stat()
        h.update(f"{p.relative_to(PACK).as_posix()}:{st.st_size}:{st.st_mtime_ns}\n".encode())
    return h.hexdigest()[:12]


def media_refs(obj) -> set[str]:
    out: set[str] = set()

    def walk(v):
        if isinstance(v, dict):
            for x in v.values():
                walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)
        elif isinstance(v, str) and len(v) < 4096 and REF_RE.match(v):
            out.add(v)
    walk(obj)
    return out


def fingerprints(obj, resolver: MediaResolver) -> list:
    out = []
    for ref in sorted(media_refs(obj)):
        try:
            p = resolver.resolve(ref)
            st = os.stat(p)
            out.append([ref, st.st_size, st.st_mtime_ns, *map(content, files_of(p, resolver.cache / "blend"))])
        except (MediaError, OSError):
            out.append([ref, None, None])
    return out


def canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()


def comp_id(comp: dict, values: dict | None, resolver: MediaResolver) -> str:
    h = hashlib.sha256(canonical([comp, values or {}, fingerprints(comp, resolver), renderer_stamp()]))
    return h.hexdigest()[:24]

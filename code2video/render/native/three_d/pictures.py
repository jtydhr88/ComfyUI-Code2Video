from __future__ import annotations

import hashlib
from io import BytesIO
from pathlib import Path
from weakref import WeakValueDictionary

from ..raycast import gltf_read as R
from . import radiance
from .studio import STUDIO

MAPS = ("texture", "roughness_map", "metalness_map", "normal_map", "matcap")
NAMED = 8
HELD: WeakValueDictionary = WeakValueDictionary()


def shared(key, make):
    held = HELD.get(key)
    if held is None:
        held = HELD[key] = make()
    return held


def digest(raw) -> bytes:
    return hashlib.sha1(raw).digest()


def _size(raw) -> tuple[int, int]:
    from PIL import Image
    if m := bytes(raw[:2]) == b"#?" and radiance.SIZE.search(raw):
        return int(m[2]), int(m[1])
    with Image.open(BytesIO(raw)) as im:
        return im.size


def _model(path: Path):
    doc, chunk = R.parse_container(path.read_bytes())
    buffers = R.load_buffers(doc, chunk, str(path.parent))
    for i, img in enumerate(doc.get("images") or []):
        raw = R._view_data(doc, buffers, img["bufferView"]) if "bufferView" in img else R._resolve_uri(img["uri"], str(path.parent))
        yield f"{path.name} image {i}" + (f" {img['name']!r}" if img.get("name") else ""), raw


def sizes(desc: dict) -> list[tuple[str, int, int]]:
    out, seen = [], set()
    for o in desc["objects"]:
        files = [(Path(o[k]).name, Path(o[k]).read_bytes()) for k in MAPS if o.get(k) and o[k] != STUDIO]
        files += [(Path(f).name, Path(f).read_bytes()) for f in o.get("env_maps", ()) if f != STUDIO]
        if Path(o.get("path") or "").suffix.lower() in (".glb", ".gltf"):
            files += _model(Path(o["path"]))
        for name, raw in files:
            key = digest(raw)
            if key not in seen:
                seen.add(key)
                out.append((name, *_size(raw)))
    return sorted(out, key=lambda x: -x[1] * x[2])


def told(desc: dict) -> str:
    rows = sizes(desc)
    if not rows:
        return ""
    mb = lambda some: sum(w * h * 16 / 3 for _, w, h in some) / (1 << 20)  # noqa: E731
    text = ", ".join(f"{n} {w} x {h} ({mb([(n, w, h)]):.0f} MB)" for n, w, h in rows[:NAMED])
    rest = f" and {len(rows) - NAMED} more ({mb(rows[NAMED:]):.0f} MB)" if len(rows) > NAMED else ""
    return f"\nThe scene's textures take up to {mb(rows):.0f} MB of memory: {text}{rest}. Halving a texture's width and height takes a quarter of its memory."

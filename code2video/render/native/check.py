from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Callable

from ...media import plain_ref
from .lottie_doc import IGNORED, UNSUPPORTED, read

RUNTIME = Path(__file__).resolve().parents[3] / "web" / "runtime"
_COMMENTS = re.compile(r"/\*.*?\*/|(?<!:)//[^\n]*", re.S)
_BROWSER_CODE = {
    "three.js": re.compile(r"\bTHREE\b"),
    "a WebGL canvas": re.compile(r"getContext\(\s*['\"`](?!2d)"),
    "a module script": re.compile(r"^\s*(?:import\s|export\s)", re.M),
    "reading pixels back": re.compile(r"\b(?:get|put|create)ImageData\b"),
    "hit tests": re.compile(r"\bisPointIn(?:Path|Stroke)\b"),
    "timers": re.compile(r"\b(?:setTimeout|setInterval|requestAnimationFrame)\s*\("),
    "browser objects": re.compile(r"\b(?:fetch|XMLHttpRequest|Worker|FontFace)\s*\(|\bdocument\.(?:body|head)\b|"
                                  r"createElement\(\s*['\"`](?!canvas|img)|\bdata:image/"),
}
_PICTURES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}
_BIDI_CONTROLS = re.compile("[\u202a-\u202e\u2066-\u2069]")


@lru_cache(maxsize=1)
def _effects() -> dict:
    return json.loads((RUNTIME / "effects.json").read_text("utf-8"))["effects"]


def _objects3d(objs, path="objects"):
    for i, o in enumerate(objs if isinstance(objs, list) else []):
        if isinstance(o, dict):
            here = f"{path}[{i}]"
            yield o, here
            p = o.get("params") or {}
            kids = "objects" if o.get("kind") == "group" else "template"
            yield from _objects3d(p.get(kids), f"{here}.params.{kids}")


def _label(layer: dict, path: str) -> str:
    name = layer.get("name") or layer.get("id")
    return f"layers[{path}] ({layer.get('kind')}" + (f" {name!r}" if name else "") + ")"


def _gradients(v, out: set) -> None:
    if isinstance(v, dict):
        if isinstance(v.get("stops"), list) and isinstance(v.get("type"), str):
            out.add(v["type"])
        for k, x in v.items():
            if k != "composition":
                _gradients(x, out)
    elif isinstance(v, list):
        for x in v:
            _gradients(x, out)


def media_of(prep) -> Callable[[str], Path | None]:
    urls = prep.options.get("media") or {}
    return lambda ref: prep.files.get(urls.get(ref, "").lstrip("/"))


def _lottie(lyr: dict, media) -> list[tuple[str, str]]:
    src = (lyr.get("params") or {}).get("src")
    if media is None or not isinstance(src, str):
        return []
    path = media(src)
    feats = read(path)[1] if path else ()
    return [(f"Lottie {UNSUPPORTED[f]} in {src}", "the native backend does not draw this Lottie feature")
            for f in sorted(feats) if f in UNSUPPORTED]


def _code(lyr: dict) -> list[tuple[str, str]]:
    p = lyr.get("params") or {}
    src = p.get("code")
    if not isinstance(src, str):
        return []
    if src.lstrip().startswith("<"):
        what = ["an HTML document"]
    else:
        bare = _COMMENTS.sub("", src)
        what = [name for name, pattern in _BROWSER_CODE.items() if pattern.search(bare)]
    if p.get("three") and "three.js" not in what:
        what.insert(0, "three.js")
    what += [f"the asset {v}" for k, v in p.items() if k.startswith("asset") and isinstance(v, str) and
             Path(plain_ref(v)).suffix.lower() not in _PICTURES]
    return [(f"code that uses {', '.join(what)}", "the native backend runs JavaScript that draws on a 2D canvas, with "
             "pictures as assets")] if what else []


def lottie_notes(comp: dict, media: Callable[[str], Path | None]) -> list[str]:
    out: list[str] = []

    def walk(o):
        if isinstance(o, dict):
            if o.get("kind") == "lottie" and isinstance((o.get("params") or {}).get("src"), str):
                src = o["params"]["src"]
                path = media(src)
                feats = read(path)[1] if path else ()
                out.extend(f"Lottie {src}: {IGNORED[f]}" for f in sorted(feats) if f in IGNORED)
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(comp.get("layers"))
    return out


def uncovered(comp: dict, media: Callable[[str], Path | None] | None = None) -> list[dict]:
    out: list[dict] = []

    def add(layer, path, what, reason):
        out.append({"path": path, "label": _label(layer, path), "what": what, "reason": reason})

    def walk(layers, prefix):
        for i, lyr in enumerate(layers or []):
            if not isinstance(lyr, dict):
                continue
            path = f"{prefix}{i}"
            kind = lyr.get("kind")
            if kind == "lottie":
                for what, why in _lottie(lyr, media):
                    add(lyr, path, what, why)
            elif kind == "code":
                for what, why in _code(lyr):
                    add(lyr, path, what, why)
            grads: set = set()
            p = lyr.get("params") or {}
            _gradients({k: v for k, v in p.items() if k != "composition"}, grads)
            for e in lyr.get("chain") or []:
                if not isinstance(e, dict):
                    continue
                ek, ep = e.get("kind"), e.get("params") or {}
                if ek == "effect":
                    name = ep.get("name")
                    if name != "custom" and _effects().get(name) is None:
                        add(lyr, path, f"effect {name}", "not in the effects catalogue")
                if ek == "mask" and isinstance(ep.get("source"), dict):
                    walk([ep["source"]], path + "/m")
                    ep = {k: v for k, v in ep.items() if k != "source"}
                _gradients(ep, grads)
            for g in sorted(grads - {"linear", "radial", "conic"}):
                add(lyr, path, f"{g} gradient", "not a gradient type")
            if kind == "scene3d":
                walk(lyr.get("screens"), path + "/")
                for o, where in _objects3d(p.get("objects")):
                    walk([(o.get("params") or {}).get("layer")], path + "/")
                    src = (o.get("params") or {}).get("src")
                    if o.get("kind") == "model" and isinstance(src, str) and plain_ref(src).lower().endswith(".fbx"):
                        add(lyr, path, f"{where} FBX model {src}",
                            "unsupported: convert it to GLB; FBX models are drawn only by the Chrome backend")
            if kind == "text" and isinstance(p.get("text"), str) and _BIDI_CONTROLS.search(p["text"]):
                add(lyr, path, "explicit bidi controls in the text (U+202A-202E, U+2066-2069)",
                    "unsupported: the native bidi handles plain text; remove the controls")
            if kind == "precomp" and isinstance(p.get("composition"), dict):
                walk(p["composition"].get("layers"), path + "/")
            walk(lyr.get("children"), path + "/")

    walk(comp.get("layers"), "")
    return out


IN_CHROME = "The render nodes draw it with Chrome. To draw it without Chrome, remove these layers."


def message(items: list[dict]) -> str:
    lines = [f"  {it['label']}: {it['what']} ({it['reason']})" for it in items[:20]]
    more = f"\n  ... and {len(items) - 20} more" if len(items) > 20 else ""
    return ("the native backend cannot draw this composition:\n" + "\n".join(lines) + more +
            "\n" + IN_CHROME)

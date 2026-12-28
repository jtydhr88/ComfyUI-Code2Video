from __future__ import annotations

from .findings import Finding
from .media import SCHEMES
from .schema import markup
from .schema.timing import spans


def _named_fonts(obj, out: list[str]) -> list[str]:
    if isinstance(obj, dict):
        if obj.get("markup") is True and isinstance(obj.get("text"), str):
            out += [a["font"] for _, a in markup.parse(obj["text"]) if a.get("font")]
        for k, v in obj.items():
            if k == "font" and isinstance(v, str):
                out.append(v)
            elif k not in ("composition", "children"):
                _named_fonts(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _named_fonts(v, out)
    return out


def missing_families(css: str) -> tuple[list[str], str]:
    from .render.native.text.fontbook import FALLBACK, GENERIC, book
    gone = []
    for raw in css.split(","):
        name = raw.strip().strip("\"'").strip()
        if generic := GENERIC.get(raw.strip().lower()):
            return gone, generic[0]
        if not name or name.split(":", 1)[0] in SCHEMES and ":" in name:
            return gone, name
        if name.lower() in book().spec or book().system(name, 400, False):
            return gone, name
        gone.append(name)
    return gone, FALLBACK[0]


def font_findings(comp: dict) -> list[Finding]:
    from .render import native
    from .render.native import thread
    if native.missing():
        return []
    named = [(s, dict.fromkeys(_named_fonts([s.layer.get("params"), s.layer.get("chain")], []))) for s in spans(comp)]
    if not any(fonts for _, fonts in named):
        return []
    known = thread.call(lambda: {css: missing_families(css) for _, fonts in named for css in fonts})
    out = []
    for s, fonts in named:
        for css in fonts:
            gone, drawn = known[css]
            if gone:
                out.append(Finding("warning", s.start, f"layers[{s.path}]", f"font {', '.join(gone)} is not on this "
                                   f"machine; its text is drawn in {drawn}", ""))
    return out

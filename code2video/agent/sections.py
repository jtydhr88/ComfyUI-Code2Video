from __future__ import annotations

from ..schema.timing import spans


def sections(comp: dict) -> list[dict]:
    sp = spans(comp)
    seqs = [s for s in sp if s.depth == 0 and s.layer.get("kind") == "sequence"]
    if not seqs:
        return []
    top = max(seqs, key=lambda s: s.end - s.start)
    out: list[dict] = []

    def walk(parent):
        for s in sp:
            if s.depth == parent.depth + 1 and s.path.startswith(parent.path + "/"):
                if s.layer.get("kind") == "sequence":
                    walk(s)
                else:
                    out.append({"n": len(out) + 1, "name": s.layer.get("name") or s.layer.get("id"),
                                "path": s.path, "start": round(s.start, 3), "end": round(s.end, 3)})
    walk(top)
    return out


def parse_range(text: str | None) -> tuple[float, float] | None:
    if not text:
        return None
    try:
        a, b = (float(x) for x in text.replace(" ", "").split("-", 1))
    except ValueError:
        raise ValueError(f"--range takes START-END in seconds (e.g. 120-135.5), got {text!r}") from None
    return a, b


def resolve(comp: dict, section: str | None = None, span: tuple[float, float] | None = None) -> tuple[float, float] | None:
    dur = float(comp["canvas"]["duration"])
    if span:
        if not 0 <= span[0] < span[1]:
            raise ValueError(f"range {span[0]:g}-{span[1]:g}: the start must be below the end")
        return span[0], min(span[1], dur)
    if not section:
        return None
    secs = sections(comp)
    if not secs:
        raise ValueError("a section needs a top-level Sequence (its scenes are the sections); use a range of seconds")
    picked = []
    for part in section.split(","):
        part = part.strip()
        lo, _, hi = part.partition("-") if part[:1].isdigit() else (part, "", "")
        if lo.isdigit():
            a, b = int(lo), int(hi or lo)
            got = [s for s in secs if a <= s["n"] <= b]
        else:
            got = [s for s in secs if s["name"] == part]
        if not got:
            raise ValueError(f"no section {part!r}; sections are 1-{len(secs)}" +
                             (" or the names " + ", ".join(s["name"] for s in secs if s["name"]) if
                              any(s["name"] for s in secs) else ""))
        picked += got
    return min(s["start"] for s in picked), max(s["end"] for s in picked)


def table(comp: dict) -> str:
    secs = sections(comp)
    if not secs:
        return ""
    return "sections (scenes of the top-level Sequence; --section N, N-M or a name): " + "; ".join(
        f"{s['n']}{' ' + s['name'] if s['name'] else ''} {s['start']:.2f}-{s['end']:.2f} s" for s in secs)

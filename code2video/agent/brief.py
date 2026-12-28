from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path
from typing import Callable

from ..findings import Finding
from ..kinds.core_3d_checks import walk_objects
from ..media import plain_ref
from ..schema.timing import spans
from .build import _close

FIELDS = {"": ("category", "format", "copy", "allow", "extra_text", "bare_end", "media", "timing", "sections", "chart",
               "code_layers", "captions"),
          "format": ("width", "height", "fps", "duration"), "media": ("file", "as_given"),
          "timing": ("text", "from", "to"), "sections": ("name", "copy", "media"), "chart": ("type", "title", "labels", "values"),
          "captions": ("words",)}
BAR = {"bar", "column", "hbar", "stacked", "stackedBar", "grouped", "waterfall"}
LINE = {"line", "area", "sparkline"}
PIE = {"pie", "donut"}
STRUCTURAL = {"group", "sequence", "precomp", "adjustment", "background", "camera", "audio"}
QUIET_KINDS = {"captions"}
LAST_ONLY = {"counter", "chart"}
WORD_BY_WORD = {*LAST_ONLY, "route", "code"}
LETTERS = re.compile(r"(?:(?<=^\S)|(?<=\s\S))\s(?=\S(?:\s|$))")
SMALL = 0.03
GIVEN = "the brief says as_given: show the whole file, unchanged and with nothing on it"
STRANGE = ("remove it; when the request implies it, add it to the brief's allow; when the request leaves wording to you, set "
           "extra_text in the brief")


def load(path: str | Path) -> dict:
    p = Path(path)

    def find(name: str) -> Path:
        f = p.parent / name
        if not f.is_file():
            raise ValueError(f"{p}: captions.words {name} does not exist (relative to brief.json)")
        return f
    return read(json.loads(p.read_text(encoding="utf-8-sig")), find)


def read(brief: dict, find: Callable[[str], Path]) -> dict:
    if not isinstance(brief, dict):
        raise ValueError("brief.json must be an object")
    for part, known in FIELDS.items():
        given = brief.get(part) if part else brief
        for d in given if isinstance(given, list) else [given]:
            for k in d if isinstance(d, dict) else ():
                if k not in known:
                    raise ValueError(f"brief.json: no field {part + '.' if part else ''}{k}{_close(k, known)}")
    cap = brief.get("captions")
    words = cap.get("words") if isinstance(cap, dict) else None
    if isinstance(words, str):
        words = json.loads(find(words).read_text(encoding="utf-8-sig"))
    return {**brief, "_words": words} if isinstance(words, list) else dict(brief)


def section(brief: dict, k: int, count: int, start: float, end: float) -> dict:
    secs = brief.get("sections") or []
    own = secs[k] if len(secs) == count else {}
    return {**brief, "sections": [], "format": {a: v for a, v in (brief.get("format") or {}).items() if a != "duration"},
            "timing": [{**t, "from": max(float(t.get("from", 0)) - start, 0),
                        "to": min(float(t.get("to", end)), end) - start} for t in brief.get("timing") or []
                       if float(t.get("from", 0)) < end and float(t.get("to", end)) > start],
            "_own": {_ws(c) for c in own.get("copy") or []} | {Path(str(f)).name.lower() for f in own.get("media") or []}}


def _ws(s: str) -> str:
    return " ".join(unicodedata.normalize("NFC", str(s)).replace("\u00a0", " ").split())


def _compact(s: str) -> str:
    return "".join(_ws(s).split())


def _bare(s: str) -> str:
    return re.sub(r"[^\w\s]", "", _ws(s).lower()).strip()


def _nums(s: str) -> list[float]:
    return [float(x.replace(",", "")) for x in re.findall(r"-?\d[\d,]*\.?\d*", s)]


def _is_num(tok: str) -> bool:
    return bool(re.fullmatch(r"[-+]?[$€£]?\d[\d,]*\.?\d*[%×x]?", tok))


class _Vocab:
    def __init__(self, brief: dict):
        self.copy = [_ws(c) for c in brief.get("copy") or [] if str(c).strip()]
        self.allow = [_ws(c) for c in brief.get("allow") or [] if str(c).strip()]
        ch = brief.get("chart") or {}
        self.allow += [_ws(str(x)) for x in ch.get("labels") or []]
        if ch.get("title"):
            self.copy.append(_ws(ch["title"]))
        self.items = sorted({_compact(x) for c in [*(brief.get("copy") or []), *self.copy, *self.allow] for x in (
            c, *str(c).splitlines()) if _compact(x)}, key=len, reverse=True)
        self.numbers = set()
        for s in self.copy + self.allow + [str(v) for v in ch.get("values") or []]:
            self.numbers |= {round(x, 6) for x in _nums(s)}
        self.words = {w.lower() for w in re.findall(r"[\w']+", " ".join(str(w.get("text", ""))
                                                                       for w in brief.get("_words") or []))}

    def exact(self, s: str) -> bool:
        return any(s in c for c in self.copy + self.allow)

    def composed(self, s: str) -> bool:
        s = _compact(s)
        if any(s in c for c in self.items):
            return True
        for c in self.items:
            s = s.replace(c, "\0") if len(c) > 1 else s
        rest = [x for x in s.split("\0") if x]
        return "\0" in s and rest == [str(k + 1) for k in range(len(rest))] or all(ch in self.items for x in rest for ch in x)

    def ci(self, s: str) -> str | None:
        return next((c for c in self.copy + self.allow if s.lower() in c.lower()), None)

    def bare(self, s: str) -> str | None:
        b = _bare(s)
        return next((c for c in self.copy + self.allow if b and b in _bare(c)), None) if b else None

    def number_ok(self, tok: str) -> bool:
        return all(round(x, 6) in self.numbers for x in _nums(tok)) if _nums(tok) else False


def _media_name(src: str) -> str:
    return Path(re.sub(r"^(input|output|temp):", "", plain_ref(src.split("?")[0]))).name.lower()


def _visible_texts(tracks: dict, comp_spans: dict) -> list[dict]:
    out = []
    for path, tr in tracks.items():
        vis = [(t, txt, sz) for t, op, txt, *rest in tr for sz in [rest[0] if rest else 0.0] if op > 0.5 and _ws(txt)]
        if not vis:
            continue
        kind = (comp_spans.get(path).layer.get("kind") if comp_spans.get(path) else None) or ""
        if kind in LAST_ONLY:
            vis = [vis[-1]]
        seen: dict[str, list[tuple[float, float]]] = {}
        for t, txt, sz in vis:
            seen.setdefault(_ws(txt), []).append((t, sz))
        for txt, ts in seen.items():
            out.append({"path": path, "kind": kind, "text": txt, "t0": min(t for t, _ in ts),
                        "t1": max(t for t, _ in ts), "size": max(z for _, z in ts)})
    return out


def _running(texts: list[str]) -> bool:
    per = [{w for w in t.split() if _is_num(w)} for t in texts]
    return len(set().union(*per)) > max(map(len, per), default=0) + 2


def _strange(texts: list[dict], v: _Vocab) -> list[tuple[dict, str]]:
    out: dict[str, list[tuple[dict, str]]] = {}
    for path in dict.fromkeys(it["path"] for it in texts):
        own = [it for it in texts if it["path"] == path]
        last = max(own, key=lambda it: it["t1"])
        counts = _running([it["text"] for it in own])
        for it in own:
            if v.composed(it["text"]):
                continue
            if it["kind"] not in WORD_BY_WORD:
                out.setdefault(path, []).append((it, it["text"]))
                continue
            phrase: list[str] = []
            for tok in [*LETTERS.sub("", it["text"]).split(), None]:
                known = tok is None or v.composed(tok) or tok.lower() in v.words or _is_num(tok) and (
                    v.number_ok(tok) or it["kind"] == "chart" or counts and it is not last)
                if not known and it["kind"] == "code" and not _is_num(tok):
                    phrase.append(tok)
                    continue
                out.setdefault(path, []).extend([(it, " ".join(phrase))] if phrase else [])
                phrase = []
                if not known:
                    out.setdefault(path, []).append((it, tok))
    found = []
    for hits in out.values():
        kept = {_compact(s): (it, s) for it, s in reversed(hits)}
        found += [kept[c] for c in reversed(kept) if not any(c != o and c in o and not _is_num(c) for o in kept)]
    return found


def _where(item: dict, sp: dict) -> str:
    s = sp.get(item["path"])
    name = (s.layer.get("name") or s.layer.get("id")) if s else None
    return f"layers[{item['path']}] {item['kind'] or 'layer'}" + (f" \"{name}\"" if name else "")


def check(comp: dict, brief: dict, rep=None, linked: dict[str, list[str]] | None = None) -> list[Finding]:
    F: list[Finding] = []
    sp = {s.path: s for s in spans(comp)}
    c = comp["canvas"]
    fmt = brief.get("format") or {}
    for k in ("width", "height", "fps", "duration"):
        if fmt.get(k) is not None and abs(float(c.get(k, 0)) - float(fmt[k])) > 1e-6:
            F.append(Finding("error", None, "canvas", f"{k} is {c.get(k):g}, the brief asks for {float(fmt[k]):g}",
                             f"set the composition's {k} to {fmt[k]}"))
    v = _Vocab(brief)
    texts = _visible_texts(rep.text_tracks, sp) if rep is not None else []

    only = bool(brief.get("copy")) and not brief.get("extra_text")
    for it, tok in _strange([it for it in texts if it["kind"] not in QUIET_KINDS and not (
            v.words and {w.lower() for w in re.findall(r"[\w']+", it["text"])} <= v.words)], v):
        ci, bare = v.ci(tok), v.bare(tok)
        where = _where(it, sp)
        if ci:
            F.append(Finding("warning", it["t0"], where, f"text \"{tok}\" changes the casing of the brief's "
                             f"\"{ci}\"", f"write it exactly as the brief does: \"{ci}\""))
        elif bare:
            F.append(Finding("warning", it["t0"], where, f"text \"{tok}\" changes the punctuation of the brief's "
                             f"\"{bare}\"", f"keep every mark of the brief: \"{bare}\""))
        elif only and _is_num(tok):
            F.append(Finding("warning", it["t0"], where, f"number \"{tok}\" is not in the brief or its data", STRANGE))
        elif only:
            small = 0 < it.get("size", 0) < SMALL and not _nums(tok)
            F.append(Finding("info" if small else "warning", it["t0"], where, f"text \"{tok}\" is not in the brief" +
                             (" (small)" if small else ""), STRANGE))

    own = brief.get("_own")
    for cp in v.copy:
        if own is not None and cp not in own:
            continue
        cover = [False] * len(cp)
        low = cp.lower()
        for it in texts:
            for frag in {it["text"], *it["text"].split()}:
                f = frag.lower()
                if not f:
                    continue
                i = low.find(f)
                while i >= 0:
                    for k in range(i, i + len(f)):
                        cover[k] = True
                    i = low.find(f, i + 1)
        miss = "".join(ch if not cv and not ch.isspace() else " " for ch, cv in zip(cp, cover)).split()
        if not any(cover):
            F.append(Finding("warning", None, "brief", f"\"{cp}\" is not on screen",
                             "put the brief's text on screen verbatim (a Text layer, or split over layers word by word)"))
        elif miss:
            F.append(Finding("warning", None, "brief", f"\"{cp}\" is on screen without "
                             + ", ".join(f"\"{m}\"" for m in miss[:6]),
                             "show every word and mark of it as text"))

    for tm in brief.get("timing") or []:
        want = _ws(tm.get("text", ""))
        a, b = float(tm.get("from", 0)), float(tm.get("to", c["duration"]))
        if not want or rep is None:
            continue
        ts = [t for path, tr in rep.text_tracks.items() for t, op, txt, *_ in tr
              if op > 0.5 and want.lower() in _ws(txt).lower()]
        if not ts:
            continue
        t0, t1 = min(ts), max(ts)
        if t0 > a + 0.6 or t1 < b - 0.3 or t0 < a - 0.3 or t1 > b + 0.6:
            enter = f"enter later, at {a:g} s" if t0 < a - 0.3 else f"enter so it is readable by {a + 0.5:g} s"
            leave = f"be off the screen by {b + 0.5:g} s" if t1 > b + 0.6 else f"stay fully on screen until {b:g} s"
            F.append(Finding("warning", t0, f"\"{want}\"", f"readable {t0:.2f}-{t1:.2f} s; the brief asks for "
                             f"{a:g}-{b:g} s", f"{enter} and {leave}"))

    srcs: dict[str, list[str]] = {}
    models: set[str] = set()
    named = {ref: file for file, refs in (linked or {}).items() for ref in refs}
    for s in sp.values():
        params = s.layer.get("params") or {}
        src = params.get("src")
        if isinstance(src, str) and src:
            srcs.setdefault(_media_name(named.get(src, src)), []).append(s.path)
        models |= {_media_name(o["params"]["src"]) for o, _ in walk_objects(params.get("objects")) if (o.get("params") or {}).get("src")}
    for a_ in comp.get("audio") or []:
        srcs.setdefault(_media_name(a_["params"]["src"]), []).append("audio")
    models |= {name for file in linked or {} if (name := _media_name(file)) not in srcs}
    for m in brief.get("media") or []:
        m = {"file": m} if isinstance(m, str) else m
        name = _media_name(str(m.get("file", "")))
        if not name or name.endswith(".json") or name in models:
            continue
        paths = srcs.get(name)
        if not paths:
            if own is not None and name not in own:
                continue
            F.append(Finding("warning", None, "brief", f"the supplied {m['file']} is not used",
                             f"use it (an Image / Video layer, or an Audio Track for a sound, with src \"{Path(str(m['file'])).name}\")"))
            continue
        if not m.get("as_given"):
            continue
        for p in paths:
            s = sp.get(p)
            if s is None:
                continue
            for e in s.layer.get("chain") or []:
                if e.get("kind") in ("effect", "mask", "blend") or (e.get("kind") == "transform" and isinstance(
                        (e.get("params") or {}).get("opacity"), (int, float)) and e["params"]["opacity"] < 0.9):
                    what = (e.get("params") or {}).get("name") or e.get("kind")
                    F.append(Finding("warning", s.start, _where({"path": p, "kind": s.layer.get("kind")}, sp),
                                     f"{what} changes how the supplied {m['file']} looks", GIVEN))
        if rep is not None and rep.layer_samples:
            F += _overlays(m["file"], set(paths), rep, sp, float(c["width"]) * float(c["height"]))
            F += _cropped(m["file"], set(paths), rep, sp, float(c["width"]), float(c["height"]))

    secs = brief.get("sections") or []
    if len(secs) >= 2 and rep is not None:
        spans_ = []
        for k, sec in enumerate(secs):
            ts = []
            for cp in sec.get("copy") or []:
                ts += [t for tr in rep.text_tracks.values() for t, op, txt, *_ in tr
                       if op > 0.5 and _bare(cp) and _bare(cp) in _bare(txt)]
            for f in sec.get("media") or []:
                nm = Path(str(f)).name.lower()
                ts += [t for t, ls in zip(rep.sample_times, rep.layer_samples) for L in ls
                       if L["path"] in set(srcs.get(nm, [])) and L["op"] > 0.5]
            spans_.append((min(ts), max(ts)) if ts else None)
        for k in range(len(secs) - 1):
            a_, b_ = spans_[k], spans_[k + 1]
            na, nb = secs[k].get("name") or f"section {k + 1}", secs[k + 1].get("name") or f"section {k + 2}"
            if a_ is None or b_ is None:
                continue
            if b_[0] < a_[0]:
                F.append(Finding("warning", b_[0], "sections", f"\"{nb}\" starts ({b_[0]:.2f} s) before \"{na}\" "
                                 f"({a_[0]:.2f} s)", "keep the brief's order of sections"))
            elif b_[0] < a_[1] - 0.6:
                F.append(Finding("warning", b_[0], "sections", f"\"{na}\" and \"{nb}\" are on screen together "
                                 f"{b_[0]:.2f}-{a_[1]:.2f} s", "end the first before the second starts (a Sequence holds "
                                 "scenes one after the other)"))

    ch = brief.get("chart")
    if ch:
        charts = [s for s in sp.values() if s.layer.get("kind") == "chart"]
        vals = [float(x) for x in ch.get("values") or []]
        labs = [_ws(str(x)) for x in ch.get("labels") or []]
        want = str(ch.get("type") or "bar")
        fam = BAR if want in BAR else LINE if want in LINE else PIE if want in PIE else {want}
        if charts:
            ok, cf = False, []
            for s in charts:
                p = s.layer.get("params") or {}
                d = p.get("data") if isinstance(p.get("data"), dict) else {}
                got_l = [_ws(str(x)) for x in d.get("labels") or []]
                series = d.get("values") if isinstance(d.get("values"), list) else \
                    ((d.get("series") or [{}])[0].get("values") if isinstance(d.get("series"), list) and
                     d.get("series") else None)
                got_v = [float(x) for x in series or [] if isinstance(x, (int, float))]
                kind = str(p.get("chart", "bar"))
                probs = []
                if kind not in fam:
                    probs.append(f"type {kind}, the brief asks for a {want} chart")
                if labs and got_l != labs:
                    probs.append(f"labels {got_l} instead of {labs}")
                if vals and (len(got_v) != len(vals) or any(abs(x - y) > 1e-6 * max(1, abs(y))
                                                            for x, y in zip(got_v, vals))):
                    probs.append(f"values {got_v} instead of {vals}")
                if not probs:
                    ok = True
                    break
                cf.append(Finding("warning", s.start, _where({"path": s.path, "kind": "chart"}, sp),
                                  "chart " + "; ".join(probs), "use the brief's chart type, labels and values as given"))
            if not ok:
                F += cf
        elif own is None:
            shown = " ".join(it["text"] for it in texts)
            nums = {round(x, 6) for x in _nums(shown)}
            miss = [f"{lab} {val:g}" if lab else f"{val:g}" for lab, val in zip(labs or [""] * len(vals), vals)
                    if round(val, 6) not in nums]
            if miss:
                F.append(Finding("warning", None, "chart", f"the brief asks for a {want} chart; there is no Chart layer "
                                 f"and these values are never on screen as numbers: {', '.join(miss[:8])}",
                                 "use C2V_ChartLayer with the brief's data, or label every bar / point with its value "
                                 "on one shared baseline"))
    return F


def _overlays(file: str, media_paths: set, rep, sp: dict, frame_area: float) -> list[Finding]:
    hits: dict[str, list[float]] = {}
    boxes: dict[str, dict] = {}
    for t, ls in zip(rep.sample_times, rep.layer_samples):
        med = [L for L in ls if L["path"] in media_paths and L["op"] > 0.3]
        for M in med:
            ma = max(1.0, (M["x1"] - M["x0"]) * (M["y1"] - M["y0"]))
            for L in ls:
                p, q = L["path"], M["path"]
                if L["kind"] in STRUCTURAL or L["kind"] in ("cursor",) or L["op"] < 0.3 or L.get("z", -1) <= M.get("z", -1):
                    continue
                if p == q or p.startswith(q + "/") or q.startswith(p + "/"):
                    continue
                la = (L["x1"] - L["x0"]) * (L["y1"] - L["y0"])
                if la > 0.9 * frame_area:
                    continue
                ix = max(0.0, min(L["x1"], M["x1"]) - max(L["x0"], M["x0"]))
                iy = max(0.0, min(L["y1"], M["y1"]) - max(L["y0"], M["y0"]))
                if ix * iy >= 0.02 * ma and ix * iy >= 0.5 * la:
                    hits.setdefault(p, []).append(t)
                    boxes[p] = L
    out = []
    dt = (rep.sample_times[-1] - rep.sample_times[0]) / max(1, len(rep.sample_times) - 1)
    for p, ts in hits.items():
        if len(ts) < 2:
            continue
        L = boxes[p]
        out.append(Finding("warning", ts[0], _where({"path": p, "kind": L["kind"]}, sp),
                           f"drawn over the supplied {file} ({ts[0]:.2f}-{ts[-1]:.2f} s, about {len(ts) * dt:.1f} s)",
                           GIVEN))
    return out


def _cropped(file: str, media_paths: set, rep, sp: dict, W: float, H: float) -> list[Finding]:
    ts, worst = [], None
    for t, ls in zip(rep.sample_times, rep.layer_samples):
        for L in ls:
            raw = L.get("raw")
            if L["path"] not in media_paths or L["op"] < 0.5 or not raw:
                continue
            x0, y0, x1, y1 = raw
            w, h = max(1.0, x1 - x0), max(1.0, y1 - y0)
            out = max(-x0 / w, -y0 / h, (x1 - W) / w, (y1 - H) / h)
            if out > 0.02:
                ts.append(t)
                if worst is None or out > worst[0]:
                    worst = (out, t, L)
    if len(ts) < 2:
        return []
    out, t, L = worst
    return [Finding("warning", ts[0], _where({"path": L["path"], "kind": L["kind"]}, sp),
                    f"the supplied {file} is cut off by the frame edge {ts[0]:.2f}-{ts[-1]:.2f} s (up to {out:.0%} "
                    "of it outside the frame)", GIVEN)]


def text(findings: list[Finding]) -> str:
    head = f"brief check: {len(findings)} finding(s)" + ("" if findings else " — the piece matches brief.json")
    return "\n".join([head] + [f.line() for f in findings])

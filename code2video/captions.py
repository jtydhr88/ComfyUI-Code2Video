from __future__ import annotations

import ast
import json
import re
from typing import Any

from . import zh_words

TIME_RE = r"(?:(\d+):)?(\d{1,2}):(\d{2})[,.](\d{1,3})"
CUE_RE = re.compile(rf"^\s*{TIME_RE}\s*-->\s*{TIME_RE}")
TAG_RE = re.compile(r"<(\d+:)?\d{1,2}:\d{2}[.,]\d{1,3}>")
CJK_RE = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uac00-\ud7af]")
PUNCT = set("，。！？、；：,.!?;:)]}）】」』”’…")
CLOSING = PUNCT - set(",.:") | set("%％℃°")
WORD_SECONDS = 0.35


def _ts(h, m, s, ms) -> float:
    return int(h or 0) * 3600 + int(m) * 60 + int(s) + int(ms.ljust(3, "0")) / 1000


def _num(v: Any) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def tokens(text: str) -> list[str]:
    out: list[str] = []
    for w in text.split():
        if not CJK_RE.search(w):
            out.append(w)
            continue
        buf = ""
        for ch in w:
            if CJK_RE.match(ch):
                if buf:
                    out.append(buf)
                buf = ch
            elif ch in PUNCT and buf:
                buf += ch
            else:
                if buf and CJK_RE.match(buf[-1]):
                    out.append(buf)
                    buf = ""
                buf += ch
        if buf:
            out.append(buf)
    return out


def spread(text: str, start: float, end: float) -> list[dict]:
    toks = tokens(text)
    if not toks:
        return []
    weights = [max(len(t.strip("".join(PUNCT))), 1) for t in toks]
    total, t, out = sum(weights), start, []
    for tok, w in zip(toks, weights):
        d = (end - start) * w / total
        out.append({"text": tok, "start": round(t, 4), "end": round(t + d, 4)})
        t += d
    return out


def _word(o: dict) -> dict | None:
    text = next((o[k] for k in ("text", "word", "value", "token") if isinstance(o.get(k), str)), None)
    if text is None:
        return None
    start = next((_num(o[k]) for k in ("start", "begin", "from", "start_time") if _num(o.get(k)) is not None), None)
    end = next((_num(o[k]) for k in ("end", "to", "end_time") if _num(o.get(k)) is not None), None)
    ts = o.get("timestamp")
    if isinstance(ts, (list, tuple)) and len(ts) == 2:
        start, end = _num(ts[0]) if start is None else start, _num(ts[1]) if end is None else end
    return {"text": text.strip(), "start": start, "end": end, "new_page": bool(o.get("new_page"))}


def _is_word(text: str) -> bool:
    bare = text.strip("".join(PUNCT))
    return bool(bare) and all(CJK_RE.match(ch) for ch in bare) and (
        len(bare) <= zh_words.LONGEST or zh_words.words(bare, [])[0] == {0, len(bare)})


def _from_obj(data: Any) -> list[dict]:
    if isinstance(data, dict):
        for key in ("words", "word_segments", "chunks"):
            if isinstance(data.get(key), list) and data[key]:
                return _from_obj(data[key])
        if isinstance(data.get("segments"), list):
            out = []
            for seg in data["segments"]:
                ws = seg.get("words") if isinstance(seg, dict) else None
                part = _from_obj(ws) if ws else _from_obj([seg])
                if part:
                    part[0]["new_page"] = True
                out += part
            return out
        w = _word(data)
        return [w] if w else []
    if not isinstance(data, list):
        raise ValueError("captions: expected a list of {text, start, end} or a transcription object")
    out = []
    for item in data:
        if isinstance(item, (list, tuple)) and len(item) >= 3 and isinstance(item[0], str):
            item = {"text": item[0], "start": item[1], "end": item[2]}
        if not isinstance(item, dict):
            raise ValueError(f"captions: cannot read {item!r} as a word")
        w = _word(item)
        if w is None:
            raise ValueError(f"captions: {item!r} has no text")
        if w["start"] is not None and w["end"] is not None and len(tokens(w["text"])) > 1 and not _is_word(w["text"]):
            part = spread(w["text"], w["start"], w["end"])
            part[0]["new_page"] = True
            out += part
        else:
            out.append(w)
    return out


def _from_cues(text: str) -> list[dict]:
    out: list[dict] = []
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    i = 0
    while i < len(lines):
        m = CUE_RE.match(lines[i])
        if not m:
            i += 1
            continue
        g = m.groups()
        start, end = _ts(*g[:4]), _ts(*g[4:])
        i += 1
        body = []
        while i < len(lines) and lines[i].strip():
            body.append(lines[i].strip())
            i += 1
        cue = " ".join(body)
        words = _vtt_words(cue, start, end) if TAG_RE.search(cue) else spread(re.sub(r"<[^>]+>", "", cue), start, end)
        if words:
            words[0]["new_page"] = True
        out += words
    return out


def _vtt_words(cue: str, start: float, end: float) -> list[dict]:
    parts = re.split(r"<((?:\d+:)?\d{1,2}:\d{2}[.,]\d{1,3})>", cue)
    times = [start] + [_ts(*re.match(TIME_RE, p).groups()) for p in parts[1::2]]
    texts = [re.sub(r"<[^>]+>", "", p) for p in parts[0::2]]
    out = []
    for k, (txt, t0) in enumerate(zip(texts, times)):
        t1 = times[k + 1] if k + 1 < len(times) else end
        out += spread(txt, t0, t1)
    return out


def parse(text: str, duration: float = 0.0) -> list[dict]:
    s = (text or "").strip()
    if not s:
        return []
    words: list[dict] | None = None
    if s[0] in "[{":
        for loader in (json.loads, ast.literal_eval):
            try:
                words = _from_obj(loader(s))
                break
            except (ValueError, SyntaxError):
                continue
    if words is None and any(CUE_RE.match(line) for line in s.splitlines()[:6]):
        words = _from_cues(s)
    if words is None:
        toks = tokens(s)
        total = duration if duration > 0 else WORD_SECONDS * len(toks)
        words = spread(s, 0.0, total)
        if duration <= 0:
            words = [{**w, "start": round(i * WORD_SECONDS, 4), "end": round((i + 1) * WORD_SECONDS, 4)}
                     for i, w in enumerate(words)]
    return finish(words)


def finish(words: list[dict]) -> list[dict]:
    out = [dict(w) for w in words if str(w.get("text", "")).strip()]
    for i, w in enumerate(out):
        if w.get("start") is None:
            w["start"] = out[i - 1]["end"] if i and out[i - 1].get("end") is not None else 0.0
    for i, w in enumerate(out):
        if w.get("end") is None:
            nxt = out[i + 1]["start"] if i + 1 < len(out) else None
            w["end"] = nxt if nxt is not None and nxt > w["start"] else w["start"] + WORD_SECONDS
        w["start"], w["end"] = round(float(w["start"]), 4), round(max(float(w["end"]), float(w["start"])), 4)
        if not w.get("new_page"):
            w.pop("new_page", None)
    out.sort(key=lambda w: w["start"])
    return whole_words(out)


def whole_words(words: list[dict]) -> list[dict]:
    text, at = "", []
    for w in words:
        at.append(len(text))
        text += w["text"]
    starts, leaning = zh_words.words(text, [(i, i + len(w["text"])) for w, i in zip(words, at)])
    out: list[dict] = []
    for w, i in zip(words, at):
        inside = out and zh_words.HAN.match(text[i - 1:i + 1]) and zh_words.HAN.match(w["text"]) and i not in starts
        closes = out and all(ch in CLOSING for ch in w["text"])
        if (inside or closes) and not w.get("new_page"):
            out[-1] = {**out[-1], "text": out[-1]["text"] + w["text"], "end": max(out[-1]["end"], w["end"])}
        else:
            measure = i and text[i - 1].isdigit() and zh_words.HAN.match(w["text"])
            out.append({**w, "keep": True} if out and (i in leaning or measure) and not w.get("new_page") else w)
    return out


def check(words: Any) -> list[str]:
    if not isinstance(words, list):
        return ["words must be a list of {text, start, end}"]
    errs = []
    for i, w in enumerate(words):
        if not isinstance(w, dict) or not isinstance(w.get("text"), str):
            errs.append(f"[{i}] needs text")
            continue
        extra = set(w) - {"text", "start", "end", "new_page", "keep"}
        if extra:
            errs.append(f"[{i}] unknown field(s) {', '.join(sorted(extra))}; a word is {{text, start, end, new_page?, keep?}}")
        s, e = _num(w.get("start")), _num(w.get("end"))
        if s is None or e is None or e < s or s < 0:
            errs.append(f"[{i}] needs start <= end, seconds >= 0")
    return errs

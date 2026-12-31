from __future__ import annotations

import json
import os
import shlex
import subprocess
from pathlib import Path

from .longform import HUMAN_LONG, OVER_TIME, compared_from, notes
from .video import contact_sheet, decode, strip_times

SHEET_SPAN = 60.0
HUMAN = {"title": {"n": 11, "length": (5, 30), "largest_text": (0.045, 0.62), "longest_still": 4.4, "final_hold": 4.4},
         "lower-third": {"n": 4, "length": (4, 12), "largest_text": (0.014, 0.072), "longest_still": 11.8, "final_hold": 11.8},
         "chart": {"n": 9, "length": (5, 43), "largest_text": (0.021, 0.25), "longest_still": 10.8, "final_hold": 10.8},
         "kinetic": {"n": 7, "length": (3.5, 16), "largest_text": (0.040, 0.56), "longest_still": 1.6, "final_hold": 1.6},
         "promo": {"n": 11, "length": (12, 21), "largest_text": (0.012, 0.36), "longest_still": 6.1, "final_hold": 3.4},
         "captions": {"n": 5, "length": (8, 15), "largest_text": (0.029, 0.19), "longest_still": 1.2, "final_hold": 0.6}}

KINDS = (*HUMAN, *HUMAN_LONG)
MEASURES = ("largest_text", "longest_still", "final_hold")
LONG_MEASURES = (*MEASURES, *OVER_TIME, "wpm")

PROMPT = """You look at a motion-graphics video before it goes to the client. You only see still frames; you have not
seen how it was made and must not guess.

Brief: {brief}
{copy}
Images (open every one of them with the Read tool before answering):
{sheets}
{strips}

Name the errors any viewer sees in the frames and would call a mistake: text cut off, overlapping or covered by a shape
or image; text that differs from the brief (added headline, badge or claim; changed casing or punctuation; missing
words); a supplied image changed that the brief asks to show as given; an empty, black or
broken frame; a glitch; an empty plate; an element left over from a previous scene; a value label that disagrees with
its bar; a spoken phrase with no caption when captions were asked. Give the time (from the frame labels) and the place.
Taste is no error: quiet or loud, small or large type, few or many colours, still holds or constant motion, plain or busy
grounds are all right. When there is no error the list is empty.

Answer with JSON only, no other text:
{{"blocking": [{{"t": 2.5, "where": "...", "problem": "...", "fix": "..."}}]}}
"""


def kind_of(brief: dict | None) -> str | None:
    kind = (brief or {}).get("category")
    return kind if kind in KINDS else None


def lengths(kind: str) -> str:
    if kind in HUMAN_LONG:
        return "{:g}-{:g} minutes".format(*HUMAN_LONG[kind]["minutes"])
    return "{:g}-{:g} s".format(*HUMAN[kind]["length"])


def uncompared(m: dict | None, kind: str, untaken: str) -> dict[str, str]:
    human, seen = HUMAN_LONG.get(kind) or HUMAN[kind], m or {}
    short = kind in HUMAN_LONG and m is not None and m["duration"] < compared_from(kind)
    out = {}
    for name in LONG_MEASURES if kind in HUMAN_LONG else MEASURES:
        if name not in human:
            out[name] = "no human data for this kind"
        elif short and (name in OVER_TIME or name == "longest_still" and m["duration"] <= human[name]):
            out[name] = f"the film is {m['duration']:g} s, shorter than the human {kind} films ({lengths(kind)})"
        elif seen.get(name) is None:
            out[name] = "the film shows no text" if m and name == "largest_text" else \
                "the human films are narrated in English" if name == "wpm" and "cpm" in seen else untaken
    return out


def human_range(kind: str, without: dict | tuple = ()) -> dict:
    human = HUMAN_LONG.get(kind) or HUMAN[kind]
    used = {k: human[k] for k in LONG_MEASURES if k in human and k not in without}
    return {"n": human["n"], **used, **({"wpm_n": human["wpm_n"]} if "wpm" in used else {})} if used else {}


def right_kind(m: dict | None, kind: str) -> str | None:
    if kind not in HUMAN_LONG or m is None or m["duration"] >= compared_from(kind):
        return None
    t = m["duration"]
    fit = [f"{k} ({lengths(k)})" for k, h in HUMAN.items() if h["length"][0] <= t <= h["length"][1]]
    return (f"human {kind} films run {lengths(kind)}, this film {t:g} s. " +
            (f"Human pieces of its length: {', '.join(fit)}" if fit else "No measured human piece is of its length; the short "
             f"kinds: {', '.join(f'{k} ({lengths(k)})' for k in HUMAN)}"))


def longest_still(kind: str | None) -> float | None:
    return (HUMAN_LONG.get(kind) or HUMAN[kind])["longest_still"] if kind else None


def sheet_spans(a: float, b: float, sections: list[dict] | None = None) -> list[tuple[float, float, str]]:
    if b - a <= SHEET_SPAN * 1.5:
        return [(a, b, "")]
    starts = sorted(s["start"] for s in sections or [] if a < s["start"] < b)
    out, cur = [], a
    while b - cur > 1e-6:
        far = cur + SHEET_SPAN
        snap = [t for t in starts if cur + SHEET_SPAN / 3 <= t <= far]
        nxt = b if b - cur <= SHEET_SPAN * 1.5 else (snap[-1] if snap else far)
        out.append((cur, nxt))
        cur = nxt
    label = lambda x, y: ", ".join(str(s["n"]) for s in sections or [] if s["start"] < y and s["end"] > x)
    return [(x, y, label(x, y)) for x, y in out]


def make_inputs(video: str | Path, brief: str, out: Path, strips: list[float] | None = None,
                brief_json: dict | None = None, span: tuple[float, float] | None = None,
                sections: list[dict] | None = None) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    _, info = decode(video, times=[0.0])
    dur = info["duration"]
    a, b = span or (0.0, dur)
    strips = strips or [round(a + (b - a) * 0.3, 2), round(a + (b - a) * 0.75, 2)]
    sheets = []
    parts = sheet_spans(a, b, sections)
    for i, (x, y, secs) in enumerate(parts, 1):
        name = "sheet.jpg" if len(parts) == 1 else f"sheet{i:02d}.jpg"
        contact_sheet(video, out / name, times=[round(x + (y - x) * (k + 0.5) / 16, 3) for k in range(16)], thumb=400)
        sheets.append((name, x, y, secs))
    names = []
    for i, c in enumerate(strips[:3], 1):
        contact_sheet(video, out / f"strip{i}.jpg", times=strip_times(c, 0.8, 8), thumb=400)
        names.append(f"- strip{i}.jpg: 8 frames densely around {c:.1f} s")
    copy = ""
    if brief_json and brief_json.get("copy"):
        copy = "Text the brief requires on screen, verbatim: " + "; ".join(json.dumps(c, ensure_ascii=False)
                                                                            for c in brief_json["copy"]) + "\n"
    if len(sheets) == 1 and span is None:
        sheet_lines = f"- sheet.jpg: 16 frames of the draft at even times over its {dur:.1f} s"
    else:
        sheet_lines = "\n".join(f"- {n}: 16 frames at even times from {x:.1f} to {y:.1f} s" +
                                (f" (sections {s})" if s else "") for n, x, y, s in sheets)
        sheet_lines += (f"\n  ({len(sheets)} sheets cover {a:.1f}-{b:.1f} s of the {dur:.1f} s film in order; a "
                        "finding names its sheet and the time from the frame label)")
    prompt = PROMPT.format(brief=brief.strip(), copy=copy, sheets=sheet_lines, strips="\n".join(names))
    (out / "prompt.md").write_text(prompt, encoding="utf-8")
    images = [n for n, *_ in sheets] + [f"strip{i}.jpg" for i in range(1, len(names) + 1)]
    return {"dir": str(out), "prompt": str(out / "prompt.md"), "images": images}


def reviewer_cmd(arg: str) -> list[str]:
    raw = arg.strip()
    if raw.startswith("["):
        return json.loads(raw)
    return shlex.split(raw, posix=os.name != "nt")


def run_reviewer(cmd: list[str], folder: Path, timeout: float = 900) -> list[dict]:
    r = subprocess.run(cmd, cwd=folder, input=(folder / "prompt.md").read_bytes(), capture_output=True,
                       timeout=timeout)
    raw = r.stdout.decode("utf-8", "replace")
    (folder / "reviewer.out").write_text(raw, encoding="utf-8")
    return parse(raw)


def parse(text: str) -> list[dict]:
    try:
        found = json.loads(text[text.index("{"): text.rindex("}") + 1])["blocking"]
    except (ValueError, KeyError):
        raise ValueError(f"the reviewer did not answer with {{\"blocking\": [...]}}: {text[:3000]}") from None
    return found


def verdict(blocking: list[dict], beyond: list[dict], unseen: dict | None = None) -> tuple[str, str]:
    need = [f"fix the {len(blocking)} blocking finding(s)"] if blocking else []
    if beyond:
        need.append(f"bring the {len(beyond)} measured value(s) into the human range of the category, unless the brief asks for it")
    if need:
        return "FIX", "; ".join(need)
    if unseen is None:
        return "PASS", "no blocking finding; the brief has no measured category, nothing was compared with human pieces"
    return "PASS", "no blocking finding and no compared measure outside what human pieces of the category do"


def outside(m: dict | None, kind: str | None) -> list[dict]:
    if m is None or kind is None:
        return []
    skip = uncompared(m, kind, "")
    if kind in HUMAN_LONG:
        return notes(m, kind, skip)
    out, h = [], HUMAN[kind]
    human = f"human {kind} pieces: {{}} (n = {h['n']})"
    if "largest_text" not in skip and not h["largest_text"][0] <= m["largest_text"] <= h["largest_text"][1]:
        lo, hi = h["largest_text"]
        out.append({"where": f"largest text {m.get('largest_text_label', '')}".strip(),
                    "measured": f"{m['largest_text'] * 100:.1f} % of the frame height",
                    "target": human.format(f"{lo * 100:g}-{hi * 100:g} %"),
                    "fix": "resize the largest text into that range, unless the brief asks for this size"})
    if "longest_still" not in skip and m["longest_still"] > h["longest_still"]:
        out.append({"where": "whole piece", "measured": f"{m['longest_still']:.1f} s without a visible change",
                    "target": human.format(f"at most {h['longest_still']:.1f} s"),
                    "fix": "give that stretch a change, unless the brief asks for a still hold"})
    if "final_hold" not in skip and m["final_hold"] > h["final_hold"]:
        out.append({"where": "ending", "measured": f"{m['final_hold']:.1f} s hold after the last change",
                    "target": human.format(f"at most {h['final_hold']:.1f} s"),
                    "fix": "shorten the final hold or land the last element later"})
    return out


def report(blocking: list[dict], beyond: list[dict], unseen: dict | None = None) -> str:
    def fmt(kind: str, f: dict) -> str:
        t = f.get("t")
        ts = f"t={float(t):.1f}s" if isinstance(t, (int, float)) else "t=-"
        what = f.get("problem") or f"{f['measured']} -> {f['target']}"
        return f"{kind}: {ts} · {f.get('where', '')} · {what} → {f.get('fix', '')}"
    v, why = verdict(blocking, beyond, unseen)
    return "\n".join([*(fmt("BLOCKING", f) for f in blocking), *(fmt("measured", f) for f in beyond),
                      *(f"not compared: {k}: {x}" for k, x in (unseen or {}).items()), f"verdict: {v} — {why}"])


def spoken_words(comp: dict | None, brief_json: dict | None) -> list[dict] | None:
    if brief_json and brief_json.get("_words"):
        return brief_json["_words"]
    if comp is None:
        return None
    from .look import caption_words
    return caption_words(comp)


def measures_of_looks(looks: list[dict]) -> dict:
    big, end = max((x["measures"] for x in looks), key=lambda m: m.get("max_text") or 0), looks[-1]
    last = end["motion"].get("last_event")
    return {"duration": round(sum(x["duration"] for x in looks), 2), "largest_text": big.get("max_text"),
            "largest_text_label": big.get("max_text_label", ""), "longest_still": max(x["motion"].get("max_gap", x["duration"]) for x in looks),
            "final_hold": None if last is None else end["duration"] - last}


def measures_from_look(path: Path, duration: float) -> dict | None:
    try:
        look = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return measures_of_looks([{**look, "duration": duration}])

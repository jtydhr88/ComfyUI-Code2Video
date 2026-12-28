from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import numpy as np

from .. import audiofeatures
from ..agent import work
from ..agent.client import part_of
from ..fonts import FONT_FILES
from ..input_files import IMAGES, SOUNDS, VIDEOS
from ..kinds.core_3d import MODEL_EXT
from ..loudness import Meter
from ..media import SCHEMES, MediaError, MediaResolver, image_size, plain_ref, probe_video
from ..render.audio import RATE, decoded
from ..speech import transcripts
from . import films

LISTS = ("beats", "downbeats", "onsets")
KINDS = {"image": (*IMAGES, ".hdr", ".exr"), "video": VIDEOS, "audio": SOUNDS, "model": (*MODEL_EXT, ".vrm"), "vector": (".svg",),
         "font": FONT_FILES, "data": (".json", ".csv", ".srt", ".vtt", ".geojson", ".txt")}
KIND_OF = {ext: kind for kind, exts in KINDS.items() for ext in exts}
COUNT = 100
LOADERS = set(work.LOADERS.items())
SLOTS = {"C2V_ImageLayer": "image", "C2V_VideoLayer": "video"}


def empty_slots(wf: dict) -> dict[str, str]:
    return {k: kind for k, n in wf.items() if (kind := SLOTS.get(n["class_type"])) and not n["inputs"].get(kind)
            and not str(n["inputs"].get("src") or "").strip()}


def _annotated(ref: str) -> str:
    scheme, colon, rest = plain_ref(ref).partition(":")
    return f"{rest} [{scheme}]" if scheme in SCHEMES else "" if colon else f"{scheme} [input]"


def used(wf: dict) -> list[dict]:
    out, empty = [], empty_slots(wf)
    for nid, n in wf.items():
        if nid in empty:
            title = (n.get("_meta") or {}).get("title") or part_of(n).split("/")[-1]
            out.append({"node": nid, "input": "src", "kind": empty[nid], "value": "", "label": title or empty[nid]})
            continue
        for k, v in n["inputs"].items():
            if not isinstance(v, str) or not v.strip() or "{{" in v or not (k.endswith("src") or (n["class_type"], k) in LOADERS):
                continue
            value = _annotated(v.strip())
            path = Path(value.rpartition(" [")[0])
            if (kind := KIND_OF.get(path.suffix.lower())) in ("image", "video", "audio", "model"):
                out.append({"node": nid, "input": k, "kind": kind, "value": value,
                            "label": (n.get("_meta") or {}).get("title") or path.stem})
    return out


@lru_cache(maxsize=32)
def _sound(path: Path, mtime: float) -> dict:
    from comfy_extras.nodes_audio import load
    meter, kept = Meter(), []
    for block in decoded(path):
        meter.add(block)
        kept.append(block.mean(0))
    x = np.concatenate(kept) if kept else np.zeros(0, np.float32)
    out = {**meter.result(), "level": meter.level()}
    if out["lufs"] is None:
        return out
    g = audiofeatures.beat_grid(x, RATE)
    waveform, sr = load(str(path))
    said = transcripts(np.ascontiguousarray(waveform.numpy(), np.float32), sr)
    gaps, loud = np.diff(g["beats"]), [np.abs(x[int(t * RATE):int((t + 0.1) * RATE)]).max(initial=0) for t in g["onsets"]]
    return {**out, "bpm": g["bpm"], **{k: [round(t, 3) for t in g[k]] for k in ("beats", "downbeats", "onsets")},
            "onset_db": [round(20 * float(np.log10(max(v, 1e-6)))) for v in loud],
            **({"beat_drift": round(float(gaps.std() / np.median(gaps)), 3)} if len(gaps) > 1 else {}), **({"speech": said} if said else {})}


def _heard(path: Path, offset: int) -> tuple[dict, int | None]:
    facts = dict(_sound(path, path.stat().st_mtime))
    level, said, peaks = facts.pop("level"), facts.pop("speech", []), facts.pop("onset_db", [])
    lists = {k: facts.pop(k) for k in LISTS if k in facts}
    timed = [*((k, t, t) for k, v in lists.items() for t in v), *(("onset_db", t, x) for t, x in zip(lists.get("onsets", []), peaks)),
             *((i, x["start"], x) for i, s in enumerate(said) for x in s["segments"])]
    seconds: list[tuple[str, list]] = [("", [x]) for x in level]
    at = [min(int(t), len(seconds) - 1) for _, t, _ in timed]
    for k, (_, _, x) in zip(at, timed):
        seconds[k][1].append(x)
    shown, following = films.page(seconds, offset)
    end = offset + len(shown)

    def here(name) -> list:
        return [x for k, (n, _, x) in zip(at, timed) if n == name and offset <= k < end]
    return {**facts, **({"count": {k: len(v) for k, v in lists.items()}} if lists else {}), "seconds": [offset, end], "level": level[offset:end],
            **({k: here(k) for k in (*LISTS, "onset_db")} if lists else {}),
            **({"speech": [{**s, "segments": here(i)} for i, s in enumerate(said)]} if said else {})}, following


def _audio(path: Path) -> dict:
    import av
    with av.open(str(path)) as c:
        if not c.streams.audio:
            raise MediaError(f"{path.name} has no audio stream")
        s = c.streams.audio[0]
        seconds = float(s.duration * s.time_base) if s.duration else (c.duration or 0) / 1e6
        return {"duration": round(seconds, 3), "sample_rate": s.rate, "channels": s.channels}


def _probe(path: Path, ref: str, alone: int | None = None) -> dict:
    kind = KIND_OF.get(path.suffix.lower(), "file")
    out = {"ref": ref, "kind": kind}
    try:
        if kind == "image":
            out["width"], out["height"] = image_size(path)
        elif kind == "video":
            v = probe_video(path)
            out |= {k: v[k] for k in ("width", "height", "frames", "audio", "alpha")}
            out |= {"fps": round(v["fps"], 3), "duration": round(v["duration"], 4)}
        elif kind == "audio":
            out |= _audio(path)
        if alone is not None and (kind == "audio" or out.get("audio")):
            out["sound"], following = _heard(path, alone)
            out |= {"next_offset": following} if following else {}
    except Exception as e:
        out["unreadable"] = f"{type(e).__name__}: {e}"
    return out


def listing(folder: str | None = None, film: str | None = None, offset: int = 0) -> dict:
    roots = MediaResolver(allow_files=False).roots
    ref = plain_ref(folder) if folder else f"input:code2video/{films.Film(film).name}" if film else "input:"
    ref = ref if ":" in ref else f"input:{ref}"
    scheme, _, rest = ref.partition(":")
    if scheme not in roots:
        raise ValueError(f"folder {folder!r}: name a folder or a file under input:, output: or temp:")
    root = roots[scheme]
    at = (root / rest).resolve()
    if not at.is_relative_to(root):
        raise ValueError(f"folder {folder!r} is outside ComfyUI's {scheme} folder")

    def name(p: Path) -> str:
        return f"{scheme}:{p.relative_to(root).as_posix()}"
    if at.is_file():
        return {"files": [_probe(at, name(at), alone=offset)]}
    if not at.is_dir():
        if film and not folder:
            return {"folder": ref, "files": []}
        raise ValueError(f"no folder or file {ref}")
    entries = [p for p in at.iterdir() if not p.name.startswith(".")]
    files = sorted((p for p in entries if p.is_file()), key=lambda p: (-p.stat().st_mtime, p.name))
    return {"folder": ref, "folders": sorted(name(p) for p in entries if p.is_dir()), "count": len(files),
            "files": [_probe(p, name(p)) for p in files[offset:offset + COUNT]],
            **({"next_offset": offset + COUNT} if len(files) > offset + COUNT else {})}

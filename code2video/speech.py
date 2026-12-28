from __future__ import annotations

import hashlib
import json
import os
import re
from contextvars import ContextVar
from pathlib import Path

import numpy as np

from . import captions as cap
from .findings import Finding

SENTENCE_END = re.compile(r"[.!?。！？…]+[\"'”’)\]]*$")
SURE = 0.5
PHRASE_END = re.compile(r"[,;:，；：、—–]+[\"'”’)\]]*$")


def bare(text: str) -> str:
    return re.sub(r"[^\w']+", "", text, flags=re.UNICODE).lower()


def said(words: list[dict], key: str) -> list[dict]:
    texts = [bare(w["text"]) for w in words]
    hits = [w for w, t in zip(words, texts) if t == key]
    if hits or not key:
        return hits
    first = [i for i, t in enumerate(texts) for _ in t]
    line, at = "".join(texts), -1
    ends = {sum(map(len, texts[:i])) for i in range(len(texts) + 1)}
    while (at := line.find(key, at + 1)) >= 0:
        a, b = words[first[at]], words[first[at + len(key) - 1]]
        if cap.CJK_RE.search(key) or {at, at + len(key)} <= ends:
            hits.append({**a, "text": " ".join(w["text"] for w in words[first[at]:first[at + len(key) - 1] + 1]), "end": b["end"]})
    return hits


def find_word(words: list[dict], word: str = "", index: int = 0, occurrence: int = 1) -> dict:
    if word.strip():
        hits = said(words, bare(word))
        if len(hits) < occurrence:
            raise ValueError(f"{word!r} occurs {len(hits)} time(s) in: {' '.join(w['text'] for w in words[:40])}")
        return hits[occurrence - 1]
    if not -len(words) <= index < len(words):
        raise ValueError(f"index {index} is outside the {len(words)} words")
    return words[index]


def boundaries(words: list[dict], pause: float = 0.35) -> tuple[list[float], list[float]]:
    sentences, phrases = [], []
    for i, w in enumerate(words):
        prev = words[i - 1] if i else None
        sentence = prev is None or bool(SENTENCE_END.search(prev["text"])) or bool(w.get("new_page"))
        if sentence:
            sentences.append(w["start"])
        if sentence or PHRASE_END.search(prev["text"]) or w["start"] - prev["end"] >= pause:
            phrases.append(w["start"])
    return sentences, phrases


def whisper_models() -> dict[str, Path]:
    dirs = [Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "whisper"]
    try:
        import folder_paths
        dirs.append(Path(folder_paths.models_dir) / "whisper")
    except ImportError:
        pass
    out: dict[str, Path] = {}
    for d in dirs:
        if d.is_dir():
            for f in sorted(d.glob("*.pt")):
                out.setdefault(f.stem, f)
    return out


def whisper_installed() -> bool:
    import importlib.util
    return importlib.util.find_spec("whisper") is not None


def whisper_available() -> bool:
    return whisper_installed() and bool(whisper_models())


def whisper_help(model: str) -> str:
    out = [] if whisper_installed() else ["install the Python package (pip install openai-whisper)"]
    if model not in whisper_models():
        name = model if model.replace("-", "").replace(".", "").isalnum() else "base"
        out.append(f"put {name}.pt in models/whisper or ~/.cache/whisper (python -c \"import whisper; "
                   f"whisper.load_model('{name}')\" downloads it there)")
    return "Transcribe (Whisper): " + ", then ".join(out) if out else ""


class NotHeard(LookupError):
    pass


known_only: ContextVar[bool] = ContextVar("c2v_speech_known_only", default=False)


def _heard() -> Path:
    import folder_paths
    return Path(folder_paths.get_system_user_directory("code2video")) / "heard"


def _sound(signal: np.ndarray, sr: int) -> str:
    return hashlib.sha256(np.ascontiguousarray(signal).tobytes() + str(sr).encode()).hexdigest()[:32]


def _line(words: list[str]) -> str:
    out = words[0]
    for a, b in zip(words, words[1:]):
        out += b if cap.CJK_RE.search(a[-1]) and cap.CJK_RE.search(b[0]) else f" {b}"
    return out


def transcripts(signal: np.ndarray, sr: int) -> list[dict]:
    out = []
    for file in sorted(_heard().glob(f"{_sound(signal, sr)}-*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        said = json.loads(file.read_text(encoding="utf-8"))
        lines: list[list[dict]] = []
        for w in said["words"]:
            if w.get("new_page") or not lines:
                lines.append([])
            lines[-1].append(w)
        heard = {k: said[k] for k in ("model", "language", "detected") if said.get(k)} | {"segments": [
            {"start": line[0]["start"], "end": line[-1]["end"], "text": _line([w["text"] for w in line])} for line in lines]}
        out += [heard] if heard not in out else []
    return out


def heard(signal: np.ndarray, sr: int, model: str, language: str = "", prompt: str = "") -> dict:
    asked = hashlib.sha256(json.dumps([model, language, prompt]).encode()).hexdigest()[:16]
    kept = _heard() / f"{_sound(signal, sr)}-{asked}.json"
    if kept.is_file():
        return json.loads(kept.read_text(encoding="utf-8"))
    if known_only.get():
        raise NotHeard("this speech was not transcribed yet")
    out = {**transcribe(signal, sr, whisper_models()[model], language, prompt), "model": model}
    kept.parent.mkdir(parents=True, exist_ok=True)
    part = kept.with_suffix(f".{os.getpid()}")
    part.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    os.replace(part, kept)
    return out


def language_findings(node: str, said: dict) -> list[Finding]:
    if not said["detected"]:
        return []
    return [Finding("warning", None, f"node {node} (C2V_Transcribe)", f"language is {said['language']!r}, the speech sounds like "
                    f"{said['detected']!r}: the words are a guess in the wrong language", "leave language empty, and prompt too "
                    "unless it is in the spoken language")]


def _other_language(model, x: np.ndarray, start: float, language: str) -> str:
    import whisper
    from whisper.audio import N_FRAMES, SAMPLE_RATE
    from whisper.tokenizer import TO_LANGUAGE_CODE
    mel = whisper.log_mel_spectrogram(whisper.pad_or_trim(x[int(start * SAMPLE_RATE):]), model.dims.n_mels)
    _, chance = model.detect_language(whisper.pad_or_trim(mel, N_FRAMES).to(model.device))
    top = max(chance, key=chance.get)
    return "" if top == TO_LANGUAGE_CODE.get(language.lower(), language.lower()) or chance[top] < SURE else top


def transcribe(signal: np.ndarray, sr: int, model_path: Path, language: str = "", prompt: str = "") -> dict:
    from math import gcd

    import torch
    try:
        import whisper
    except ImportError:
        raise RuntimeError("Transcribe needs the Python package openai-whisper (pip install openai-whisper)") from None
    from scipy.signal import resample_poly
    x = np.asarray(signal, np.float64)
    x = x.mean(0) if x.ndim == 2 else x
    if sr != 16000:
        g = gcd(int(sr), 16000)
        x = resample_poly(x, 16000 // g, int(sr) // g)
    try:
        import comfy.model_management as mm
        device = mm.get_torch_device()
    except ImportError:
        mm, device = None, torch.device("cpu")
    model = whisper.load_model(str(model_path), device=device)
    heads = getattr(whisper, "_ALIGNMENT_HEADS", {}).get(model_path.stem)
    if heads:
        model.set_alignment_heads(heads)
    try:
        r = model.transcribe(x.astype(np.float32), word_timestamps=True, fp16=device.type == "cuda",
                             language=language or None, condition_on_previous_text=False,
                             initial_prompt=prompt or None)
        spoken = r.get("segments") or []
        detected = _other_language(model, x.astype(np.float32), spoken[0]["start"] if spoken else 0.0, language) \
            if language and model.is_multilingual else ""
    finally:
        del model
        if mm is not None:
            mm.soft_empty_cache()
    words: list[dict] = []
    for seg in spoken:
        part = [{"text": w["word"].strip(), "start": round(float(w["start"]), 3), "end": round(float(w["end"]), 3)}
                for w in seg.get("words") or [] if w["word"].strip()]
        if part:
            part[0]["new_page"] = True
        words += part
    return {"words": cap.finish(words), "language": language, "detected": detected}

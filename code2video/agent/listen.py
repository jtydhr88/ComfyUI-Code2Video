from __future__ import annotations

from dataclasses import replace

import numpy as np

from ..findings import Finding
from ..loudness import APART, Meter, quiet
from ..render.audio import Placement, mix

LOUDER = "gain_db of its Audio Track makes it louder; c2v_media measures the file"
SOFTER = "gain_db of its Audio Track below 0, or a file that stays within full scale"


def measured(stereo: np.ndarray) -> dict:
    meter = Meter()
    meter.add(stereo)
    return meter.result()


def of_mix(facts: dict, fix: str = LOUDER) -> list[Finding]:
    low, over = quiet(facts["lufs"]), (facts["peak_db"] or 0) > 0
    return ([Finding(low[0], None, "audio", f"the film's sound: {low[1]}", fix)] if low else []) + ([Finding(
        "warning", None, "audio", f"the film's sound clips: its peaks reach {facts['peak_db']:g} dB above digital full scale (0 dBFS), where "
        "a player cuts them off", SOFTER)] if over else [])


def listen(placements: list[Placement], seconds: float) -> tuple[dict, list[Finding]]:
    tracks: list[dict] = []
    out, _ = mix(placements, seconds, heard=lambda p, alone: tracks.append({"track": p.label, **measured(alone)}))
    facts = {"film": measured(out), "tracks": tracks}
    found = of_mix(facts["film"])
    if facts["film"]["lufs"] is None and not any(t["track"].startswith("audio[") for t in tracks):
        found = [replace(f, level="info") for f in found]
    top = max(tracks, key=lambda t: -np.inf if t["lufs"] is None else t["lufs"])
    if facts["film"]["lufs"] is None or len(tracks) < 2:
        return facts, found
    for t in tracks:
        if t["lufs"] is None and t["track"].startswith("audio["):
            found.append(Finding("warning", None, t["track"], "this track is silent for as long as it plays in the film", LOUDER))
        elif t["lufs"] is not None and top["lufs"] - t["lufs"] > APART:
            found.append(Finding("info", None, t["track"], f"measures {t['lufs']:g} LUFS in the film, {top['lufs'] - t['lufs']:.1f} LU below "
                                 f"{top['track']}; WCAG 1.4.7 calls {APART:g} dB below speech a background that does not disturb it", ""))
    return facts, found

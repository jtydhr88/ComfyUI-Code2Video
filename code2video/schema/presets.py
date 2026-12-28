from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

RUNTIME_DIR = Path(__file__).resolve().parents[2] / "web" / "runtime"
PRESETS_PATH = RUNTIME_DIR / "presets.json"
CHANNELS = ("opacity", "scale", "dx", "dy", "rotation", "blur", "reveal", "clip_top", "clip_right", "clip_bottom",
            "clip_left")


@lru_cache(maxsize=1)
def presets() -> dict:
    return json.loads(PRESETS_PATH.read_text(encoding="utf-8"))


def enter_exit_names() -> list[str]:
    return list(presets()["enter_exit"])


def transition_names() -> list[str]:
    return list(presets()["transitions"])


def preset_layers(name: str) -> list[str] | None:
    return presets()["enter_exit"].get(name, {}).get("layers")

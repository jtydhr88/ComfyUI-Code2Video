from __future__ import annotations

from pathlib import Path

MEDIA = Path(__file__).resolve().parents[2] / "examples" / "media"


def example_media() -> list[Path]:
    return sorted(MEDIA.iterdir())

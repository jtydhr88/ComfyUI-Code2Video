from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, NamedTuple


class Made(NamedTuple):
    log: str
    error: dict | None = None
    file: Path | None = None


class App(ABC):
    name: str
    language: str
    makes: tuple[str, ...]

    @abstractmethod
    def found(self) -> dict[str, str] | None: ...

    @abstractmethod
    def run(self, script: Path, modules: Path, shared: Path, folder: Path, facts: dict[str, Any], job) -> Made: ...

    @abstractmethod
    def stop(self, job) -> None: ...

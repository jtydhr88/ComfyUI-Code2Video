from __future__ import annotations


class NotCovered(NotImplementedError):
    def __init__(self, message: str, items: list[dict] | None = None):
        super().__init__(message)
        self.items = items or []

"""Token accounting. Every LLM call is recorded by pipeline stage and model."""

from __future__ import annotations

import threading
from dataclasses import asdict, dataclass


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    calls: int = 0

    def add(self, other: Usage) -> None:
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens
        self.cache_read_tokens += other.cache_read_tokens
        self.cache_write_tokens += other.cache_write_tokens
        self.calls += other.calls

    def to_dict(self) -> dict[str, int]:
        return asdict(self)


@dataclass
class UsageRow:
    stage: str
    model: str
    usage: Usage


class UsageTracker:
    """Thread-safe: the API server runs several pipelines at once."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._rows: dict[tuple[str, str], Usage] = {}

    def record(self, stage: str, model: str, usage: Usage) -> None:
        with self._lock:
            self._rows.setdefault((stage or "other", model), Usage()).add(usage)

    def rows(self) -> list[UsageRow]:
        with self._lock:
            return [
                UsageRow(stage, model, Usage(**u.to_dict()))
                for (stage, model), u in sorted(self._rows.items())
            ]

    def total(self) -> Usage:
        total = Usage()
        for row in self.rows():
            total.add(row.usage)
        return total

    def by_stage(self) -> dict[str, Usage]:
        out: dict[str, Usage] = {}
        for row in self.rows():
            out.setdefault(row.stage, Usage()).add(row.usage)
        return out

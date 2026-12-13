"""Persistent state: posts already looked at, giveaways waiting for the morning
digest, and a log of opened posts used for rate limiting across runs."""

from __future__ import annotations

import json
import time
from pathlib import Path

from .config import Limits

HOUR = 3600
DAY = 24 * HOUR


class State:
    def __init__(self, path: str | Path, clock=time.time):
        self.path = Path(path)
        self.clock = clock
        self.processed: dict[str, dict] = {}
        self.opens: list[float] = []
        self.pending: list[dict] = []  # giveaways found at night, sent in the morning
        if self.path.exists():
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self.processed = data.get("processed", {})
            self.opens = data.get("opens", [])
            self.pending = data.get("pending", [])

    def save(self) -> None:
        cutoff = self.clock() - DAY
        self.opens = [t for t in self.opens if t >= cutoff]
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(
            json.dumps(
                {"processed": self.processed, "opens": self.opens, "pending": self.pending},
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        tmp.replace(self.path)

    def seen(self, shortcode: str) -> bool:
        return shortcode in self.processed

    def mark(self, shortcode: str, result: str, **extra) -> None:
        self.processed[shortcode] = {"result": result, "ts": self.clock(), **extra}

    def opens_left(self, limits: Limits) -> int:
        now = self.clock()
        last_hour = sum(1 for t in self.opens if t >= now - HOUR)
        last_day = sum(1 for t in self.opens if t >= now - DAY)
        return max(0, min(limits.posts_opened_per_hour - last_hour, limits.posts_opened_per_day - last_day))

    def record_open(self) -> None:
        self.opens.append(self.clock())

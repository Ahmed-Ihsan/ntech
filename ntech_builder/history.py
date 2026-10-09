"""Score history persistence and momentum computation."""

import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from trend_radar.momentum import classify_trajectory

SPARK_LIMIT = 20


@dataclass
class Momentum:
    spark: list[int]
    change_pct: float | None
    velocity: float
    acceleration: float
    trajectory: str
    confidence: float


def _hours_between(earlier: datetime, later: datetime) -> float:
    return (later - earlier).total_seconds() / 3600


def momentum(points: list[tuple[datetime, int]]) -> Momentum:
    ordered = sorted(points, key=lambda entry: entry[0])
    if len(ordered) < 3:
        return Momentum(
            spark=[],
            change_pct=None,
            velocity=0.0,
            acceleration=0.0,
            trajectory="new",
            confidence=0.0,
        )
    window = ordered[-SPARK_LIMIT:]
    spark = [score for _, score in window]
    first, last = spark[0], spark[-1]
    change_pct = None if first == 0 else round((last - first) / first * 100, 1)

    hours_prev = _hours_between(window[-3][0], window[-2][0])
    hours_last = _hours_between(window[-2][0], window[-1][0])
    velocity_prev = (window[-2][1] - window[-3][1]) / hours_prev if hours_prev > 0 else 0.0
    if hours_last > 0:
        velocity = (window[-1][1] - window[-2][1]) / hours_last
        acceleration = (velocity - velocity_prev) / hours_last
    else:
        velocity = 0.0
        acceleration = 0.0

    return Momentum(
        spark=spark,
        change_pct=change_pct,
        velocity=velocity,
        acceleration=acceleration,
        trajectory=classify_trajectory(velocity, acceleration, score=last),
        confidence=min(1.0, len(ordered) / 8),
    )


class History:
    """Per-URL score timeline, stored as {url: [(timestamp, score), ...]} oldest first."""

    def __init__(self) -> None:
        self._entries: dict[str, list[tuple[datetime, int]]] = {}

    @classmethod
    def load(cls, path: Path) -> "History":
        history = cls()
        if not path.exists():
            return history
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid history file: {path}") from exc
        for url, entries in raw.items():
            history._entries[url] = [
                (datetime.fromisoformat(timestamp), score) for timestamp, score in entries
            ]
        return history

    def save(self, path: Path) -> None:
        payload = {
            url: [[timestamp.isoformat(), score] for timestamp, score in entries]
            for url, entries in self._entries.items()
        }
        text = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        path.write_text(text, encoding="utf-8")

    def record(self, url: str, score: int, at: datetime) -> None:
        if at.tzinfo is None or at.tzinfo.utcoffset(at) is None:
            raise ValueError(f"record() requires a timezone-aware datetime, got {at!r}")
        entries = self._entries.setdefault(url, [])
        for index, (timestamp, _) in enumerate(entries):
            if timestamp == at:
                entries[index] = (at, score)
                return
        entries.append((at, score))
        entries.sort(key=lambda entry: entry[0])

    def first_seen(self, url: str) -> datetime | None:
        entries = self._entries.get(url)
        return entries[0][0] if entries else None

    def points(self, url: str) -> list[tuple[datetime, int]]:
        return list(self._entries.get(url, []))

    def prune(self, now: datetime, days: int = 7) -> None:
        cutoff = now - timedelta(days=days)
        for url in list(self._entries):
            kept = [entry for entry in self._entries[url] if entry[0] >= cutoff]
            if kept:
                self._entries[url] = kept
            else:
                del self._entries[url]

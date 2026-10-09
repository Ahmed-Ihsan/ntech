"""Fetch items from Trend Radar sources, or load them from a JSON dump."""

import json
from pathlib import Path

from trend_radar.core import TrendRadar
from trend_radar.models import IntelItem

from ntech_builder.config import Config


def collect(cfg: Config) -> tuple[list[IntelItem], list[str]]:
    """Fetch fresh items from every configured source; never saves or translates."""
    snapshot = TrendRadar(use_cache=True).collect(
        sources=cfg.sources,
        limit=cfg.limit_per_source,
        save=False,
        translate=False,
    )
    return snapshot.items, list(snapshot.errors)


def load_offline(path: Path) -> list[IntelItem]:
    """Rebuild items from a JSON list of IntelItem dictionaries."""
    entries = json.loads(path.read_text(encoding="utf-8"))
    return [IntelItem.from_dict(entry) for entry in entries]

"""Fetch items from Trend Radar sources and NTech feeds, or load from a JSON dump."""

import json
from datetime import UTC, datetime
from pathlib import Path

from trend_radar.core import TrendRadar
from trend_radar.models import IntelItem

from ntech_builder.config import Config
from ntech_builder.curate import max_age_for
from ntech_builder.feeds import fetch_feeds
from ntech_builder.youtube import fetch_youtube


def collect(cfg: Config) -> tuple[list[IntelItem], list[str]]:
    """Fetch fresh items from every configured source; never saves or translates."""
    # YouTube is fetched here rather than by Trend Radar, whose YouTube source
    # drops publish dates; without them years-old videos pass the age filter.
    snapshot = TrendRadar(use_cache=True).collect(
        sources=[source for source in cfg.sources if source != "youtube"],
        limit=cfg.limit_per_source,
        save=False,
        translate=False,
    )
    items = list(snapshot.items)
    errors = list(snapshot.errors)

    if "youtube" in cfg.sources and cfg.youtube_channels:
        videos, video_errors = fetch_youtube(cfg.youtube_channels)
        items.extend(videos)
        errors.extend(video_errors)

    if cfg.feeds:
        try:
            feed_items, feed_errors = fetch_feeds(
                cfg.feeds,
                cfg.limit_per_feed,
                cfg.rsshub_url,
                datetime.now(UTC),
                {tier: max_age_for(tier, cfg) for tier in ("a", "b", "c")},
            )
        except Exception as exc:  # noqa: BLE001 — a dead feeds tier must not kill the build
            errors.append(f"feeds: {exc}")
        else:
            items.extend(feed_items)
            errors.extend(feed_errors)

    return items, errors


def load_offline(path: Path) -> list[IntelItem]:
    """Rebuild items from a JSON list of IntelItem dictionaries."""
    entries = json.loads(path.read_text(encoding="utf-8"))
    return [IntelItem.from_dict(entry) for entry in entries]

"""Fetch items from Trend Radar sources and NTech feeds, or load from a JSON dump."""

import json
from pathlib import Path

from trend_radar.core import TrendRadar
from trend_radar.models import IntelItem
from trend_radar.sources.rss import RSSSource

from ntech_builder.config import Config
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
            rss = RSSSource(feeds={feed.name: feed.url for feed in cfg.feeds})
            feed_items = rss.fetch(
                limit=len(cfg.feeds) * cfg.limit_per_feed,
                per_feed_limit=cfg.limit_per_feed,
            )
        except Exception as exc:  # noqa: BLE001 — a dead feeds tier must not kill the build
            errors.append(f"feeds: {exc}")
        else:
            langs = {feed.name: feed.lang for feed in cfg.feeds}
            for item in feed_items:
                item.extra["lang"] = langs.get(item.extra.get("feed"), "en")
            items.extend(feed_items)

    return items, errors


def load_offline(path: Path) -> list[IntelItem]:
    """Rebuild items from a JSON list of IntelItem dictionaries."""
    entries = json.loads(path.read_text(encoding="utf-8"))
    return [IntelItem.from_dict(entry) for entry in entries]

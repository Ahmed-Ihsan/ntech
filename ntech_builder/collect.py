"""Fetch items from Trend Radar sources and NTech feeds, or load from a JSON dump."""

import json
from collections import Counter
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import NamedTuple

from trend_radar.core import TrendRadar
from trend_radar.models import IntelItem

from ntech_builder.config import Config
from ntech_builder.curate import max_age_for
from ntech_builder.feeds import fetch_feeds
from ntech_builder.youtube import fetch_youtube

# One company feed carries its whole archive, far more than a window ever holds.
LAB_LIMIT = 200


class Collected(NamedTuple):
    items: list[IntelItem]
    errors: list[str]
    # Everything the companies posted inside the window; its newest part is also in items.
    labs: list[IntelItem]


def daily_slice(entries: list[IntelItem], cfg: Config, now: datetime) -> list[IntelItem]:
    """The daily issue's share of the company feeds: each feed's first recent entries."""
    taken: Counter = Counter()
    picked = []
    for item in entries:
        feed = item.extra.get("feed")
        published = item.extra.get("published")
        max_age = max_age_for(item.extra.get("tier"), cfg)
        if published and now - datetime.fromisoformat(published) > max_age:
            continue
        if taken[feed] >= cfg.limit_per_feed:
            continue
        # Translation and link previews edit issue items in place; the lab listing keeps its own.
        extra = {**item.extra, "rank": taken[feed]}
        picked.append(replace(item, extra=extra, tags=list(item.tags)))
        taken[feed] += 1
    return picked


def _collect_labs(cfg: Config, now: datetime) -> tuple[list[IntelItem], list[str]]:
    feeds = [feed for company in cfg.labs for feed in company.feeds]
    if not feeds:
        return [], []
    window = timedelta(days=cfg.labs_window_days)
    max_ages = {tier: max(window, max_age_for(tier, cfg)) for tier in ("a", "b", "c")}
    try:
        return fetch_feeds(feeds, LAB_LIMIT, cfg.rsshub_url, now, max_ages)
    except Exception as exc:  # noqa: BLE001 — a dead listing must not kill the build
        return [], [f"labs: {exc}"]


def collect(cfg: Config) -> Collected:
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

    now = datetime.now(UTC)
    labs, lab_errors = _collect_labs(cfg, now)
    errors.extend(lab_errors)
    # Ahead of the other feeds, so that equal scores favour a company's own words.
    items.extend(daily_slice(labs, cfg, now))

    if cfg.feeds:
        try:
            feed_items, feed_errors = fetch_feeds(
                cfg.feeds,
                cfg.limit_per_feed,
                cfg.rsshub_url,
                now,
                {tier: max_age_for(tier, cfg) for tier in ("a", "b", "c")},
            )
        except Exception as exc:  # noqa: BLE001 — a dead feeds tier must not kill the build
            errors.append(f"feeds: {exc}")
        else:
            items.extend(feed_items)
            errors.extend(feed_errors)

    return Collected(items, errors, labs)


def load_offline(path: Path) -> list[IntelItem]:
    """Rebuild items from a JSON list of IntelItem dictionaries."""
    entries = json.loads(path.read_text(encoding="utf-8"))
    return [IntelItem.from_dict(entry) for entry in entries]

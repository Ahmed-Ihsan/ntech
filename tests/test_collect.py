"""Tests for ntech_builder.collect."""

from datetime import UTC, datetime, timedelta

import pytest
from trend_radar.models import IntelItem, SourceType

from ntech_builder.collect import collect, daily_slice
from ntech_builder.config import Company, Config, LabFeed

NOW = datetime(2026, 10, 9, 12, tzinfo=UTC)
ACME = [Company("Acme", "acme", [LabFeed("Acme News", "https://acme.test/feed", tier="a")])]


class FakeSnapshot:
    def __init__(self, items, errors):
        self.items = items
        self.errors = errors


class FakeTrendRadar:
    last_sources = None

    def __init__(self, *args, **kwargs):
        pass

    def collect(self, sources, limit, save, translate):
        FakeTrendRadar.last_sources = list(sources)
        item = IntelItem(
            title="Hacker News story",
            source=SourceType.HACKERNEWS,
            url="https://news.example/1",
            score=100,
            description="A story.",
        )
        return FakeSnapshot([item], ["hackernews: boom"])


class FakeFeeds:
    calls = None
    failure = None

    @staticmethod
    def fetch(feeds, limit, rsshub_url, now, max_ages):
        FakeFeeds.calls = (list(feeds), limit, rsshub_url)
        if FakeFeeds.failure:
            raise FakeFeeds.failure
        items = [
            IntelItem(title=f"{feed.name} headline", source=SourceType.RSS,
                      url=f"https://feed.example/{index}")
            for index, feed in enumerate(feeds)
        ]
        return items, ["feed Gone: boom"]


class FakeYouTube:
    channels_arg = None

    @staticmethod
    def fetch(channels):
        FakeYouTube.channels_arg = list(channels)
        item = IntelItem(
            title="Fresh video",
            source=SourceType.YOUTUBE,
            url="https://www.youtube.com/watch?v=abc123DEF45",
            score=1000,
        )
        item.extra["published"] = "2026-10-09T10:00:00+00:00"
        return [item], ["youtube: 1/11 channels unavailable (X)"]


@pytest.fixture(autouse=True)
def reset_fakes(monkeypatch):
    import ntech_builder.collect as collect_module

    monkeypatch.setattr(collect_module, "TrendRadar", FakeTrendRadar)
    monkeypatch.setattr(collect_module, "fetch_feeds", FakeFeeds.fetch)
    monkeypatch.setattr(collect_module, "fetch_youtube", FakeYouTube.fetch)
    FakeYouTube.channels_arg = None
    FakeFeeds.calls = None
    FakeFeeds.failure = None
    FakeTrendRadar.last_sources = None


def test_collect_fetches_trend_radar_and_feeds():
    cfg = Config(labs=[])
    items, errors, _labs = collect(cfg)

    assert FakeTrendRadar.last_sources == [s for s in cfg.sources if s != "youtube"]
    assert [item.title for item in items if item.source is SourceType.HACKERNEWS]
    assert len([item for item in items if item.source is SourceType.RSS]) == len(cfg.feeds)
    assert errors == ["hackernews: boom", "youtube: 1/11 channels unavailable (X)", "feed Gone: boom"]
    assert FakeFeeds.calls == (cfg.feeds, cfg.limit_per_feed, cfg.rsshub_url)


def test_collect_feed_failure_becomes_error_string():
    FakeFeeds.failure = RuntimeError("reader crashed")
    items, errors, _labs = collect(Config(sources=["hackernews"], labs=[]))

    assert [item.title for item in items] == ["Hacker News story"]
    assert errors == ["hackernews: boom", "feeds: reader crashed"]


def test_collect_without_feeds_skips_the_reader():
    FakeFeeds.failure = AssertionError("the feed reader must not be used without feeds")
    items, errors, _labs = collect(Config(feeds=[], sources=["hackernews"], labs=[]))

    assert [item.title for item in items] == ["Hacker News story"]
    assert errors == ["hackernews: boom"]


def test_collect_fetches_youtube_from_configured_channels():
    cfg = Config(feeds=[], labs=[])
    items, _errors, _labs = collect(cfg)
    assert FakeYouTube.channels_arg == cfg.youtube_channels
    assert [item.title for item in items if item.source is SourceType.YOUTUBE] == ["Fresh video"]


def test_collect_skips_youtube_when_not_a_source():
    cfg = Config(feeds=[], sources=["hackernews"], labs=[])
    _items, errors, _labs = collect(cfg)
    assert FakeYouTube.channels_arg is None
    assert errors == ["hackernews: boom"]


def _entry(n: int, age_hours: int, tier: str = "b") -> IntelItem:
    item = IntelItem(title=f"Post {n}", source=SourceType.RSS, url=f"https://a.test/{n}", score=0)
    published = (datetime.now(UTC) if age_hours < 0 else NOW) - timedelta(hours=max(age_hours, 0))
    item.extra.update(feed="Acme News", tier=tier, rank=n, published=published.isoformat())
    return item


def test_daily_slice_matches_the_old_window_and_limit():
    cfg = Config(limit_per_feed=2)
    entries = [_entry(0, 1), _entry(1, 100), _entry(2, 2), _entry(3, 3)]
    picked = daily_slice(entries, cfg, NOW)
    assert [(item.url[-1], item.extra["rank"]) for item in picked] == [("0", 0), ("2", 1)]
    picked[0].title = "changed"
    picked[0].extra["image"] = "x"
    assert entries[0].title == "Post 0"
    assert "image" not in entries[0].extra


def test_collect_keeps_the_whole_window_for_labs_and_a_slice_for_the_issue(monkeypatch):
    calls = []

    def fetch(feeds, limit, rsshub_url, now, max_ages):
        calls.append(([feed.name for feed in feeds], limit, max_ages))
        return [_entry(n, -1) for n in range(12)], ["feed Acme Research: boom"]

    monkeypatch.setattr("ntech_builder.collect.fetch_feeds", fetch)
    items, errors, labs = collect(Config(feeds=[], sources=[], labs=ACME))

    assert len(labs) == 12
    assert len([item for item in items if item.source is SourceType.RSS]) == 8
    assert errors[-1] == "feed Acme Research: boom"
    [(names, limit, max_ages)] = calls
    assert (names, limit) == (["Acme News"], 200)
    assert max_ages == dict.fromkeys("abc", timedelta(days=30))


def test_a_lab_failure_leaves_the_rest_of_the_collection(monkeypatch):
    def fetch(*args):
        raise RuntimeError("reader crashed")

    monkeypatch.setattr("ntech_builder.collect.fetch_feeds", fetch)
    items, errors, labs = collect(Config(feeds=[], sources=["hackernews"], labs=ACME))

    assert [item.title for item in items] == ["Hacker News story"]
    assert labs == []
    assert "labs: reader crashed" in errors

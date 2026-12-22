"""Tests for ntech_builder.collect."""

import pytest
from trend_radar.models import IntelItem, SourceType

from ntech_builder.collect import collect
from ntech_builder.config import Config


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
    cfg = Config()
    items, errors = collect(cfg)

    assert FakeTrendRadar.last_sources == [s for s in cfg.sources if s != "youtube"]
    assert [item.title for item in items if item.source is SourceType.HACKERNEWS]
    assert len([item for item in items if item.source is SourceType.RSS]) == len(cfg.feeds)
    assert errors == ["hackernews: boom", "youtube: 1/11 channels unavailable (X)", "feed Gone: boom"]
    assert FakeFeeds.calls == (cfg.feeds, cfg.limit_per_feed, cfg.rsshub_url)


def test_collect_feed_failure_becomes_error_string():
    FakeFeeds.failure = RuntimeError("reader crashed")
    items, errors = collect(Config(sources=["hackernews"]))

    assert [item.title for item in items] == ["Hacker News story"]
    assert errors == ["hackernews: boom", "feeds: reader crashed"]


def test_collect_without_feeds_skips_the_reader():
    FakeFeeds.failure = AssertionError("the feed reader must not be used without feeds")
    items, errors = collect(Config(feeds=[], sources=["hackernews"]))

    assert [item.title for item in items] == ["Hacker News story"]
    assert errors == ["hackernews: boom"]


def test_collect_fetches_youtube_from_configured_channels():
    cfg = Config(feeds=[])
    items, _errors = collect(cfg)
    assert FakeYouTube.channels_arg == cfg.youtube_channels
    assert [item.title for item in items if item.source is SourceType.YOUTUBE] == ["Fresh video"]


def test_collect_skips_youtube_when_not_a_source():
    cfg = Config(feeds=[], sources=["hackernews"])
    _items, errors = collect(cfg)
    assert FakeYouTube.channels_arg is None
    assert errors == ["hackernews: boom"]

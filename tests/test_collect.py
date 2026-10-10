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


class FakeRSS:
    feeds_arg = None
    fetch_args = None
    failure = None

    def __init__(self, feeds=None):
        FakeRSS.feeds_arg = feeds

    def fetch(self, limit, per_feed_limit=None, **kwargs):
        FakeRSS.fetch_args = (limit, per_feed_limit)
        if FakeRSS.failure:
            raise FakeRSS.failure
        items = []
        for index, name in enumerate(FakeRSS.feeds_arg):
            item = IntelItem(
                title=f"{name} headline",
                source=SourceType.RSS,
                url=f"https://feed.example/{index}",
                score=50,
                description=f"From {name}.",
            )
            item.extra["feed"] = name
            items.append(item)
        return items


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
    monkeypatch.setattr(collect_module, "RSSSource", FakeRSS)
    monkeypatch.setattr(collect_module, "fetch_youtube", FakeYouTube.fetch)
    FakeYouTube.channels_arg = None
    FakeRSS.feeds_arg = None
    FakeRSS.fetch_args = None
    FakeRSS.failure = None
    FakeTrendRadar.last_sources = None


def test_collect_fetches_trend_radar_and_feeds():
    cfg = Config()
    items, errors = collect(cfg)

    assert FakeTrendRadar.last_sources == [s for s in cfg.sources if s != "youtube"]
    assert [item.title for item in items if item.source is SourceType.HACKERNEWS]
    assert len([item for item in items if item.source is SourceType.RSS]) == len(cfg.feeds)
    assert errors == ["hackernews: boom", "youtube: 1/11 channels unavailable (X)"]
    assert FakeRSS.feeds_arg == {feed.name: feed.url for feed in cfg.feeds}
    assert FakeRSS.fetch_args == (len(cfg.feeds) * cfg.limit_per_feed, cfg.limit_per_feed)


def test_collect_sets_feed_lang_on_items():
    items, _errors = collect(Config())
    by_feed = {item.extra["feed"]: item.extra["lang"] for item in items if item.source is SourceType.RSS}
    assert by_feed["BleepingComputer"] == "en"
    assert by_feed["البوابة العربية للأخبار التقنية"] == "ar"


def test_collect_feed_failure_becomes_error_string():
    FakeRSS.failure = RuntimeError("all 18 feeds failed")
    items, errors = collect(Config(sources=["hackernews"]))

    assert [item.title for item in items] == ["Hacker News story"]
    assert len(errors) == 2
    assert "feeds: all 18 feeds failed" in errors[1]


def test_collect_without_feeds_skips_rss():
    FakeRSS.failure = AssertionError("RSSSource must not be used without feeds")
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

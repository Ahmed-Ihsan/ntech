"""Tests for ntech_builder.youtube."""

import urllib.error
from datetime import datetime

import pytest
from trend_radar.models import SourceType

from ntech_builder import youtube
from ntech_builder.config import YouTubeChannel
from ntech_builder.youtube import fetch_youtube, parse_channel_feed

FEED = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns:yt="http://www.youtube.com/xml/schemas/2015"
      xmlns:media="http://search.yahoo.com/mrss/"
      xmlns="http://www.w3.org/2005/Atom">
  <title>Fireship</title>
  <entry>
    <yt:videoId>abc123DEF45</yt:videoId>
    <title>New JS runtime in 100 seconds</title>
    <link rel="alternate" href="https://www.youtube.com/watch?v=abc123DEF45"/>
    <author><name>Fireship</name></author>
    <published>2026-10-08T15:00:00+00:00</published>
    <media:group>
      <media:description>A fast look at a new runtime.</media:description>
      <media:community><media:statistics views="120345"/></media:community>
    </media:group>
  </entry>
  <entry>
    <title>Untitled entry without link</title>
    <published>2026-10-01T15:00:00+00:00</published>
  </entry>
</feed>
"""


@pytest.fixture(autouse=True)
def no_retry_delay(monkeypatch):
    monkeypatch.setattr(youtube, "RETRY_DELAY", 0)


def _http_error(code: int) -> urllib.error.HTTPError:
    return urllib.error.HTTPError("https://www.youtube.com/feeds", code, "err", None, None)


def test_parse_channel_feed_keeps_publish_date_and_views():
    items = parse_channel_feed(FEED, "Fireship")
    assert len(items) == 1
    item = items[0]
    assert item.source is SourceType.YOUTUBE
    assert item.title == "New JS runtime in 100 seconds"
    assert item.url == "https://www.youtube.com/watch?v=abc123DEF45"
    assert item.description == "A fast look at a new runtime."
    assert item.score == 120345
    assert item.author == "Fireship"
    assert item.extra["feed"] == "Fireship"
    assert datetime.fromisoformat(item.extra["published"]) == datetime.fromisoformat(
        "2026-10-08T15:00:00+00:00"
    )


def test_parse_channel_feed_tolerates_garbage():
    assert parse_channel_feed("<not xml", "X") == []


def test_fetch_youtube_collects_all_channels():
    channels = [YouTubeChannel("Fireship", "UC" + "a" * 22), YouTubeChannel("Other", "UC" + "b" * 22)]
    items, errors = fetch_youtube(channels, fetch=lambda url: FEED)
    assert {item.extra["feed"] for item in items} == {"Fireship", "Other"}
    assert errors == []


def test_fetch_youtube_retries_once_then_succeeds():
    calls = []

    def flaky(url):
        calls.append(url)
        if len(calls) == 1:
            raise _http_error(404)
        return FEED

    items, errors = fetch_youtube([YouTubeChannel("Fireship", "UC" + "a" * 22)], fetch=flaky)
    assert len(calls) == 2
    assert len(items) == 1
    assert errors == []


def test_fetch_youtube_skips_unavailable_channels_with_one_summary_error():
    good = YouTubeChannel("Good", "UC" + "a" * 22)
    bad = YouTubeChannel("Bad", "UC" + "b" * 22)

    def fetch(url):
        if bad.id in url:
            raise _http_error(500)
        return FEED

    items, errors = fetch_youtube([good, bad], fetch=fetch)
    assert {item.extra["feed"] for item in items} == {"Good"}
    assert errors == ["youtube: 1/2 channels unavailable (Bad)"]

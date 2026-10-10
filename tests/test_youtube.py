"""Tests for ntech_builder.youtube."""

from datetime import UTC, datetime

import pytest
from trend_radar.models import SourceType
from yt_dlp.utils import DownloadError

from ntech_builder import youtube
from ntech_builder.config import YouTubeChannel
from ntech_builder.youtube import entries_to_items, fetch_youtube

PUBLISHED = datetime(2026, 10, 8, tzinfo=UTC)

CHANNEL_INFO = {
    "channel": "Fireship",
    "entries": [
        {
            "id": "abc123DEF45",
            "title": "New JS runtime in 100 seconds",
            "url": "https://www.youtube.com/watch?v=abc123DEF45",
            "timestamp": int(PUBLISHED.timestamp()),
            "view_count": 120345,
            "duration": 312,
        },
        {"id": "noDate00001", "title": "Video without a date", "view_count": None},
        {"id": "", "title": "Entry without id"},
        {"id": "noTitle0001", "title": ""},
    ],
}


@pytest.fixture(autouse=True)
def no_retry_delay(monkeypatch):
    monkeypatch.setattr(youtube, "RETRY_DELAY", 0)


def _channel(name: str, letter: str) -> YouTubeChannel:
    return YouTubeChannel(name, "UC" + letter * 22)


def test_entries_to_items_keeps_publish_date_and_views():
    items = entries_to_items(CHANNEL_INFO, "Fireship")
    assert [item.title for item in items] == ["New JS runtime in 100 seconds", "Video without a date"]
    video = items[0]
    assert video.source is SourceType.YOUTUBE
    assert video.url == "https://www.youtube.com/watch?v=abc123DEF45"
    assert video.score == 120345
    assert video.author == "Fireship"
    assert video.extra["feed"] == "Fireship"
    assert video.extra["duration"] == 312
    assert datetime.fromisoformat(video.extra["published"]) == PUBLISHED


def test_entries_without_date_or_views_get_safe_defaults():
    undated = entries_to_items(CHANNEL_INFO, "Fireship")[1]
    assert undated.url == "https://www.youtube.com/watch?v=noDate00001"
    assert undated.score == 0
    assert undated.extra["published"] == ""


def test_entries_to_items_tolerates_missing_entries():
    assert entries_to_items({}, "X") == []
    assert entries_to_items({"entries": None}, "X") == []


def test_fetch_youtube_requests_each_channel_videos_tab():
    urls = []

    def extract(url):
        urls.append(url)
        return CHANNEL_INFO

    channels = [_channel("Fireship", "a"), _channel("Other", "b")]
    items, errors = fetch_youtube(channels, extract=extract)
    assert sorted(urls) == sorted(
        f"https://www.youtube.com/channel/{channel.id}/videos" for channel in channels
    )
    assert {item.extra["feed"] for item in items} == {"Fireship", "Other"}
    assert errors == []


def test_fetch_youtube_retries_once_then_succeeds():
    calls = []

    def flaky(url):
        calls.append(url)
        if len(calls) == 1:
            raise DownloadError("Sign in to confirm you're not a bot")
        return CHANNEL_INFO

    items, errors = fetch_youtube([_channel("Fireship", "a")], extract=flaky)
    assert len(calls) == 2
    assert len(items) == 2
    assert errors == []


def test_fetch_youtube_skips_unavailable_channels_with_one_summary_error():
    good, bad = _channel("Good", "a"), _channel("Bad", "b")

    def extract(url):
        if bad.id in url:
            raise DownloadError("HTTP Error 429")
        return CHANNEL_INFO

    items, errors = fetch_youtube([good, bad], extract=extract)
    assert {item.extra["feed"] for item in items} == {"Good"}
    assert errors == ["youtube: 1/2 channels unavailable (Bad)"]

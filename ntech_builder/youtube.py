"""Fetch recent videos from YouTube channels with yt-dlp, keeping each video's publish date."""

import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

from trend_radar.models import IntelItem, SourceType
from yt_dlp import YoutubeDL
from yt_dlp.utils import DownloadError

from ntech_builder.config import YouTubeChannel

CHANNEL_URL = "https://www.youtube.com/channel/{}/videos"
VIDEOS_PER_CHANNEL = 10
RETRY_DELAY = 2.0
# YouTube intermittently refuses requests (rate limits, bot checks); one retry
# recovers most of them, and a channel that still fails is skipped.
ATTEMPTS = 2
WORKERS = 6

# Flat extraction reads the channel's videos tab in one request instead of one
# per video. approximate_date turns "2 days ago" into a timestamp, which is all
# the age filter needs; flat entries carry no description.
_YDL_OPTIONS = {
    "extract_flat": "in_playlist",
    "playlistend": VIDEOS_PER_CHANNEL,
    "skip_download": True,
    "quiet": True,
    "no_warnings": True,
    "extractor_args": {"youtubetab": {"approximate_date": [""]}},
}


def _extract(url: str) -> dict:
    with YoutubeDL(_YDL_OPTIONS) as ydl:
        return ydl.extract_info(url, download=False) or {}


def entries_to_items(info: dict, channel: str) -> list[IntelItem]:
    items: list[IntelItem] = []
    for entry in info.get("entries") or []:
        video_id = str(entry.get("id") or "")
        title = str(entry.get("title") or "").strip()
        if not video_id or not title:
            continue
        timestamp = entry.get("timestamp")
        published = datetime.fromtimestamp(timestamp, UTC).isoformat() if timestamp else ""
        items.append(
            IntelItem(
                title=title,
                source=SourceType.YOUTUBE,
                url=entry.get("url") or f"https://www.youtube.com/watch?v={video_id}",
                score=int(entry.get("view_count") or 0),
                author=channel,
                tags=[channel],
                extra={
                    "feed": channel,
                    "published": published,
                    "duration": entry.get("duration"),
                },
            )
        )
    return items


def _fetch_channel(channel: YouTubeChannel, extract: Callable[[str], dict]) -> list[IntelItem] | None:
    url = CHANNEL_URL.format(channel.id)
    for attempt in range(ATTEMPTS):
        try:
            return entries_to_items(extract(url), channel.name)
        except (DownloadError, OSError):
            if attempt + 1 < ATTEMPTS:
                time.sleep(RETRY_DELAY)
    return None


def fetch_youtube(
    channels: list[YouTubeChannel], extract: Callable[[str], dict] = _extract
) -> tuple[list[IntelItem], list[str]]:
    """Videos from every channel; unavailable channels become one summary error."""
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        results = list(pool.map(lambda channel: _fetch_channel(channel, extract), channels))
    items: list[IntelItem] = []
    failed: list[str] = []
    for channel, result in zip(channels, results, strict=True):
        if result is None:
            failed.append(channel.name)
        else:
            items.extend(result)
    errors = []
    if failed:
        errors.append(
            f"youtube: {len(failed)}/{len(channels)} channels unavailable ({', '.join(failed)})"
        )
    return items, errors

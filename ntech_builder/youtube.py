"""Fetch recent videos from YouTube channel feeds, keeping each video's publish date."""

import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

from trend_radar.models import IntelItem, SourceType

from ntech_builder.config import YouTubeChannel

FEED_URL = "https://www.youtube.com/feeds/videos.xml?channel_id={}"
TIMEOUT_SECONDS = 15
RETRY_DELAY = 2.0
# YouTube's feed endpoint returns transient 404/500 for valid channels; one
# retry recovers most of them, and a channel that still fails is skipped.
ATTEMPTS = 2
WORKERS = 6

_ATOM = "{http://www.w3.org/2005/Atom}"
_MEDIA = "{http://search.yahoo.com/mrss/}"


def _get(url: str) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (ntech-builder)"})
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        return response.read().decode("utf-8", errors="replace")


def parse_channel_feed(text: str, channel: str) -> list[IntelItem]:
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return []
    items: list[IntelItem] = []
    for entry in root.findall(f"{_ATOM}entry"):
        title = (entry.findtext(f"{_ATOM}title") or "").strip()
        link = entry.find(f"{_ATOM}link")
        url = (link.get("href") or "").strip() if link is not None else ""
        if not title or not url:
            continue
        group = entry.find(f"{_MEDIA}group")
        stats = group.find(f"{_MEDIA}community/{_MEDIA}statistics") if group is not None else None
        views = stats.get("views", "0") if stats is not None else "0"
        description = group.findtext(f"{_MEDIA}description") if group is not None else ""
        items.append(
            IntelItem(
                title=title,
                source=SourceType.YOUTUBE,
                url=url,
                description=(description or "").strip()[:300],
                score=int(views) if views.isdigit() else 0,
                author=(entry.findtext(f"{_ATOM}author/{_ATOM}name") or "").strip(),
                tags=[channel],
                extra={
                    "feed": channel,
                    "published": (entry.findtext(f"{_ATOM}published") or "").strip(),
                },
            )
        )
    return items


def _fetch_channel(channel: YouTubeChannel, fetch: Callable[[str], str]) -> list[IntelItem] | None:
    url = FEED_URL.format(channel.id)
    for attempt in range(ATTEMPTS):
        try:
            return parse_channel_feed(fetch(url), channel.name)
        except (urllib.error.URLError, TimeoutError, OSError):
            if attempt + 1 < ATTEMPTS:
                time.sleep(RETRY_DELAY)
    return None


def fetch_youtube(
    channels: list[YouTubeChannel], fetch: Callable[[str], str] = _get
) -> tuple[list[IntelItem], list[str]]:
    """Videos from every channel; unavailable channels become one summary error."""
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        results = list(pool.map(lambda channel: _fetch_channel(channel, fetch), channels))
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

"""Read the magazine's own RSS and Atom feeds, keeping each entry's picture and date.

Feeds are read here rather than by Trend Radar, whose reader cuts markup after 300
characters and ignores media elements, leaving stories without summaries or images.
"""

import html
import re
import urllib.request
import xml.etree.ElementTree as ET
import zlib
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin, urlparse

from trend_radar.models import IntelItem, SourceType

from ntech_builder.config import Feed
from ntech_builder.curate import clean_summary

RSSHUB_PREFIX = "rsshub:"
SUMMARY_LIMIT = 300
TIMEOUT_SECONDS = 45
MAX_BYTES = 8_000_000
WORKERS = 8
_USER_AGENT = "Mozilla/5.0 (compatible; feed reader)"
_IMG_TAG_RE = re.compile(r"<img\b[^>]*>", re.IGNORECASE)
_SRC_RE = re.compile(r"""\bsrc\s*=\s*["']([^"']+)["']""", re.IGNORECASE)
# One-pixel images are trackers, not pictures.
_TRACKER_RE = re.compile(r"""\b(?:width|height)\s*=\s*["']?[01]["'\s/>]""", re.IGNORECASE)
_IMAGE_PATH_RE = re.compile(r"\.(?:jpe?g|png|webp|gif|avif)$", re.IGNORECASE)

# "Read more" links and WordPress's "The post X appeared first on Y" are not part of a story.
_BOILERPLATE_RE = re.compile(
    r"<a\b[^>]*>\s*(?:أكمل القراءة|اقرأ المزيد|Read more|Continue reading)[^<]*</a>"
    r"|\[(?:…|\.\.\.|&hellip;|&#8230;)\]"
    r"|(?:<p>\s*)?\bThe post\b(?:(?!</p>).)*?\bappeared first on\b.*",
    re.IGNORECASE | re.DOTALL,
)

Download = Callable[[str], bytes]


def _download(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        return response.read(MAX_BYTES)


def decompress(data: bytes) -> bytes:
    """Some CDNs send gzip whether or not it was asked for."""
    if not data.startswith(b"\x1f\x8b"):
        return data
    # Streaming inflate also copes with a body cut off at the size limit.
    return zlib.decompressobj(wbits=31).decompress(data, MAX_BYTES)


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _date(text: str) -> datetime | None:
    try:
        parsed = (
            parsedate_to_datetime(text)
            if "," in text
            else datetime.fromisoformat(text)
        )
    except (ValueError, TypeError, OverflowError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _link(entry: ET.Element) -> str:
    fallback = ""
    for child in entry:
        if _local(child.tag) != "link":
            continue
        href = (child.get("href") or child.text or "").strip()
        if child.get("rel", "alternate") == "alternate" and href:
            return href
        fallback = fallback or href
    return fallback


def _media_image(entry: ET.Element) -> str:
    # media:group nests the picture one level down, hence the full walk.
    for child in entry.iter():
        name, url = _local(child.tag), child.get("url") or ""
        kind = f"{child.get('type', '')} {child.get('medium', '')}"
        if not url:
            continue
        if name == "thumbnail":
            return url
        if name in ("content", "enclosure") and (
            "image" in kind or _IMAGE_PATH_RE.search(urlparse(url).path)
        ):
            return url
    return ""


def _inline_image(markup: str) -> str:
    for tag in _IMG_TAG_RE.findall(markup):
        source = _SRC_RE.search(tag)
        if source and not _TRACKER_RE.search(tag):
            return html.unescape(source.group(1))
    return ""


def _entry(element: ET.Element) -> dict:
    fields: dict[str, str] = {}
    for child in element:
        name = _local(child.tag)
        text = "".join(child.itertext()).strip()
        if text and name not in fields:
            fields[name] = text
    bodies = [fields.get(key, "") for key in ("description", "summary", "encoded", "content")]
    cleaned = [clean_summary(_BOILERPLATE_RE.sub("", body), SUMMARY_LIMIT) for body in bodies]
    # The feed's own excerpt reads better than the article's opening, when it has one.
    summary = next((text for text in cleaned[:2] if len(text) >= 80), max(cleaned, key=len))
    dates = (_date(fields[key]) for key in ("pubDate", "published", "date", "updated")
             if key in fields)
    return {
        "title": " ".join(html.unescape(fields.get("title", "")).split()),
        "link": _link(element),
        "summary": summary,
        "published": next((date for date in dates if date), None),
        "image": _media_image(element) or _inline_image(" ".join(bodies)),
    }


def _read(
    feed: Feed, limit: int, rsshub_url: str, oldest: datetime, download: Download
) -> list[IntelItem]:
    url = feed.url
    if url.startswith(RSSHUB_PREFIX):
        url = rsshub_url.rstrip("/") + url.removeprefix(RSSHUB_PREFIX)
    root = ET.fromstring(decompress(download(url)).lstrip())
    elements = [node for node in root.iter() if _local(node.tag) in ("item", "entry")]
    if not elements:
        raise ValueError("no entries")

    hub = urlparse(rsshub_url).netloc
    entries = []
    for element in elements:
        entry = _entry(element)
        link = urljoin(url, entry["link"])
        parsed = urlparse(link)
        # A link back to the local RSSHub instance would be dead for every reader.
        if not entry["title"] or parsed.scheme not in ("http", "https") or parsed.netloc == hub:
            continue
        if entry["published"] and entry["published"] < oldest:
            continue
        entry["link"] = link
        entries.append(entry)
    entries.sort(key=lambda entry: entry["published"] or oldest, reverse=True)

    items = []
    for rank, entry in enumerate(entries[:limit]):
        image = urljoin(entry["link"], entry["image"]) if entry["image"] else ""
        item = IntelItem(
            title=entry["title"],
            source=SourceType.RSS,
            url=entry["link"],
            description=entry["summary"],
            score=0,
            tags=[feed.name],
        )
        item.extra.update(
            feed=feed.name,
            lang=feed.lang,
            tier=feed.tier,
            rank=rank,
            image=image if image.startswith("https://") else "",
            published=entry["published"].isoformat() if entry["published"] else "",
        )
        items.append(item)
    return items


def fetch_feeds(
    feeds: list[Feed],
    limit: int,
    rsshub_url: str,
    now: datetime,
    max_ages: dict[str, timedelta],
    download: Download = _download,
) -> tuple[list[IntelItem], list[str]]:
    """Recent entries of every feed, newest first; a broken feed only yields an error."""

    def read(feed: Feed) -> tuple[list[IntelItem], str]:
        try:
            return _read(feed, limit, rsshub_url, now - max_ages[feed.tier], download), ""
        except Exception as exc:  # noqa: BLE001 — network and markup failures are arbitrary
            return [], f"feed {feed.name}: {exc}"

    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        results = list(pool.map(read, feeds))
    items = [item for found, _error in results for item in found]
    return items, [error for _found, error in results if error]

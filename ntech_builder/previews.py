"""Give chosen stories a picture and a summary from their page's link-preview tags.

Community links carry neither and many feeds send no picture, while a page's Open
Graph tags hold what its publisher wants shown next to a link to it.
"""

import html
import ipaddress
import json
import re
import socket
import struct
import urllib.error
import urllib.request
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote, urljoin, urlparse, urlsplit, urlunsplit

from trend_radar.models import IntelItem, SourceType

from ntech_builder.curate import clean_summary, extract_image
from ntech_builder.feeds import decompress

PAGE_BYTES = 600_000
# Enough to reach the size header of a JPEG that carries a large EXIF block.
PROBE_BYTES = 262_144
TIMEOUT_SECONDS = 10
WORKERS = 10
# Narrower than this looks soft in a story card; squarer or wider than this crops badly.
MIN_WIDTH = 600
RATIO = (1.2, 2.6)
MIN_DESCRIPTION = 50
SUMMARY_LIMIT = 300
_USER_AGENT = "Mozilla/5.0 (compatible; feed reader)"
_META_RE = re.compile(r"<meta\b[^>]*>", re.IGNORECASE)
_ATTR_RE = re.compile(r"""\b(property|name|content)\s*=\s*(?:"([^"]*)"|'([^']*)')""", re.IGNORECASE)
_IMAGE_KEYS = ("og:image", "og:image:url", "twitter:image", "twitter:image:src")
_DESCRIPTION_KEYS = ("og:description", "twitter:description", "description")
# A site's own badge or fallback card says nothing about the story.
_GENERIC_IMAGE_RE = re.compile(
    r"(?:^|[/_.-])(?:logo|default|placeholder|avatar|icon|preview_image)(?=[/_.-]|$)",
    re.IGNORECASE,
)
# GitHub draws these from the repository name; they are not pictures of anything.
_AUTO_CARD_HOST = "opengraph.githubassets.com"
_REPO_BOILERPLATE_RE = re.compile(
    r"\s*Contribute to \S+ development by creating an account on GitHub\.?"
)
_COMMENT_COUNT_RE = re.compile(r"^\d+ comments?$", re.IGNORECASE)

Fetch = Callable[[str, int], bytes]


def is_public_url(url: str) -> bool:
    """Story links come from strangers, so nothing on this machine or network is fetched."""
    parts = urlparse(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return False
    try:
        found = socket.getaddrinfo(parts.hostname, parts.port or 443, proto=socket.IPPROTO_TCP)
        return all(ipaddress.ip_address(entry[4][0]).is_global for entry in found)
    except (OSError, ValueError):
        return False


def ascii_url(url: str) -> str:
    """Links often carry Arabic words, which HTTP can only send percent-encoded."""
    parts = urlsplit(url)
    host = parts.netloc
    if not host.isascii() and parts.hostname:
        host = parts.hostname.encode("idna").decode()
        host += f":{parts.port}" if parts.port else ""
    safe = "%/:@!$&'()*+,;=-._~"
    return urlunsplit(
        (parts.scheme, host, quote(parts.path, safe=safe), quote(parts.query, safe=safe + "?"), "")
    )


class _PublicRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not is_public_url(newurl):
            raise OSError("redirect to a non-public address")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(url: str, limit: int) -> bytes:
    if not is_public_url(url):
        raise OSError("not a public web address")
    opener = urllib.request.build_opener(_PublicRedirects)
    request = urllib.request.Request(ascii_url(url), headers={"User-Agent": _USER_AGENT})
    with opener.open(request, timeout=TIMEOUT_SECONDS) as response:
        return decompress(response.read(limit))


def _jpeg_size(data: bytes) -> tuple[int, int] | None:
    position = 2
    while position + 9 <= len(data):
        marker = data[position + 1]
        if data[position] != 0xFF or marker == 0xFF:
            position += 1
        elif 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            height, width = struct.unpack(">HH", data[position + 5 : position + 9])
            return width, height
        elif marker in (0x01, 0xD8) or 0xD0 <= marker <= 0xD7:
            position += 2
        else:
            position += 2 + int.from_bytes(data[position + 2 : position + 4], "big")
    return None


def _webp_size(data: bytes) -> tuple[int, int] | None:
    kind = data[12:16]
    if kind == b"VP8X" and len(data) >= 30:
        width = 1 + int.from_bytes(data[24:27], "little")
        return width, 1 + int.from_bytes(data[27:30], "little")
    if kind == b"VP8 " and len(data) >= 30:
        width, height = struct.unpack("<HH", data[26:30])
        return width & 0x3FFF, height & 0x3FFF
    if kind == b"VP8L" and len(data) >= 25:
        bits = int.from_bytes(data[21:25], "little")
        return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
    return None


def image_size(data: bytes) -> tuple[int, int] | None:
    """(width, height) from the first bytes of a PNG, JPEG, GIF or WebP file."""
    if data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) >= 24:
        return struct.unpack(">II", data[16:24])
    if data[:6] in (b"GIF87a", b"GIF89a") and len(data) >= 10:
        return struct.unpack("<HH", data[6:10])
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return _webp_size(data)
    if data.startswith(b"\xff\xd8"):
        return _jpeg_size(data)
    return None


def _measure(url: str, fetch: Fetch) -> dict | None:
    """The picture with its width (0 when unknown), or None when it should not be used."""
    parts = urlparse(url)
    if parts.scheme != "https" or parts.hostname == _AUTO_CARD_HOST:
        return None
    if _GENERIC_IMAGE_RE.search(parts.path):
        return None
    try:
        size = image_size(fetch(url, PROBE_BYTES))
    except urllib.error.HTTPError as exc:
        if exc.code in (404, 410):
            return None
        size = None  # a browser may still load what refuses this client
    except OSError:
        size = None
    if size is None:
        return {"image": url, "width": 0}
    width, height = size
    if width < MIN_WIDTH or not height or not RATIO[0] <= width / height <= RATIO[1]:
        return None
    return {"image": url, "width": width}


def _meta_tags(document: bytes) -> dict[str, str]:
    found: dict[str, str] = {}
    for tag in _META_RE.findall(document.decode("utf-8", errors="replace")):
        attrs = {m[0].lower(): m[1] or m[2] for m in _ATTR_RE.findall(tag)}
        key = (attrs.get("property") or attrs.get("name") or "").lower()
        if key and attrs.get("content"):
            found.setdefault(key, html.unescape(attrs["content"]))
    return found


def _first(tags: dict[str, str], keys: tuple[str, ...]) -> str:
    return next((tags[key].strip() for key in keys if tags.get(key, "").strip()), "")


def _description(tags: dict[str, str]) -> str:
    text = clean_summary(_REPO_BOILERPLATE_RE.sub("", _first(tags, _DESCRIPTION_KEYS)), SUMMARY_LIMIT)
    if len(text) < MIN_DESCRIPTION or _COMMENT_COUNT_RE.match(text):
        return ""
    return text


def _preview(item: IntelItem, fetch: Fetch) -> tuple[dict, bool]:
    """What the story can show, and whether every page it needed could be read."""
    picture = _measure(extract_image(item), fetch)
    has_summary = bool(clean_summary(item.description))
    description, complete = "", True
    if picture is None or not has_summary:
        try:
            tags = _meta_tags(fetch(item.url, PAGE_BYTES))
        except (OSError, ValueError):
            tags, complete = {}, False
        declared = _first(tags, _IMAGE_KEYS)
        if picture is None and declared:
            picture = _measure(urljoin(item.url, declared), fetch)
        if not has_summary:
            description = _description(tags)
    record = picture or {"image": "", "width": 0}
    return {**record, "description": description}, complete


def _load(path: Path) -> dict[str, dict]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def enrich(
    items: list[IntelItem],
    cache_path: Path,
    keep: Callable[[str], bool] = lambda url: True,
    fetch: Fetch | None = None,
) -> int:
    """Fill in pictures and summaries in place; returns how many stories gained one."""
    fetch = fetch or download
    cache = _load(cache_path)
    # Video thumbnails and durations are already complete.
    stories = [item for item in items if item.source is not SourceType.YOUTUBE]
    missing = [item for item in stories if item.url not in cache]
    def read(item: IntelItem) -> tuple[dict, bool]:
        try:
            return _preview(item, fetch)
        except Exception:  # noqa: BLE001 — strangers' pages fail in arbitrary ways
            return {"image": "", "width": 0, "description": ""}, False

    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        found = list(pool.map(read, missing))

    records = dict(cache)
    for item, (record, complete) in zip(missing, found, strict=True):
        records[item.url] = record
        if complete:
            cache[item.url] = record

    uses = Counter(records[item.url]["image"] for item in stories)
    gained = 0
    for item in stories:
        record = records[item.url]
        # A picture that two stories share is the site's card, not either story's.
        image = record["image"] if uses[record["image"]] == 1 else ""
        had_picture = bool(extract_image(item))
        item.extra["image"] = image
        item.extra["image_width"] = record["width"] if image else 0
        summary = record["description"] if not clean_summary(item.description) else ""
        if summary:
            item.description = summary
            item.extra["preview_summary"] = True
        gained += bool(summary or (image and not had_picture))

    cache_path.parent.mkdir(parents=True, exist_ok=True)
    kept = {url: record for url, record in cache.items() if keep(url)}
    cache_path.write_text(json.dumps(kept, ensure_ascii=False), encoding="utf-8")
    return gained

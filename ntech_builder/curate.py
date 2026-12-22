"""Curate fetched items: filter, deduplicate, score and classify into sections."""

import html
import re
from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlparse

from trend_radar.dedup import DedupEngine
from trend_radar.models import IntelItem, SourceType
from trend_radar.normalization import enrich_with_normalized

from ntech_builder.config import Config
from ntech_builder.history import History
from ntech_builder.keywords import SECTION_KEYWORDS, SECTION_PHRASES
from ntech_builder.models import SECTIONS

_TOKEN_RE = re.compile(r"[a-z0-9+#.-]+")
_TAG_RE = re.compile(r"<[^>]+>")
_OPEN_TAG_RE = re.compile(r"<[a-zA-Z/!][^>]*$")
_IMG_RE = re.compile(r"""<img\b[^>]*?\bsrc\s*=\s*["']([^"']+)["']""", re.IGNORECASE)
_DROP_KEYS = ("bad_url", "blocked", "spam", "duplicate", "low_score", "too_old", "off_topic")


def clean_summary(text: str, limit: int = 220) -> str:
    # Feeds send HTML (sometimes entity-escaped) and some cut it mid-tag, so a
    # dangling "<a href=..." with no closing ">" must go too.
    unescaped = html.unescape(text or "")
    stripped = _OPEN_TAG_RE.sub(" ", _TAG_RE.sub(" ", unescaped))
    collapsed = " ".join(stripped.split())
    if len(collapsed) <= limit:
        return collapsed
    head = collapsed[:limit]
    if " " in head:
        head = head[: head.rindex(" ")]
    return head.rstrip() + "…"


def is_arabic(text: str) -> bool:
    letters = [char for char in text if char.isalpha()]
    if not letters:
        return False
    arabic = sum(1 for char in letters if "\u0600" <= char <= "\u06ff")
    return arabic * 2 > len(letters)


def _keyword_hits(keywords: set[str], tokens: set[str]) -> int:
    return sum(
        1
        for keyword in keywords
        if keyword in tokens or keyword + "s" in tokens or keyword + "es" in tokens
    )


def _phrase_hits(phrases: list[str], english_text: str, raw_text: str) -> int:
    return sum(
        1 for phrase in phrases if phrase in (english_text if phrase.isascii() else raw_text)
    )


def assign_section(item: IntelItem) -> str:
    if item.extra.get("lang") == "ar":
        return "arabic"
    original_title = str(item.extra.get("original_title") or item.title)
    original_description = str(item.extra.get("original_description") or item.description)
    english_text = " ".join(
        f"{original_title} {original_description} {' '.join(item.tags)}".split()
    ).lower()
    tokens = set(_TOKEN_RE.findall(english_text))
    raw_text = " ".join(
        f"{item.title} {item.description} {original_title} {original_description}".split()
    )
    best_slug, best_count = "misc", 0
    for topic, slug, _name in SECTIONS:
        if topic is None:
            continue
        count = _keyword_hits(SECTION_KEYWORDS.get(topic, set()), tokens)
        count += _phrase_hits(SECTION_PHRASES.get(topic, []), english_text, raw_text)
        if count > best_count:
            best_slug, best_count = slug, count
    return best_slug


def _http_url(url: str) -> bool:
    parsed = urlparse(url)
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def _blocked_word(item: IntelItem, words: list[str]) -> bool:
    texts = [item.title, item.description]
    for key in ("original_title", "original_description"):
        value = item.extra.get(key)
        if value:
            texts.append(str(value))
    for word in words:
        pattern = re.compile(rf"(?<!\w){re.escape(word)}(?!\w)", re.IGNORECASE)
        if any(pattern.search(text) for text in texts if text):
            return True
    return False


def _blocked_domain(url: str, domains: list[str]) -> bool:
    host = urlparse(url).hostname
    if not host:
        return False
    host = host.lower()
    return any(host == domain or host.endswith(f".{domain}") for domain in domains)


def _compile(patterns: list[str]) -> list[re.Pattern]:
    return [re.compile(pattern, re.IGNORECASE) for pattern in patterns]


def _repo_name(item: IntelItem) -> str:
    title = str(item.extra.get("original_title") or item.title)
    if "/" in title:
        return title.split("/", 1)[1]
    return urlparse(item.url).path


def _is_spam(item: IntelItem, generic: list[re.Pattern], repo_names: list[re.Pattern]) -> bool:
    texts = [item.title, item.description, item.url]
    for key in ("original_title", "original_description"):
        value = item.extra.get(key)
        if value:
            texts.append(str(value))
    if any(pattern.search(text) for pattern in generic for text in texts if text):
        return True
    if item.source is SourceType.GITHUB:
        return any(pattern.search(_repo_name(item)) for pattern in repo_names)
    return False


def is_unwanted(item: IntelItem, cfg: Config) -> bool:
    """The safety filters alone, for listings that are not bound by score or topic."""
    return (
        not _http_url(item.url)
        or _blocked_word(item, cfg.block_words)
        or _blocked_domain(item.url, cfg.block_domains)
        or _is_spam(item, _compile(cfg.spam_patterns), _compile(cfg.github_repo_spam))
    )


def _published(item: IntelItem) -> datetime | None:
    """The source's own publish date; first sighting would make old entries look new."""
    if item.source not in (SourceType.YOUTUBE, SourceType.RSS):
        return None
    try:
        published = datetime.fromisoformat(str(item.extra.get("published") or ""))
    except ValueError:
        return None
    return published if published.tzinfo is not None else None


# Feeds carry no engagement signal, so their rank comes from how much the outlet is
# trusted, decaying down its own list so that no outlet's backlog outranks the rest.
FEED_BASE_SCORE = 50.0
TIER_WEIGHTS = {"a": 1.5, "b": 1.0, "c": 0.6}
RANK_DECAY = 0.1
# Research and security teams publish weekly, so their entries stay eligible longer,
# but anything past the normal window gives way to today's news.
PRIMARY_MAX_AGE_HOURS = 168
STALE_FACTOR = 0.6


def max_age_for(tier: str | None, cfg: Config) -> timedelta:
    hours = cfg.max_age_hours
    if tier == "a":
        hours = max(hours, PRIMARY_MAX_AGE_HOURS)
    return timedelta(hours=hours)


def _editorial_scores(items: list[IntelItem], cfg: Config, now: datetime) -> None:
    groups: dict[str, list[IntelItem]] = {}
    for item in items:
        if item.extra.get("tier") in TIER_WEIGHTS:
            score = FEED_BASE_SCORE * TIER_WEIGHTS[item.extra["tier"]]
            score *= max(0.0, 1 - RANK_DECAY * item.extra.get("rank", 0))
            score *= cfg.source_weights.get(item.source.value, 1.0)
            published = _published(item)
            if published and now - published > timedelta(hours=cfg.max_age_hours):
                score *= STALE_FACTOR
            item.extra["editorial_score"] = round(min(score, 100.0), 1)
            continue
        groups.setdefault(item.source.value, []).append(item)
    for source, group in groups.items():
        weight = cfg.source_weights.get(source, 1.0)
        if len(group) == 1:
            group[0].extra["editorial_score"] = round(100.0 * weight, 1)
            continue
        ordered = sorted(group, key=lambda it: it.extra.get("normalized_score", 0))
        total = len(ordered)
        index = 0
        while index < total:
            last = index
            value = ordered[index].extra.get("normalized_score", 0)
            while last + 1 < total and ordered[last + 1].extra.get("normalized_score", 0) == value:
                last += 1
            percentile = ((index + last) / 2) / (total - 1) * 100
            for position in range(index, last + 1):
                ordered[position].extra["editorial_score"] = round(percentile * weight, 1)
            index = last + 1


def curate(
    items: list[IntelItem],
    cfg: Config,
    history: History,
    now: datetime,
) -> tuple[list[IntelItem], dict[str, int]]:
    drops = dict.fromkeys(_DROP_KEYS, 0)
    generic_spam = _compile(cfg.spam_patterns)
    repo_spam = _compile(cfg.github_repo_spam)

    kept: list[IntelItem] = []
    for item in items:
        if not _http_url(item.url):
            drops["bad_url"] += 1
        elif _blocked_word(item, cfg.block_words) or _blocked_domain(item.url, cfg.block_domains):
            drops["blocked"] += 1
        elif _is_spam(item, generic_spam, repo_spam):
            drops["spam"] += 1
        else:
            kept.append(item)

    unique, _groups = DedupEngine().deduplicate(kept)
    drops["duplicate"] += len(kept) - len(unique)

    # Age goes before scoring: scores are percentiles within a source, so old
    # items with years of accumulated views would push fresh ones below min_score.
    fresh: list[IntelItem] = []
    for item in unique:
        max_age = max_age_for(item.extra.get("tier"), cfg)
        if now - (_published(item) or history.first_seen(item.url) or now) > max_age:
            drops["too_old"] += 1
        else:
            fresh.append(item)

    enrich_with_normalized(fresh)
    _editorial_scores(fresh, cfg, now)

    survivors: list[IntelItem] = []
    for item in fresh:
        if item.extra["editorial_score"] < cfg.min_score:
            drops["low_score"] += 1
            continue
        section = assign_section(item)
        if section == "misc" and item.source.value in cfg.require_topic:
            drops["off_topic"] += 1
            continue
        item.extra["section"] = section
        survivors.append(item)

    survivors.sort(key=lambda it: it.extra["editorial_score"], reverse=True)
    return survivors, drops


def fresh_videos(items: list[IntelItem], cfg: Config, now: datetime) -> list[IntelItem]:
    """Every safe YouTube video published within max_age_hours, newest first.

    The video tab is not bound by the issue's score, topic or size limits, so
    only the safety filters and the age filter apply here.
    """
    generic_spam = _compile(cfg.spam_patterns)
    repo_spam = _compile(cfg.github_repo_spam)
    max_age = timedelta(hours=cfg.max_age_hours)
    seen: set[str] = set()
    picked: list[tuple[datetime, IntelItem]] = []
    for item in items:
        if item.source is not SourceType.YOUTUBE or item.url in seen:
            continue
        if not _http_url(item.url) or _is_spam(item, generic_spam, repo_spam):
            continue
        if _blocked_word(item, cfg.block_words) or _blocked_domain(item.url, cfg.block_domains):
            continue
        published = _published(item)
        if published is None or now - published > max_age:
            continue
        seen.add(item.url)
        picked.append((published, item))
    picked.sort(key=lambda entry: entry[0], reverse=True)
    return [item for _published_at, item in picked]


def _cap_key(item: IntelItem) -> str:
    # Curated feeds all arrive as the single "rss" source; each feed is its own
    # outlet, so the share cap counts them separately.
    if item.source is SourceType.RSS:
        return f"rss:{item.extra.get('feed', '')}"
    return item.source.value


def select(items: list[IntelItem], cfg: Config) -> list[IntelItem]:
    """Best-first pick within the issue size, per-source share and per-section caps."""
    # Sources without an engagement signal score every item the same; ranking
    # ties by position within the source takes each feed's first story before
    # any feed's second, instead of letting whichever feed came first fill the issue.
    position: dict[int, int] = {}
    seen: dict[str, int] = {}
    for item in items:
        key = _cap_key(item)
        position[id(item)] = seen.get(key, 0)
        seen[key] = position[id(item)] + 1
    ordered = sorted(items, key=lambda it: (-it.extra["editorial_score"], position[id(it)]))

    per_source_limit = max(1, int(cfg.max_stories * cfg.max_source_share))
    per_source: dict[str, int] = {}
    per_section: dict[str, int] = {}
    picked: list[IntelItem] = []
    for item in ordered:
        if len(picked) == cfg.max_stories:
            break
        source = _cap_key(item)
        section = item.extra["section"]
        if per_source.get(source, 0) >= per_source_limit:
            continue
        if per_section.get(section, 0) >= cfg.max_per_section:
            continue
        per_source[source] = per_source.get(source, 0) + 1
        per_section[section] = per_section.get(section, 0) + 1
        picked.append(item)
    return picked


def extract_image(item: IntelItem) -> str:
    """Best available picture for a story, or "" to fall back to the placeholder."""
    # The feed reader and the link previews decide this, including "no picture".
    if "image" in item.extra:
        return item.extra["image"]
    parsed = urlparse(item.url)
    if item.source is SourceType.YOUTUBE:
        video = parse_qs(parsed.query).get("v", [""])[0]
        if re.fullmatch(r"[A-Za-z0-9_-]{6,20}", video):
            return f"https://i.ytimg.com/vi/{video}/hqdefault.jpg"
    if item.source is SourceType.GITHUB and parsed.hostname == "github.com":
        parts = [part for part in parsed.path.split("/") if part]
        if len(parts) >= 2:
            return f"https://opengraph.githubassets.com/1/{parts[0]}/{parts[1]}"
    for text in (item.extra.get("original_description"), item.description):
        match = _IMG_RE.search(html.unescape(str(text or "")))
        if match and match.group(1).startswith("https://"):
            return match.group(1)
    return ""

"""Configuration loading for the NTech builder."""

import re
from dataclasses import dataclass, field, replace
from pathlib import Path
from urllib.parse import urlparse
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml


class ConfigError(ValueError):
    pass


@dataclass
class Feed:
    """An RSS feed owned by NTech, as opposed to Trend Radar's source list."""

    name: str
    url: str
    lang: str = "en"
    # a: primary or specialist reporting; b: general tech press; c: high volume.
    tier: str = "b"


@dataclass
class LabFeed(Feed):
    """A company's own channel; its kind is declared because a title cannot be trusted."""

    kind: str = "news"


@dataclass
class Company:
    name: str
    slug: str
    feeds: list[LabFeed]


@dataclass
class YouTubeChannel:
    name: str
    id: str


_CHANNEL_ID_RE = re.compile(r"UC[A-Za-z0-9_-]{22}")
_SLUG_RE = re.compile(r"[a-z0-9-]+")
_KINDS = ("news", "research", "engineering")

_DEFAULT_SOURCES = [
    "github",
    "hackernews",
    "arxiv",
    "devto",
    "lobsters",
    "youtube",
]

# RSS feeds owned by NTech; they replace Trend Radar's built-in RSS list.
_DEFAULT_FEEDS = [
    Feed(name="The Batch", url="rsshub:/deeplearning/the-batch", tier="a"),
    Feed(name="Simon Willison", url="https://simonwillison.net/atom/everything/", tier="a"),
    Feed(name="Hugging Face Papers", url="rsshub:/huggingface/daily-papers"),
    Feed(name="Project Zero", url="https://projectzero.google/feed.xml", tier="a"),
    Feed(name="The Record", url="https://therecord.media/feed", tier="a"),
    Feed(name="Krebs on Security", url="https://krebsonsecurity.com/feed/", tier="a"),
    Feed(name="BleepingComputer", url="https://www.bleepingcomputer.com/feed/", tier="a"),
    Feed(name="The Hacker News", url="https://feeds.feedburner.com/TheHackersNews"),
    Feed(name="SANS Internet Storm Center", url="https://isc.sans.edu/rssfeed_full.xml"),
    Feed(name="Schneier on Security", url="https://www.schneier.com/feed/atom/"),
    Feed(name="AWS Security", url="https://aws.amazon.com/blogs/security/feed/"),
    Feed(name="Netflix TechBlog", url="https://netflixtechblog.com/feed", tier="a"),
    Feed(name="Meta Engineering", url="https://engineering.fb.com/feed/", tier="a"),
    Feed(name="The Cloudflare Blog", url="https://blog.cloudflare.com/rss/", tier="a"),
    Feed(name="LWN", url="https://lwn.net/headlines/rss", tier="a"),
    Feed(name="The GitHub Blog", url="https://github.blog/feed/"),
    Feed(name="AWS News Blog", url="https://aws.amazon.com/blogs/aws/feed/"),
    Feed(name="InfoQ", url="https://www.infoq.com/feed/"),
    Feed(name="WebKit", url="https://webkit.org/feed/"),
    Feed(name="Rust Blog", url="https://blog.rust-lang.org/feed.xml"),
    Feed(name="Kubernetes", url="https://kubernetes.io/feed.xml"),
    Feed(name="The Register", url="https://www.theregister.com/headlines.atom"),
    Feed(name="Phoronix", url="https://www.phoronix.com/rss.php", tier="c"),
    Feed(name="Ars Technica", url="https://feeds.arstechnica.com/arstechnica/index", tier="a"),
    Feed(name="MIT Technology Review", url="https://www.technologyreview.com/feed/", tier="a"),
    Feed(name="IEEE Spectrum", url="https://spectrum.ieee.org/feeds/feed.rss", tier="a"),
    Feed(name="Quanta Magazine", url="https://www.quantamagazine.org/feed/", tier="a"),
    Feed(name="Chips and Cheese", url="https://chipsandcheese.com/feed"),
    Feed(name="Tom's Hardware", url="https://www.tomshardware.com/feeds/all", tier="c"),
    Feed(name="TechCrunch", url="https://techcrunch.com/feed/"),
    Feed(name="The Verge", url="https://www.theverge.com/rss/index.xml"),
    Feed(name="404 Media", url="https://www.404media.co/rss/"),
    Feed(name="Rest of World", url="https://restofworld.org/feed/latest/"),
    Feed(name="Android Authority", url="https://www.androidauthority.com/feed/", tier="c"),
    Feed(name="9to5Mac", url="https://9to5mac.com/feed/", tier="c"),
    Feed(name="ومضة", url="https://www.wamda.com/ar/feed"),
    Feed(name="البوابة العربية للأخبار التقنية", url="https://aitnews.com/feed/", lang="ar"),
    Feed(name="عرب هاردوير", url="https://arabhardware.net/feed", lang="ar"),
    Feed(name="MIT Technology Review العربية", url="https://technologyreview.ae/feed/", tier="a", lang="ar"),
    Feed(name="Unlimit Tech", url="https://unlimit-tech.com/feed/", tier="c", lang="ar"),
    Feed(name="التقنية بلا حدود", url="https://www.tech-wd.com/wd/feed/", tier="c", lang="ar"),
]

# What AI companies announce themselves. Those new to the magazine are tier b,
# so they do not crowd existing stories out of the daily issue.
_DEFAULT_LABS = [
    Company(
        "OpenAI",
        "openai",
        [
            LabFeed(
                "OpenAI Blog",
                "https://openai.com/blog/rss.xml",
                tier="a",
                kind="news",
            ),
            LabFeed(
                "OpenAI Research",
                "rsshub:/openai/research",
                tier="a",
                kind="research",
            ),
        ],
    ),
    Company(
        "Anthropic",
        "anthropic",
        [
            LabFeed(
                "Anthropic News",
                "rsshub:/anthropic/news",
                tier="a",
                kind="news",
            ),
            LabFeed(
                "Anthropic Research",
                "rsshub:/anthropic/research",
                tier="a",
                kind="research",
            ),
            LabFeed(
                "Anthropic Engineering",
                "rsshub:/anthropic/engineering",
                tier="a",
                kind="engineering",
            ),
        ],
    ),
    Company(
        "Google",
        "google",
        [
            LabFeed(
                "Google DeepMind",
                "https://deepmind.google/blog/rss.xml",
                tier="a",
                kind="news",
            ),
            LabFeed(
                "Google Research",
                "rsshub:/google/research",
                tier="a",
                kind="research",
            ),
            LabFeed(
                "Google AI Blog",
                "https://blog.google/technology/ai/rss/",
                tier="b",
                kind="news",
            ),
        ],
    ),
    Company(
        "Hugging Face",
        "huggingface",
        [
            LabFeed(
                "Hugging Face Blog",
                "https://huggingface.co/blog/feed.xml",
                tier="b",
                kind="engineering",
            ),
        ],
    ),
    Company(
        "NVIDIA",
        "nvidia",
        [
            LabFeed(
                "NVIDIA Generative AI",
                "https://blogs.nvidia.com/blog/category/generative-ai/feed/",
                tier="b",
                kind="news",
            ),
        ],
    ),
    Company(
        "Cohere",
        "cohere",
        [
            LabFeed(
                "Cohere Blog",
                "rsshub:/cohere/blog",
                tier="b",
                kind="news",
            ),
        ],
    ),
    Company(
        "Allen AI",
        "ai2",
        [
            LabFeed(
                "Ai2 Blog",
                "https://allenai.org/rss.xml",
                tier="b",
                kind="research",
            ),
        ],
    ),
    Company(
        "Apple",
        "apple",
        [
            LabFeed(
                "Apple Machine Learning",
                "https://machinelearning.apple.com/rss.xml",
                tier="b",
                kind="research",
            ),
        ],
    ),
    Company(
        "Amazon",
        "amazon",
        [
            LabFeed(
                "Amazon Science",
                "https://www.amazon.science/index.rss",
                tier="b",
                kind="research",
            ),
        ],
    ),
    Company(
        "Mistral AI",
        "mistral",
        [
            LabFeed(
                "Mistral AI",
                "rsshub:/mistral/news",
                tier="a",
                kind="news",
            ),
        ],
    ),
    Company(
        "Microsoft Research",
        "microsoft",
        [
            LabFeed(
                "Microsoft Research",
                "https://www.microsoft.com/en-us/research/feed/",
                tier="b",
                kind="research",
            ),
        ],
    ),
    Company(
        "DeepSeek",
        "deepseek",
        [
            LabFeed(
                "DeepSeek News",
                "rsshub:/deepseek/news",
                tier="b",
                kind="news",
            ),
        ],
    ),
]

# News channels that publish several times a month; a channel that posts
# rarely contributes nothing once videos older than max_age_hours are dropped.
_DEFAULT_YOUTUBE_CHANNELS = [
    YouTubeChannel(name="CNET", id="UCOmcA3f_RrH6b9NmcNa4tdg"),
    YouTubeChannel(name="Engadget", id="UC-6OW5aJYBFM33zXQlBKPNA"),
    YouTubeChannel(name="TechCrunch", id="UCCjyq_K1Xwfg8Lndy7lKMpA"),
    YouTubeChannel(name="Android Authority", id="UCgyqtNWZmIxTx3b6OxTSALw"),
    YouTubeChannel(name="MacRumors", id="UCaFGDBmGK_jw66u3av2Ysjw"),
    YouTubeChannel(name="Matt Wolfe", id="UChpleBmo18P08aKCIgti38g"),
    YouTubeChannel(name="IBM Technology", id="UCKWaEZ-_VweaEx1j62do_vQ"),
    YouTubeChannel(name="Asianometry", id="UC1LpsuAUaKoMzzJSEt5WImw"),
    YouTubeChannel(name="ColdFusion", id="UC4QZ_LsYcvcq7qOsOhpAX4A"),
]

# Applied to every item's title/description/URL (originals included).  The crack
# pattern requires software-piracy context words so phrases like "crack the
# coding interview" survive.
_DEFAULT_SPAM_PATTERNS = [
    r"^(?=.*\bcrack(?:ed|s)?\b)(?=.*\b(?:download|free|full|version|keygen|patch|serial|license)\b)",
    r"\bkeygen\b",
    r"\bkms[-_ ]?pico\b",
    r"\bactivator\b|\bactivation[-_ ]?(?:key|code|tool)\b",
    r"\bnitro[-_ ]?gen(?:erator)?\b",
    r"\bfree[-_ ]?robux\b",
    r"\bhwid[-_ ]?spoofer\b",
    r"\baimbot\b",
    r"\bcheat[-_ ]?(?:engine|menu|codes?)\b",
    r"\blicense[-_ ]?key\b",
    r"\bserial[-_ ]?key\b",
    r"\bfull[-_ ]?version\b",
    r"professional desktop software utility",
    r"organic seo",
]

# Commercial software names: matched only against the repository name of GitHub
# items, so articles about those companies are not dropped.
_DEFAULT_GITHUB_REPO_SPAM = [
    r"\badobe\b",
    r"\bmicrosoft[-_ ]?office\b",
    r"\bwindows[-_ ]?(?:optimizer|activator)\b",
    r"\bautodesk\b",
    r"\bfl[-_ ]?studio\b",
    r"\bcinema[-_ ]?4d\b",
    r"\bcatia\b",
    r"\bborisfx\b",
    r"\bashampoo\b",
    r"\baida[-_ ]?64\b",
    r"\bexitlag\b",
    r"\bimei[-_ ]?repair\b",
    r"\banyunlock\b",
    r"\bstartallback\b",
    r"\bcoreldraw\b",
    r"\bvegas[-_ ]?pro\b",
    r"\bphotoshop\b",
    r"\bpremiere[-_ ]?pro\b",
    r"\bdvd[-_ ]?creator\b",
]


@dataclass
class Config:
    title: str = "NTech"
    base_url: str = ""
    timezone: str = "Asia/Riyadh"
    sources: list[str] = field(default_factory=lambda: list(_DEFAULT_SOURCES))
    limit_per_source: int = 30
    limit_per_feed: int = 8
    feeds: list[Feed] = field(default_factory=lambda: list(_DEFAULT_FEEDS))
    min_items: int = 25
    translate: bool = True
    previews: bool = True
    rsshub_url: str = "http://127.0.0.1:1201"
    min_score: float = 20.0
    max_age_hours: int = 72
    block_words: list[str] = field(default_factory=list)
    block_domains: list[str] = field(default_factory=list)
    spam_patterns: list[str] = field(default_factory=lambda: list(_DEFAULT_SPAM_PATTERNS))
    github_repo_spam: list[str] = field(default_factory=lambda: list(_DEFAULT_GITHUB_REPO_SPAM))
    source_weights: dict[str, float] = field(default_factory=lambda: {"youtube": 0.7, "devto": 0.6})
    require_topic: list[str] = field(default_factory=list)
    youtube_channels: list[YouTubeChannel] = field(
        default_factory=lambda: list(_DEFAULT_YOUTUBE_CHANNELS)
    )
    max_stories: int = 80
    max_source_share: float = 0.25
    max_per_section: int = 20
    ai_enabled: bool = False
    ai_jev_dir: str = "~/models/jev-v3-gguf"
    ai_python: str = "python3"
    ai_min_tech: float = 0.2
    ai_max_promo: float = 0.7
    labs: list[Company] = field(default_factory=lambda: _copy_companies(_DEFAULT_LABS))
    labs_window_days: int = 30


def _copy_companies(companies: list[Company]) -> list[Company]:
    """Defaults are shared by every Config, so each one gets its own lists."""
    return [
        Company(company.name, company.slug, [replace(feed) for feed in company.feeds])
        for company in companies
    ]


def _string(section: dict, key: str, dotted: str, default: str) -> str:
    value = section.get(key)
    if value is None:
        return default
    if not isinstance(value, str):
        raise ConfigError(f"{dotted} must be a string")
    return value


def _integer(section: dict, key: str, dotted: str, default: int) -> int:
    value = section.get(key)
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigError(f"{dotted} must be an integer")
    return value


def _number(section: dict, key: str, dotted: str, default: float) -> float:
    value = section.get(key)
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError(f"{dotted} must be a number")
    return float(value)


def _boolean(section: dict, key: str, dotted: str, default: bool) -> bool:
    value = section.get(key)
    if value is None:
        return default
    if not isinstance(value, bool):
        raise ConfigError(f"{dotted} must be a boolean")
    return value


def _string_list(section: dict, key: str, dotted: str, default: list[str]) -> list[str]:
    value = section.get(key)
    if value is None:
        return list(default)
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ConfigError(f"{dotted} must be a list of strings")
    return list(value)


def _number_map(
    section: dict, key: str, dotted: str, default: dict[str, float]
) -> dict[str, float]:
    value = section.get(key)
    if value is None:
        return dict(default)
    if not isinstance(value, dict):
        raise ConfigError(f"{dotted} must be a mapping of source keys to numbers")
    weights: dict[str, float] = {}
    for source, weight in value.items():
        if isinstance(weight, bool) or not isinstance(weight, (int, float)):
            raise ConfigError(f"{dotted}.{source} must be a number")
        weights[str(source)] = float(weight)
    return weights


def _positive_integer(section: dict, key: str, dotted: str, default: int) -> int:
    value = _integer(section, key, dotted, default)
    if value < 1:
        raise ConfigError(f"{dotted} must be at least 1")
    return value


def _share(section: dict, key: str, dotted: str, default: float) -> float:
    value = _number(section, key, dotted, default)
    if not 0 < value <= 1:
        raise ConfigError(f"{dotted} must be greater than 0 and at most 1")
    return value


def _probability(section: dict, key: str, dotted: str, default: float) -> float:
    value = _number(section, key, dotted, default)
    if not 0 <= value <= 1:
        raise ConfigError(f"{dotted} must be between 0 and 1")
    return value


def _section(raw: dict, name: str) -> dict:
    value = raw.get(name)
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ConfigError(f"{name} must be a mapping")
    return value


def _is_http_url(url: str) -> bool:
    parsed = urlparse(url)
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def _feeds(raw: dict, key: str, dotted: str, default: list[Feed]) -> list[Feed]:
    value = raw.get(key)
    if value is None:
        return [Feed(feed.name, feed.url, feed.lang, feed.tier) for feed in default]
    if not isinstance(value, list):
        raise ConfigError(f"{dotted} must be a list of feeds")
    return [_feed(entry, f"{dotted}[{index}]") for index, entry in enumerate(value)]


def _feed(entry: object, prefix: str) -> Feed:
    if not isinstance(entry, dict):
        raise ConfigError(f"{prefix} must be a mapping")
    name = entry.get("name")
    if not isinstance(name, str) or not name.strip():
        raise ConfigError(f"{prefix}.name must be a non-empty string")
    url = entry.get("url")
    if not isinstance(url, str) or not (url.startswith("rsshub:/") or _is_http_url(url)):
        raise ConfigError(f"{prefix}.url must be an http(s) URL or an rsshub:/ route")
    lang = entry.get("lang")
    if lang is None:
        lang = "en"
    if lang not in ("en", "ar"):
        raise ConfigError(f"{prefix}.lang must be 'en' or 'ar'")
    tier = entry.get("tier") or "b"
    if tier not in ("a", "b", "c"):
        raise ConfigError(f"{prefix}.tier must be 'a', 'b' or 'c'")
    return Feed(name=name, url=url, lang=lang, tier=tier)


def _lab_feed(entry: object, prefix: str) -> LabFeed:
    feed = _feed(entry, prefix)
    kind = entry.get("kind") or "news"
    if kind not in _KINDS:
        raise ConfigError(f"{prefix}.kind must be 'news', 'research' or 'engineering'")
    return LabFeed(feed.name, feed.url, feed.lang, feed.tier, kind)


def _company(entry: object, prefix: str) -> Company:
    if not isinstance(entry, dict):
        raise ConfigError(f"{prefix} must be a mapping")
    name = entry.get("name")
    if not isinstance(name, str) or not name.strip():
        raise ConfigError(f"{prefix}.name must be a non-empty string")
    slug = entry.get("slug")
    if not isinstance(slug, str) or not _SLUG_RE.fullmatch(slug):
        raise ConfigError(f"{prefix}.slug must be lowercase letters, digits and hyphens")
    feeds = entry.get("feeds")
    if not isinstance(feeds, list) or not feeds:
        raise ConfigError(f"{prefix}.feeds must be a non-empty list")
    return Company(
        name, slug, [_lab_feed(feed, f"{prefix}.feeds[{i}]") for i, feed in enumerate(feeds)]
    )


def _companies(section: dict) -> list[Company]:
    value = section.get("companies")
    if value is None:
        return _copy_companies(_DEFAULT_LABS)
    if not isinstance(value, list):
        raise ConfigError("labs.companies must be a list of companies")
    companies = [_company(entry, f"labs.companies[{i}]") for i, entry in enumerate(value)]
    slugs = [company.slug for company in companies]
    if len(set(slugs)) != len(slugs):
        raise ConfigError("labs.companies: each slug must be unique")
    # An entry is traced back to its company by the name of the feed it came from.
    names = [feed.name for company in companies for feed in company.feeds]
    if len(set(names)) != len(names):
        raise ConfigError("labs.companies: each feed name must be unique")
    return companies


def _youtube_channels(section: dict, dotted: str) -> list[YouTubeChannel]:
    value = section.get("channels")
    if value is None:
        return [YouTubeChannel(channel.name, channel.id) for channel in _DEFAULT_YOUTUBE_CHANNELS]
    if not isinstance(value, list):
        raise ConfigError(f"{dotted} must be a list of channels")
    channels: list[YouTubeChannel] = []
    for index, entry in enumerate(value):
        prefix = f"{dotted}[{index}]"
        if not isinstance(entry, dict):
            raise ConfigError(f"{prefix} must be a mapping")
        name = entry.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ConfigError(f"{prefix}.name must be a non-empty string")
        channel_id = entry.get("id")
        if not isinstance(channel_id, str) or not _CHANNEL_ID_RE.fullmatch(channel_id):
            raise ConfigError(f"{prefix}.id must be a YouTube channel id (UC + 22 characters)")
        channels.append(YouTubeChannel(name=name, id=channel_id))
    return channels


def load_config(path: Path) -> Config:
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigError(f"invalid YAML in {path}: {exc}") from exc
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise ConfigError("config root must be a mapping")

    site = _section(raw, "site")
    build = _section(raw, "build")
    filters = _section(raw, "filters")
    blocklist = _section(filters, "blocklist")
    ranking = _section(raw, "ranking")
    issue = _section(raw, "issue")
    youtube = _section(raw, "youtube")
    ai = _section(raw, "ai")
    labs = _section(raw, "labs")

    spam_patterns = _string_list(
        filters, "spam_patterns", "filters.spam_patterns", _DEFAULT_SPAM_PATTERNS
    )
    repo_spam = _string_list(
        filters, "github_repo_spam", "filters.github_repo_spam", _DEFAULT_GITHUB_REPO_SPAM
    )
    for dotted, patterns in (
        ("filters.spam_patterns", spam_patterns),
        ("filters.github_repo_spam", repo_spam),
    ):
        for pattern in patterns:
            try:
                re.compile(pattern, re.IGNORECASE)
            except re.error as exc:
                raise ConfigError(f"{dotted}: invalid regex {pattern!r}: {exc}") from exc

    timezone = _string(site, "timezone", "site.timezone", "Asia/Riyadh")
    try:
        ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ConfigError(f"site.timezone: unknown timezone {timezone!r}") from exc

    rsshub_url = _string(build, "rsshub_url", "build.rsshub_url", "http://127.0.0.1:1201")
    if not _is_http_url(rsshub_url):
        raise ConfigError("build.rsshub_url must be an http(s) URL")

    feeds = _feeds(raw, "feeds", "feeds", _DEFAULT_FEEDS)
    companies = _companies(labs)
    twice = {feed.url for feed in feeds} & {
        feed.url for company in companies for feed in company.feeds
    }
    if twice:
        raise ConfigError(f"{min(twice)} is listed twice, under feeds and under labs")

    return Config(
        title=_string(site, "title", "site.title", "NTech"),
        base_url=_string(site, "base_url", "site.base_url", ""),
        timezone=timezone,
        sources=_string_list(build, "sources", "build.sources", _DEFAULT_SOURCES),
        limit_per_source=_integer(build, "limit_per_source", "build.limit_per_source", 30),
        limit_per_feed=_integer(build, "limit_per_feed", "build.limit_per_feed", 8),
        feeds=feeds,
        min_items=_integer(build, "min_items", "build.min_items", 25),
        translate=_boolean(build, "translate", "build.translate", True),
        previews=_boolean(build, "previews", "build.previews", True),
        rsshub_url=rsshub_url,
        min_score=_number(filters, "min_score", "filters.min_score", 20.0),
        max_age_hours=_integer(filters, "max_age_hours", "filters.max_age_hours", 72),
        block_words=_string_list(blocklist, "words", "filters.blocklist.words", []),
        block_domains=_string_list(blocklist, "domains", "filters.blocklist.domains", []),
        spam_patterns=spam_patterns,
        github_repo_spam=repo_spam,
        source_weights=_number_map(
            ranking, "source_weights", "ranking.source_weights", {"youtube": 0.7, "devto": 0.6}
        ),
        require_topic=_string_list(filters, "require_topic", "filters.require_topic", []),
        youtube_channels=_youtube_channels(youtube, "youtube.channels"),
        max_stories=_positive_integer(issue, "max_stories", "issue.max_stories", 80),
        max_source_share=_share(issue, "max_source_share", "issue.max_source_share", 0.25),
        max_per_section=_positive_integer(issue, "max_per_section", "issue.max_per_section", 20),
        ai_enabled=_boolean(ai, "enabled", "ai.enabled", False),
        ai_jev_dir=_string(ai, "jev_dir", "ai.jev_dir", "~/models/jev-v3-gguf"),
        ai_python=_string(ai, "python", "ai.python", "python3"),
        ai_min_tech=_probability(ai, "min_tech", "ai.min_tech", 0.2),
        ai_max_promo=_probability(ai, "max_promo", "ai.max_promo", 0.7),
        labs=companies,
        labs_window_days=_positive_integer(labs, "window_days", "labs.window_days", 30),
    )

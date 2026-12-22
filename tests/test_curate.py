"""Tests for ntech_builder.curate."""

from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

from conftest import make_item
from trend_radar.models import IntelItem, SourceType

from ntech_builder.config import Config, load_config
from ntech_builder.curate import (
    assign_section,
    clean_summary,
    curate,
    extract_image,
    fresh_videos,
    is_arabic,
    select,
)
from ntech_builder.history import History

REPO_ROOT = Path(__file__).resolve().parent.parent
RIYADH = timezone(timedelta(hours=3))
BASE = datetime(2026, 10, 9, 12, 0, tzinfo=RIYADH)

DROP_KEYS = {"bad_url", "blocked", "spam", "duplicate", "low_score", "too_old", "off_topic"}
DEFAULT_CONFIG = REPO_ROOT / "ntech.yaml"


def test_drops_non_http_urls():
    cfg = Config(min_score=0)
    items = [
        make_item(url=""),
        make_item(url="javascript:alert(1)"),
        make_item(url="ftp://x"),
        make_item(url="https://ok.example"),
    ]
    kept, drops = curate(items, cfg, History(), BASE)
    assert drops["bad_url"] == 3
    assert [item.url for item in kept] == ["https://ok.example"]


def test_blocklist_word_and_domain():
    cfg = Config(block_words=["casino", "spam"], block_domains=["spam.example"])
    items = [
        make_item(description="Best CASINO online!"),
        make_item(url="https://sub.spam.example/a"),
        make_item(title="منتج جديد", extra={"original_description": "casino tricks"}),
        make_item(title="Filtered item", description="A spammer tool"),
    ]
    kept, drops = curate(items, cfg, History(), BASE)
    assert drops["blocked"] == 3
    assert [item.url for item in kept] == [items[3].url]


def test_spam_patterns_drop_matching_items():
    cfg = load_config(DEFAULT_CONFIG)
    items = [
        make_item(
            title="BerriAI/litellm",
            url="https://github.com/BerriAI/litellm",
            extra={
                "original_title": "BerriAI/litellm",
                "original_description": "Python SDK, Proxy Server to call 100+ LLM APIs",
            },
        ),
        make_item(
            title="evil/FL-Studio",
            url="https://github.com/evil/FL-Studio",
            extra={"original_title": "evil/FL-Studio"},
        ),
        make_item(url="https://blog.example/cracked", description="Photoshop cracked full version free download"),
        make_item(url="https://dev.to/guide", description="How I crack the coding interview"),
    ]
    kept, drops = curate(items, cfg, History(), BASE)
    assert drops["spam"] == 2
    assert {item.url for item in kept} == {items[0].url, items[3].url}


def test_narrowed_generic_patterns():
    cfg = load_config(DEFAULT_CONFIG)
    cfg.require_topic = []
    items = [
        make_item(
            source=SourceType.HACKERNEWS,
            url="https://news.example/activation-functions",
            title="Activation functions in neural networks explained",
        ),
        make_item(
            source=SourceType.HACKERNEWS,
            url="https://news.example/git-cheat-sheet",
            title="The ultimate Git cheat sheet",
        ),
        make_item(
            source=SourceType.HACKERNEWS,
            url="https://news.example/windows-activator",
            title="Windows 11 activator download",
        ),
        make_item(
            source=SourceType.HACKERNEWS,
            url="https://news.example/roblox-cheat-engine",
            title="Cheat engine for Roblox",
        ),
    ]
    kept, drops = curate(items, cfg, History(), BASE)
    assert drops["spam"] == 2
    assert {item.url for item in kept} == {items[0].url, items[1].url}


def test_commercial_names_only_apply_to_github_repos():
    cfg = load_config(DEFAULT_CONFIG)
    cfg.require_topic = []
    items = [
        make_item(
            source=SourceType.HACKERNEWS,
            title="Adobe announces new Photoshop features",
            url="https://news.example/adobe-features",
        ),
        make_item(
            title="someone/Adobe-Photoshop-2026",
            url="https://github.com/someone/Adobe-Photoshop-2026",
            extra={"original_title": "someone/Adobe-Photoshop-2026"},
        ),
    ]
    kept, drops = curate(items, cfg, History(), BASE)
    assert drops["spam"] == 1
    assert [item.url for item in kept] == [items[0].url]


def test_fixture_github_items_dropped_as_spam(fixture_items):
    cfg = load_config(DEFAULT_CONFIG)
    github_count = sum(1 for item in fixture_items if item.source == SourceType.GITHUB)
    kept, drops = curate(fixture_items, cfg, History(), BASE)
    assert drops["spam"] == github_count
    assert all(item.source != SourceType.GITHUB for item in kept)


def test_min_score_and_age():
    cfg = Config()
    history = History()
    low = make_item(score=10)
    high = make_item(score=50)
    old = make_item(url="https://old.example")
    history.record(old.url, 5, BASE - timedelta(hours=73))
    fresh = make_item(url="https://fresh.example")
    history.record(fresh.url, 5, BASE - timedelta(hours=1))
    kept, drops = curate([low, high, old, fresh], cfg, history, BASE)
    assert drops["low_score"] == 1
    assert drops["too_old"] == 1
    assert {item.url for item in kept} == {high.url, fresh.url}


def test_videos_and_feed_entries_age_by_publish_date():
    cfg = Config(min_score=0)
    history = History()
    old_video = make_item(
        source=SourceType.YOUTUBE,
        url="https://www.youtube.com/watch?v=oldvideo001",
        extra={"published": (BASE - timedelta(days=700)).isoformat()},
    )
    fresh_video = make_item(
        source=SourceType.YOUTUBE,
        url="https://www.youtube.com/watch?v=newvideo001",
        extra={"published": (BASE - timedelta(hours=5)).isoformat()},
    )
    undated_video = make_item(source=SourceType.YOUTUBE, url="https://www.youtube.com/watch?v=nodate00001")
    old_post = make_item(
        source=SourceType.RSS,
        url="https://blog.example/old",
        extra={"feed": "Blog", "published": (BASE - timedelta(days=30)).isoformat()},
    )
    for item in (old_video, fresh_video, undated_video, old_post):
        history.record(item.url, 5, BASE)
    kept, drops = curate([old_video, fresh_video, undated_video, old_post], cfg, history, BASE)
    assert drops["too_old"] == 2
    assert {item.url for item in kept} == {fresh_video.url, undated_video.url}


def test_old_items_do_not_dilute_scores_of_fresh_ones():
    cfg = Config()
    old_hit = make_item(
        source=SourceType.YOUTUBE,
        url="https://www.youtube.com/watch?v=oldhit00001",
        score=10_000_000,
        extra={"published": (BASE - timedelta(days=700)).isoformat()},
    )
    fresh = make_item(
        source=SourceType.YOUTUBE,
        url="https://www.youtube.com/watch?v=fresh000001",
        score=1_000,
        extra={"published": (BASE - timedelta(hours=5)).isoformat()},
    )
    kept, drops = curate([old_hit, fresh], cfg, History(), BASE)
    assert drops["too_old"] == 1
    assert drops["low_score"] == 0
    assert [item.url for item in kept] == [fresh.url]


def test_ai_token_not_substring():
    assert assign_section(make_item(title="Thailand said hello")) == "misc"
    assert assign_section(make_item(title="New LLM agent framework")) == "ai"


def test_section_tie_uses_priority():
    assert assign_section(make_item(title="Agent exploit released")) == "ai"


def test_assign_section_uses_original_text():
    item = make_item(
        title="إطلاق منتج جديد",
        extra={"original_title": "Critical CVE exploit in the wild"},
    )
    assert assign_section(item) == "security"


def test_native_arabic_goes_to_arabic_section():
    item = make_item(title="خبر تقني عربي", extra={"lang": "ar"})
    assert assign_section(item) == "arabic"


def test_section_examples():
    cases = [
        ("Why isn't the industry freaking out about DeepSeek 4.1 Flash", "ai"),
        ("Why are coding agents so dumb?", "ai"),
        ("Our $445M Series D", "startups"),
        ("The parts of a job search we don't see", "careers"),
        ("New ransomware gang targets hospitals", "security"),
        ("Thailand said hello", "misc"),
    ]
    for title, expected in cases:
        assert assign_section(make_item(title=title)) == expected, title


def test_hardware_from_description_keywords():
    item = make_item(
        title="PC shipments fell 20.1 percent",
        description="Intel and AMD chips shipments declined again",
    )
    assert assign_section(item) == "hardware"


def test_arabic_phrase_in_translated_title():
    item = make_item(
        title="تقرير: اختراق كبير يستهدف مستشفيات",
        extra={
            "original_title": "A plain report about an incident",
            "original_description": "Something happened at a company today",
        },
    )
    assert assign_section(item) == "security"


def test_plural_token_matches():
    assert assign_section(make_item(title="Chips and laptops sales")) == "hardware"


def test_clean_summary():
    assert clean_summary("<p>Hello <b>world</b></p>") == "Hello world"
    text = " ".join(["word"] * 60)
    trimmed = clean_summary(text)
    assert len(trimmed) <= 221
    assert trimmed.endswith("…")
    assert trimmed[:-1].split(" ")[-1] == "word"


def test_is_arabic():
    assert is_arabic("مرحبا بالعالم") is True
    assert is_arabic("Hello GitHub") is False


def test_editorial_percentile_within_source():
    cfg = Config(min_score=0)
    items = [
        make_item(source=SourceType.GITHUB, score=10),
        make_item(source=SourceType.GITHUB, score=20),
        make_item(source=SourceType.GITHUB, score=30),
        make_item(source=SourceType.YOUTUBE, score=1000),
    ]
    kept, drops = curate(items, cfg, History(), BASE)
    assert drops == dict.fromkeys(DROP_KEYS, 0)
    by_score = {item.score: item for item in kept}
    assert by_score[10].extra["editorial_score"] == 0.0
    assert by_score[20].extra["editorial_score"] == 50.0
    assert by_score[30].extra["editorial_score"] == 100.0
    assert by_score[1000].extra["editorial_score"] == 70.0


def test_off_topic_dropped_only_for_required_sources():
    cfg = Config(min_score=0, require_topic=["hackernews"])
    items = [
        make_item(source=SourceType.HACKERNEWS, title="Thailand said hello"),
        make_item(source=SourceType.HACKERNEWS, title="New LLM agent framework"),
        make_item(source=SourceType.RSS, title="Museum reopens after renovation", extra={"feed": "Ars"}),
        make_item(source=SourceType.RSS, title="خبر عربي", extra={"feed": "Arab", "lang": "ar"}),
    ]
    kept, drops = curate(items, cfg, History(), BASE)
    assert drops["off_topic"] == 1
    assert {item.url for item in kept} == {items[1].url, items[2].url, items[3].url}


def _scored(source: SourceType, score: float, section: str = "ai", feed: str = "") -> IntelItem:
    extra = {"editorial_score": score, "section": section}
    if feed:
        extra["feed"] = feed
    return make_item(source=source, extra=extra)


def test_select_caps_total_and_keeps_best_first():
    items = [_scored(SourceType.HACKERNEWS, 100 - n, section=f"s{n}") for n in range(10)]
    picked = select(items, Config(max_stories=4, max_source_share=1.0, max_per_section=20))
    assert picked == items[:4]


def test_select_caps_per_section():
    items = [_scored(SourceType.HACKERNEWS, 90 - n, section="ai") for n in range(5)]
    items.append(_scored(SourceType.HACKERNEWS, 10, section="web"))
    picked = select(items, Config(max_stories=80, max_source_share=1.0, max_per_section=2))
    assert picked == [items[0], items[1], items[5]]


def test_select_caps_per_source_counting_each_feed_separately():
    devto = [_scored(SourceType.DEVTO, 90 - n, section=f"d{n}") for n in range(5)]
    ars = [_scored(SourceType.RSS, 80 - n, section=f"a{n}", feed="Ars") for n in range(5)]
    krebs = [_scored(SourceType.RSS, 70 - n, section=f"k{n}", feed="Krebs") for n in range(5)]
    cfg = Config(max_stories=10, max_source_share=0.2, max_per_section=20)
    picked = select(devto + ars + krebs, cfg)
    assert picked == devto[:2] + ars[:2] + krebs[:2]


def test_select_rotates_feeds_on_equal_scores():
    ars = [_scored(SourceType.RSS, 50, section=f"a{n}", feed="Ars") for n in range(3)]
    krebs = [_scored(SourceType.RSS, 50, section=f"k{n}", feed="Krebs") for n in range(3)]
    arab = [_scored(SourceType.RSS, 50, section=f"r{n}", feed="Arab") for n in range(3)]
    cfg = Config(max_stories=3, max_source_share=1.0, max_per_section=20)
    picked = select(ars + krebs + arab, cfg)
    assert picked == [ars[0], krebs[0], arab[0]]


def test_select_rotation_never_outranks_a_higher_score():
    top = [_scored(SourceType.HACKERNEWS, 90 - n, section=f"h{n}") for n in range(3)]
    feed = [_scored(SourceType.RSS, 50, section="x", feed="Ars")]
    cfg = Config(max_stories=3, max_source_share=1.0, max_per_section=20)
    assert select(feed + top, cfg) == top


def test_drop_counter_has_all_keys():
    kept, drops = curate([make_item()], Config(), History(), BASE)
    assert kept
    assert set(drops) == DROP_KEYS
    assert all(value == 0 for value in drops.values())


def test_fixture_curates(fixture_items):
    cfg = load_config(REPO_ROOT / "ntech.yaml")
    kept, _drops = curate(fixture_items, cfg, History(), BASE)
    assert len(kept) >= 25
    assert all(item.url.startswith(("http://", "https://")) for item in kept)
    assert all("normalized_score" in item.extra for item in kept)
    assert all("editorial_score" in item.extra for item in kept)
    assert all("section" in item.extra for item in kept)
    scores = [item.extra["editorial_score"] for item in kept]
    assert scores == sorted(scores, reverse=True)


def test_clean_summary_unescapes_and_drops_dangling_tags():
    escaped = '&lt;img width="1130" src="https://x.test/a.jpg" alt="x"&gt;سام ألتمان يتحدث'
    assert clean_summary(escaped) == "سام ألتمان يتحدث"
    cut = 'Every creator spends hours <a href="https://medium.com/@someone/rankvid-the-m'
    assert clean_summary(cut) == "Every creator spends hours"


def test_extract_image_per_source():
    from trend_radar.models import SourceType

    from ntech_builder.curate import extract_image

    video = make_item(source=SourceType.YOUTUBE, url="https://www.youtube.com/watch?v=7xTGNNLPyMI")
    assert extract_image(video) == "https://i.ytimg.com/vi/7xTGNNLPyMI/hqdefault.jpg"
    repo = make_item(source=SourceType.GITHUB, url="https://github.com/BerriAI/litellm")
    assert extract_image(repo) == "https://opengraph.githubassets.com/1/BerriAI/litellm"
    post = make_item(source=SourceType.MEDIUM, description='<p><img src="https://cdn.test/p.png"></p>')
    assert extract_image(post) == "https://cdn.test/p.png"
    insecure = make_item(source=SourceType.RSS, description='<img src="http://cdn.test/p.png">')
    assert extract_image(insecure) == ""
    plain = make_item(source=SourceType.HACKERNEWS, description="no picture")
    assert extract_image(plain) == ""


def _video(video_id: str, hours_ago: float | None, **kw) -> IntelItem:
    extra = {"feed": "Fireship"}
    extra["published"] = (BASE - timedelta(hours=hours_ago)).isoformat() if hours_ago is not None else ""
    return make_item(
        source=SourceType.YOUTUBE,
        url=f"https://www.youtube.com/watch?v={video_id}",
        title=kw.pop("title", f"Video {video_id}"),
        extra=extra,
        **kw,
    )


def test_fresh_videos_keeps_recent_safe_videos_newest_first():
    cfg = Config()
    older = _video("older000001", 40)
    newest = _video("newest00001", 2)
    stale = _video("stale000001", 24 * 10)
    undated = _video("undated0001", None)
    spam = _video("spam0000001", 3, title="Free robux generator")
    duplicate = _video("newest00001", 2)
    article = make_item(source=SourceType.HACKERNEWS, url="https://news.example/a")
    picked = fresh_videos([older, newest, stale, undated, spam, duplicate, article], cfg, BASE)
    assert [item.url for item in picked] == [newest.url, older.url]


def test_feed_tier_and_rank_set_the_editorial_score():
    def feed_item(tier: str, rank: int, title: str):
        item = make_item(source=SourceType.RSS, score=0, title=title)
        item.extra.update({"tier": tier, "rank": rank, "feed": tier})
        return item

    items = [
        feed_item("a", 0, "Kubernetes release notes for operators"),
        feed_item("a", 4, "Ransomware gang breaches a hospital"),
        feed_item("b", 0, "Rust compiler gains faster builds"),
        feed_item("c", 5, "Samsung Galaxy foldable hands on"),
    ]

    kept, drops = curate(items, Config(), History(), datetime.now(UTC))

    assert [item.extra["editorial_score"] for item in kept] == [75.0, 50.0, 45.0]
    assert drops["low_score"] == 1


def test_old_feed_entry_is_dropped_even_when_first_seen_now():
    item = make_item(source=SourceType.RSS, score=0, title="Kubernetes security")
    item.extra.update({"published": "2026-09-01T00:00:00+00:00", "tier": "a", "rank": 0})

    kept, drops = curate([item], Config(), History(), datetime(2026, 10, 9, tzinfo=UTC))

    assert kept == []
    assert drops["too_old"] == 1


def test_feed_image_is_preferred():
    item = make_item(source=SourceType.RSS, url="https://site.test/a")
    item.extra["image"] = "https://cdn.test/a.jpg"

    assert extract_image(item) == "https://cdn.test/a.jpg"


def test_primary_sources_stay_for_a_week_but_rank_below_today():
    now = datetime(2026, 10, 9, tzinfo=UTC)

    def entry(tier: str, days: int, title: str):
        item = make_item(source=SourceType.RSS, score=0, title=title)
        published = (now - timedelta(days=days)).isoformat()
        item.extra.update({"tier": tier, "rank": 0, "published": published})
        return item

    items = [
        entry("a", 5, "Ransomware gang breaches a hospital"),
        entry("a", 1, "Kubernetes release notes for operators"),
        entry("b", 5, "Rust compiler gains faster builds"),
        entry("a", 9, "Samsung Galaxy foldable hands on"),
    ]

    kept, drops = curate(items, Config(), History(), now)

    assert [item.extra["editorial_score"] for item in kept] == [75.0, 45.0]
    assert drops["too_old"] == 2

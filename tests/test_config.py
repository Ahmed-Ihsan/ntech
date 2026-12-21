"""Tests for ntech_builder.config."""

from pathlib import Path

import pytest

from ntech_builder.config import Config, ConfigError, Feed, YouTubeChannel, load_config

REPO_ROOT = Path(__file__).resolve().parent.parent

DEFAULT_FEEDS = [
    ("Hacker News Front Page", "https://hnrss.org/frontpage"),
    ("TechCrunch", "https://techcrunch.com/feed/"),
    ("The Verge", "https://www.theverge.com/rss/index.xml"),
    ("Ars Technica", "https://feeds.arstechnica.com/arstechnica/index"),
    ("MIT Technology Review", "https://www.technologyreview.com/feed/"),
    ("OpenAI Blog", "https://openai.com/blog/rss.xml"),
    ("Google AI Blog", "https://blog.google/technology/ai/rss/"),
    ("Hugging Face Blog", "https://huggingface.co/blog/feed.xml"),
    ("BleepingComputer", "https://www.bleepingcomputer.com/feed/"),
    ("The Hacker News", "https://feeds.feedburner.com/TheHackersNews"),
    ("Krebs on Security", "https://krebsonsecurity.com/feed/"),
    ("Android Authority", "https://www.androidauthority.com/feed/"),
    ("9to5Mac", "https://9to5mac.com/feed/"),
    ("AWS News Blog", "https://aws.amazon.com/blogs/aws/feed/"),
    ("The Cloudflare Blog", "https://blog.cloudflare.com/rss/"),
    ("The GitHub Blog", "https://github.blog/feed/"),
    ("InfoQ", "https://www.infoq.com/feed/"),
    ("البوابة العربية للأخبار التقنية", "https://aitnews.com/feed/"),
]


def test_load_default_config():
    cfg = load_config(REPO_ROOT / "ntech.yaml")
    assert cfg.timezone == "Asia/Riyadh"
    assert cfg.min_score == 20
    assert cfg.max_age_hours == 72
    assert cfg.min_items == 25
    assert cfg.limit_per_feed == 8


def test_default_sources_exclude_rss():
    assert "rss" not in Config().sources
    assert "rss" not in load_config(REPO_ROOT / "ntech.yaml").sources


def test_default_feeds_exactly_expected():
    feeds = Config().feeds
    assert [(feed.name, feed.url) for feed in feeds] == DEFAULT_FEEDS
    assert all(feed.lang == "en" for feed in feeds[:-1])
    assert feeds[-1].lang == "ar"


def test_yaml_feeds_match_defaults():
    assert load_config(REPO_ROOT / "ntech.yaml").feeds == Config().feeds


def test_feeds_loaded_from_config(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text(
        "feeds:\n"
        "  - name: Example\n"
        "    url: https://example.com/rss\n"
        "    lang: ar\n"
        "  - name: Other\n"
        "    url: http://other.example/feed\n",
        encoding="utf-8",
    )
    cfg = load_config(path)
    assert cfg.feeds == [
        Feed(name="Example", url="https://example.com/rss", lang="ar"),
        Feed(name="Other", url="http://other.example/feed", lang="en"),
    ]


def test_feeds_must_be_list(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text("feeds: nope\n", encoding="utf-8")
    with pytest.raises(ConfigError) as exc_info:
        load_config(path)
    assert "feeds" in str(exc_info.value)


def test_feed_entry_must_be_mapping(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text("feeds: [nope]\n", encoding="utf-8")
    with pytest.raises(ConfigError) as exc_info:
        load_config(path)
    assert "feeds[0]" in str(exc_info.value)


def test_feed_bad_name_names_key(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text("feeds:\n  - url: https://example.com/rss\n", encoding="utf-8")
    with pytest.raises(ConfigError) as exc_info:
        load_config(path)
    assert "feeds[0].name" in str(exc_info.value)


def test_feed_bad_url_names_key(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text(
        "feeds:\n  - name: X\n    url: ftp://example.com/rss\n", encoding="utf-8"
    )
    with pytest.raises(ConfigError) as exc_info:
        load_config(path)
    assert "feeds[0].url" in str(exc_info.value)


def test_feed_later_entry_bad_url_names_index(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text(
        "feeds:\n"
        "  - name: Good\n"
        "    url: https://good.example/rss\n"
        "  - name: Bad\n"
        "    url: notaurl\n",
        encoding="utf-8",
    )
    with pytest.raises(ConfigError) as exc_info:
        load_config(path)
    assert "feeds[1].url" in str(exc_info.value)


def test_feed_bad_lang_names_key(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text(
        "feeds:\n  - name: X\n    url: https://example.com/rss\n    lang: fr\n",
        encoding="utf-8",
    )
    with pytest.raises(ConfigError) as exc_info:
        load_config(path)
    assert "feeds[0].lang" in str(exc_info.value)


def test_yaml_drops_low_signal_sources():
    sources = load_config(REPO_ROOT / "ntech.yaml").sources
    assert "medium" not in sources
    assert "producthunt" not in sources


def test_require_topic_defaults_off_and_yaml_covers_open_platforms():
    assert Config().require_topic == []
    required = load_config(REPO_ROOT / "ntech.yaml").require_topic
    assert "rss" not in required
    assert {"hackernews", "devto", "medium", "producthunt", "reddit"} <= set(required)


def test_issue_caps_defaults_match_yaml():
    cfg = load_config(REPO_ROOT / "ntech.yaml")
    assert (cfg.max_stories, cfg.max_source_share, cfg.max_per_section) == (80, 0.25, 20)
    default = Config()
    assert (default.max_stories, default.max_source_share, default.max_per_section) == (
        80,
        0.25,
        20,
    )


@pytest.mark.parametrize(
    ("yaml_text", "key"),
    [
        ("issue:\n  max_stories: 0\n", "issue.max_stories"),
        ("issue:\n  max_per_section: -1\n", "issue.max_per_section"),
        ("issue:\n  max_source_share: 1.5\n", "issue.max_source_share"),
        ("issue:\n  max_source_share: 0\n", "issue.max_source_share"),
    ],
)
def test_invalid_issue_caps_name_key(tmp_path, yaml_text, key):
    path = tmp_path / "config.yaml"
    path.write_text(yaml_text, encoding="utf-8")
    with pytest.raises(ConfigError) as exc_info:
        load_config(path)
    assert key in str(exc_info.value)


def test_youtube_channels_default_match_yaml():
    channels = Config().youtube_channels
    assert load_config(REPO_ROOT / "ntech.yaml").youtube_channels == channels
    assert len(channels) == 9
    assert {"CNET", "TechCrunch", "Matt Wolfe"} <= {channel.name for channel in channels}
    assert all(channel.id.startswith("UC") and len(channel.id) == 24 for channel in channels)


def test_youtube_channels_loaded_from_config(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text(
        "youtube:\n  channels:\n    - name: Fireship\n      id: UCsBjURrPoezykLs9EqgamOA\n",
        encoding="utf-8",
    )
    assert load_config(path).youtube_channels == [
        YouTubeChannel(name="Fireship", id="UCsBjURrPoezykLs9EqgamOA")
    ]


@pytest.mark.parametrize(
    ("entry", "key"),
    [
        ("    - id: UCsBjURrPoezykLs9EqgamOA\n", "youtube.channels[0].name"),
        ("    - name: X\n      id: not-a-channel\n", "youtube.channels[0].id"),
    ],
)
def test_invalid_youtube_channel_names_key(tmp_path, entry, key):
    path = tmp_path / "config.yaml"
    path.write_text("youtube:\n  channels:\n" + entry, encoding="utf-8")
    with pytest.raises(ConfigError) as exc_info:
        load_config(path)
    assert key in str(exc_info.value)


def test_source_weights_default():
    cfg = load_config(REPO_ROOT / "ntech.yaml")
    assert cfg.source_weights == {"youtube": 0.7}


def test_default_spam_patterns_cover_required_groups():
    cfg = load_config(REPO_ROOT / "ntech.yaml")
    for token in [
        "crack",
        "keygen",
        "kms",
        "activat",
        "nitro",
        "robux",
        "hwid",
        "aimbot",
        "cheat",
        "license",
        "serial",
        "full",
        "professional desktop software utility",
        "organic seo",
    ]:
        assert any(token in pattern for pattern in cfg.spam_patterns), token
    for token in [
        "adobe",
        "office",
        "windows",
        "autodesk",
        "studio",
        "cinema",
        "catia",
        "borisfx",
        "ashampoo",
        "aida",
        "exitlag",
        "imei",
        "anyunlock",
        "startallback",
        "coreldraw",
        "vegas",
        "photoshop",
        "premiere",
        "dvd",
    ]:
        assert any(token in pattern for pattern in cfg.github_repo_spam), token


def test_filter_defaults_defined_once():
    from_file = load_config(REPO_ROOT / "ntech.yaml")
    assert from_file.spam_patterns == Config().spam_patterns
    assert from_file.github_repo_spam == Config().github_repo_spam


def test_filter_defaults_nonempty():
    assert Config().spam_patterns
    assert Config().github_repo_spam


def test_spam_patterns_loaded_from_config(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text(
        "filters:\n  spam_patterns: [keygen, 'full[-_ ]?version']\n", encoding="utf-8"
    )
    cfg = load_config(path)
    assert cfg.spam_patterns == ["keygen", "full[-_ ]?version"]


def test_github_repo_spam_loaded_from_config(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text("filters:\n  github_repo_spam: ['winrar']\n", encoding="utf-8")
    cfg = load_config(path)
    assert cfg.github_repo_spam == ["winrar"]


def test_invalid_spam_regex_names_key(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text("filters:\n  spam_patterns: ['([']\n", encoding="utf-8")
    with pytest.raises(ConfigError) as exc_info:
        load_config(path)
    assert "filters.spam_patterns" in str(exc_info.value)


def test_invalid_github_repo_spam_regex_names_key(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text("filters:\n  github_repo_spam: ['([']\n", encoding="utf-8")
    with pytest.raises(ConfigError) as exc_info:
        load_config(path)
    assert "filters.github_repo_spam" in str(exc_info.value)


def test_bad_config_names_key(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text("filters:\n  min_score: high\n", encoding="utf-8")
    with pytest.raises(ConfigError) as exc_info:
        load_config(path)
    assert "filters.min_score" in str(exc_info.value)


def test_unknown_timezone(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text("site:\n  timezone: Mars/Base\n", encoding="utf-8")
    with pytest.raises(ConfigError) as exc_info:
        load_config(path)
    assert "site.timezone" in str(exc_info.value)


def test_ai_defaults_to_disabled(tmp_path):
    path = tmp_path / "c.yaml"
    path.write_text("", encoding="utf-8")
    cfg = load_config(path)
    assert (cfg.ai_enabled, cfg.ai_min_tech, cfg.ai_max_promo) == (False, 0.2, 0.7)


def test_ai_section_is_read(tmp_path):
    path = tmp_path / "c.yaml"
    path.write_text("ai:\n  enabled: true\n  jev_dir: /m\n  max_promo: 0.8\n", encoding="utf-8")
    cfg = load_config(path)
    assert (cfg.ai_enabled, cfg.ai_jev_dir, cfg.ai_max_promo) == (True, "/m", 0.8)


@pytest.mark.parametrize("line", ["min_tech: 1.5", "max_promo: -0.1", "enabled: 3"])
def test_ai_rejects_bad_values(tmp_path, line):
    path = tmp_path / "c.yaml"
    path.write_text(f"ai:\n  {line}\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="ai\\."):
        load_config(path)

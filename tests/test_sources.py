"""Tests for the list of sources a reader can switch."""

from datetime import UTC, datetime

from ntech_builder.config import Company, Config, Feed, LabFeed
from ntech_builder.models import Story
from ntech_builder.sources import source_groups


def _story(label: str, source: str = "rss") -> Story:
    return Story(
        url="https://a.test/story",
        title="عنوان",
        summary="",
        source=source,
        section="ai",
        score=50.0,
        raw_score=50,
        first_seen=datetime(2026, 10, 9, tzinfo=UTC),
        translated=True,
        spark=[],
        change_pct=None,
        trajectory="new",
        confidence=0.0,
        velocity=0.0,
        source_label=label,
    )


def test_groups_configured_and_seen_sources():
    cfg = Config(
        sources=["github", "youtube"],
        feeds=[
            Feed("The Record", "https://a.test/1"),
            Feed("عرب هاردوير", "https://a.test/2", lang="ar"),
            Feed("ومضة", "https://a.test/3"),
        ],
        labs=[Company("OpenAI", "openai", [LabFeed("OpenAI Blog", "https://a.test/4")])],
    )
    video = _story("Matt Wolfe", source="youtube")
    other = _story("", source="reddit")

    groups = source_groups(cfg, [_story("The Record"), _story("The Record"), video, other])

    assert [(group.label, group.sources) for group in groups] == [
        ("المنصات", [("GitHub", 0), ("Reddit", 1)]),
        ("الصحافة العالمية", [("The Record", 2)]),
        ("المصادر العربية", [("عرب هاردوير", 0), ("ومضة", 0)]),
        ("المختبرات", [("OpenAI Blog", 0)]),
        ("يوتيوب", [("Matt Wolfe", 1)]),
    ]


def test_a_platform_that_names_its_feeds_has_no_switch_of_its_own():
    cfg = Config(sources=["github", "medium", "news"], feeds=[], labs=[])

    groups = source_groups(cfg, [_story("Medium: python", source="medium")])

    assert [(group.label, group.sources) for group in groups] == [
        ("المنصات", [("GitHub", 0), ("Medium: python", 1)])
    ]

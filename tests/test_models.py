"""Tests for ntech_builder.models."""

import json
from datetime import UTC, date, datetime

from ntech_builder.models import Issue, Section, Story


def make_story(**kw) -> Story:
    defaults = {
        "url": "https://example.com/story",
        "title": "A story",
        "summary": "A summary",
        "source": "github",
        "section": "ai",
        "score": 75.5,
        "raw_score": 151,
        "first_seen": datetime(2026, 10, 9, 8, 0, tzinfo=UTC),
        "translated": True,
        "spark": [10, 20, 30],
        "change_pct": 200.0,
        "trajectory": "rising",
        "confidence": 0.5,
        "velocity": 10.0,
    }
    defaults.update(kw)
    return Story(**defaults)


def test_story_roundtrip():
    story = make_story(first_seen=datetime(2026, 10, 9, 8, 30, tzinfo=UTC))
    assert Story.from_dict(story.to_dict()) == story


def test_issue_roundtrip():
    lead = make_story(url="https://example.com/lead", title="القصة الرئيسية")
    issue = Issue(
        number=3,
        date=date(2026, 10, 9),
        built_at=datetime(2026, 10, 9, 12, 0, tzinfo=UTC),
        breaking=None,
        lead=lead,
        seconds=[make_story(url="https://example.com/s1", section="security")],
        latest=[],
        radar=[],
        feature=None,
        most_engaged=[],
        dev_blogs=[],
        sections=[Section(slug="ai", name="الذكاء الاصطناعي", stories=[lead])],
    )
    restored = Issue.from_dict(json.loads(json.dumps(issue.to_dict())))
    assert restored == issue


def test_source_name():
    assert make_story(source="hackernews").source_name == "Hacker News"
    assert make_story(source="weird").source_name == "weird"

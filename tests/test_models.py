"""Tests for ntech_builder.models."""

import json
from datetime import UTC, date, datetime

from ntech_builder.models import SECTIONS, Issue, Section, Story, Video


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
        videos=[make_video()],
    )
    restored = Issue.from_dict(json.loads(json.dumps(issue.to_dict())))
    assert restored == issue


def make_video(**kw) -> Video:
    defaults = {
        "url": "https://www.youtube.com/watch?v=abc123DEF45",
        "title": "عنوان المقطع",
        "channel": "Fireship",
        "image": "https://i.ytimg.com/vi/abc123DEF45/hqdefault.jpg",
        "published": datetime(2026, 10, 8, tzinfo=UTC),
        "views": 1_800_000,
        "duration": 370,
    }
    defaults.update(kw)
    return Video(**defaults)


def test_video_roundtrip_with_missing_numbers():
    video = make_video(views=0, duration=None)
    assert Video.from_dict(json.loads(json.dumps(video.to_dict()))) == video


def test_issue_from_dict_without_videos():
    data = {
        "number": 1,
        "date": "2026-10-09",
        "built_at": "2026-10-09T12:00:00+00:00",
        "breaking": None,
        "lead": None,
        "seconds": [],
        "latest": [],
        "radar": [],
        "feature": None,
        "most_engaged": [],
        "dev_blogs": [],
        "sections": [],
    }
    assert Issue.from_dict(data).videos == []


def test_source_name():
    assert make_story(source="hackernews").source_name == "Hacker News"
    assert make_story(source="weird").source_name == "weird"


def test_sections_order_and_names():
    assert SECTIONS == [
        ("ai", "ai", "الذكاء الاصطناعي"),
        ("arabic", "arabic", "أخبار تقنية عربية"),
        ("security", "security", "الأمن الرقمي"),
        ("web", "web", "تطوير الويب"),
        ("mobile", "mobile", "تطبيقات الجوال"),
        ("hardware", "hardware", "الأجهزة والعتاد"),
        ("devops", "devops", "السحابة والبنية التحتية"),
        ("data", "data", "البيانات"),
        ("lang", "lang", "لغات البرمجة"),
        ("startups", "startups", "الشركات الناشئة والأعمال"),
        ("careers", "careers", "المسيرة المهنية"),
        (None, "misc", "منوعات تقنية"),
    ]


def test_source_label_in_to_dict():
    story = make_story(source="rss", source_label="BleepingComputer")
    assert story.to_dict()["source_label"] == "BleepingComputer"
    assert make_story().to_dict()["source_label"] == ""


def test_from_dict_without_source_label():
    data = make_story(source="rss", source_label="BleepingComputer").to_dict()
    del data["source_label"]
    story = Story.from_dict(data)
    assert story.source_label == ""


def test_source_name_prefers_source_label():
    labelled = make_story(source="rss", source_label="BleepingComputer")
    assert labelled.source_name == "BleepingComputer"
    assert make_story(source="rss").source_name == "RSS"

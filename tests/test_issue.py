"""Tests for ntech_builder.issue."""

import json
from datetime import UTC, date, datetime, timedelta, timezone

import pytest
from conftest import make_item
from trend_radar.models import SourceType

from ntech_builder.config import Config
from ntech_builder.curate import assign_section, clean_summary, curate, is_arabic
from ntech_builder.history import History
from ntech_builder.issue import (
    assemble,
    freeze_if_needed,
    issue_number,
    load_archive,
    save_current,
    to_story,
    to_video,
)
from ntech_builder.models import Issue

RIYADH = timezone(timedelta(hours=3))
NOW = datetime(2026, 10, 9, 12, 0, tzinfo=RIYADH)
TODAY = date(2026, 10, 9)


def curated_fixture(fixture_items):
    # Spam defaults are disabled so the fixture's high-scoring GitHub items stay
    # in play; these tests target issue assembly, not filtering.
    config = Config(spam_patterns=[], github_repo_spam=[])
    history = History()
    for item in fixture_items:
        history.record(item.url, item.score, NOW)
    kept, _drops = curate(fixture_items, config, history, NOW)
    return kept, history


def fixture_issue(fixture_items):
    kept, history = curated_fixture(fixture_items)
    return assemble(kept, history, 1, TODAY, NOW)


def curated(items):
    return curate(items, Config(min_score=0), History(), NOW)[0]


def hourly_history(url_scores: dict[str, list[int]]) -> History:
    history = History()
    for url, scores in url_scores.items():
        for index, value in enumerate(scores):
            hours_ago = len(scores) - 1 - index
            history.record(url, value, NOW - timedelta(hours=hours_ago))
    return history


def test_to_story_fields():
    history = History()
    item = make_item(
        title="إطار عمل عربي جديد",
        url="https://example.com/kit",
        score=42,
        description="<p>تفاصيل   المشروع</p>",
    )
    history.record(item.url, 10, NOW - timedelta(hours=2))
    history.record(item.url, 20, NOW - timedelta(hours=1))
    history.record(item.url, 40, NOW)
    item.extra["editorial_score"] = 77.5
    item.extra["section"] = "ai"
    story = to_story(item, history)
    assert story.url == item.url
    assert story.score == 77.5
    assert story.section == "ai"
    assert story.raw_score == 42
    assert story.source == "github"
    assert story.source_name == "GitHub"
    assert story.translated is True
    assert story.summary == "تفاصيل المشروع"
    assert story.first_seen == NOW - timedelta(hours=2)
    assert story.spark == [10, 20, 40]
    assert story.change_pct == 300.0
    assert story.trajectory == "rising"
    assert story.velocity == 20.0
    assert story.confidence == pytest.approx(3 / 8)


def test_to_story_fallbacks():
    item = make_item(title="Plain project", score=5)
    item.extra["editorial_score"] = 0.0
    story = to_story(item, History())
    assert story.score == 0.0
    assert story.first_seen == item.fetched_at
    assert story.spark == []
    assert story.change_pct is None
    assert story.trajectory == "new"
    assert story.section == assign_section(item)


def test_to_story_sets_source_label_from_feed():
    item = make_item(
        source=SourceType.RSS,
        title="Feed story",
        extra={"feed": "BleepingComputer"},
    )
    item.extra["editorial_score"] = 50.0
    story = to_story(item, History())
    assert story.source_label == "BleepingComputer"
    assert story.source_name == "BleepingComputer"


def test_to_story_without_feed_label_falls_back():
    item = make_item(title="Repo story")
    item.extra["editorial_score"] = 50.0
    story = to_story(item, History())
    assert story.source_label == ""
    assert story.source_name == "GitHub"


def test_to_story_native_arabic_is_translated():
    item = make_item(source=SourceType.RSS, title="Plain Latin title", extra={"lang": "ar"})
    item.extra["editorial_score"] = 50.0
    story = to_story(item, History())
    assert story.translated is True


def test_slots_unique(fixture_items):
    issue = fixture_issue(fixture_items)
    urls = [story.url for story in issue.seconds + issue.most_engaged + issue.dev_blogs]
    for story in (issue.breaking, issue.lead, issue.feature):
        if story:
            urls.append(story.url)
    assert len(urls) == len(set(urls))


def test_lead_requires_translation(fixture_items):
    kept, _history = curated_fixture(fixture_items)
    issue = fixture_issue(fixture_items)
    expected = next(
        item for item in kept if is_arabic(item.title) and clean_summary(item.description)
    )
    assert not is_arabic(kept[0].title)
    assert issue.lead is not None
    assert issue.lead.url == expected.url
    assert issue.lead.url != kept[0].url
    assert issue.lead.translated is True
    assert issue.lead.summary


def test_seconds_distinct_sections(fixture_items):
    issue = fixture_issue(fixture_items)
    assert len(issue.seconds) == 3
    sections = [story.section for story in issue.seconds]
    assert len(set(sections)) == 3
    assert issue.lead.section not in sections


def test_no_breaking_without_viral(fixture_items):
    issue = fixture_issue(fixture_items)
    assert issue.breaking is None


def test_breaking_needs_relative_growth():
    slow = make_item(title="Slow burner project", score=5000, description="Steady tool")
    fast = make_item(title="Explosive project", score=100, description="Explosive tool")
    history = hourly_history(
        {
            slow.url: [1000, 1000, 1000, 1050, 1200],
            fast.url: [100, 300, 600, 1000, 1500],
        }
    )
    only_slow = assemble(curated([slow]), history, 1, TODAY, NOW)
    assert only_slow.breaking is None
    both = assemble(curated([slow, fast]), history, 1, TODAY, NOW)
    assert both.breaking is not None
    assert both.breaking.url == fast.url


def test_radar_ranked_by_change_pct():
    calm = make_item(title="Calm giant repo", score=5000)
    mid = make_item(title="Middle mover repo", score=300)
    hot = make_item(title="Rising star repo", score=100)
    history = hourly_history(
        {
            calm.url: [100, 100, 100, 100, 103],
            mid.url: [100, 100, 100, 100, 140],
            hot.url: [100, 100, 100, 100, 180],
        }
    )
    kept = curated([calm, mid, hot])
    issue = assemble(kept, history, 1, TODAY, NOW)
    assert [story.url for story in issue.radar] == [hot.url, mid.url, calm.url]


def test_empty_input():
    issue = assemble([], History(), 7, TODAY, NOW)
    assert issue.number == 7
    assert issue.date == TODAY
    assert issue.built_at == NOW
    assert issue.breaking is None
    assert issue.lead is None
    assert issue.feature is None
    assert issue.seconds == []
    assert issue.latest == []
    assert issue.radar == []
    assert issue.most_engaged == []
    assert issue.dev_blogs == []
    assert issue.sections == []


def test_freeze_once(tmp_path):
    data_dir = tmp_path / "data"
    issue = assemble([], History(), 4, date(2026, 10, 8), NOW)
    save_current(data_dir, issue)
    frozen = freeze_if_needed(data_dir, TODAY)
    assert frozen == issue
    archive = data_dir / "issues" / "2026-10-08.json"
    assert archive.exists()
    assert not (data_dir / "current.json").exists()
    assert Issue.from_dict(json.loads(archive.read_text(encoding="utf-8"))) == issue
    save_current(data_dir, issue)
    assert freeze_if_needed(data_dir, TODAY) is None
    assert Issue.from_dict(json.loads(archive.read_text(encoding="utf-8"))) == issue
    assert not (data_dir / "current.json").exists()


def test_no_freeze_same_day(tmp_path):
    data_dir = tmp_path / "data"
    issue = assemble([], History(), 1, TODAY, NOW)
    save_current(data_dir, issue)
    assert freeze_if_needed(data_dir, TODAY) is None
    assert (data_dir / "current.json").exists()


def test_numbering(tmp_path):
    issues_dir = tmp_path / "issues"
    assert issue_number(issues_dir) == 1
    issues_dir.mkdir()
    assert issue_number(issues_dir) == 1
    (issues_dir / "2026-10-07.json").write_text("{}", encoding="utf-8")
    (issues_dir / "2026-10-08.json").write_text("{}", encoding="utf-8")
    assert issue_number(issues_dir) == 3


def test_save_current_writes_utf8(tmp_path):
    data_dir = tmp_path / "data"
    item = make_item(title="مشروع عربي", description="وصف")
    item.extra["editorial_score"] = 50.0
    item.extra["section"] = "misc"
    issue = assemble([item], History(), 1, TODAY, NOW)
    save_current(data_dir, issue)
    text = (data_dir / "current.json").read_text(encoding="utf-8")
    assert "مشروع عربي" in text
    assert text.startswith('{\n "')
    assert Issue.from_dict(json.loads(text)) == issue


def test_load_archive_newest_first(tmp_path):
    data_dir = tmp_path / "data"
    for day in (7, 9, 8):
        save_current(data_dir, assemble([], History(), 1, date(2026, 10, day), NOW))
        freeze_if_needed(data_dir, date(2026, 10, day + 1))
    archive = load_archive(data_dir / "issues")
    assert [issue.date for issue in archive] == [
        date(2026, 10, 9),
        date(2026, 10, 8),
        date(2026, 10, 7),
    ]
    assert load_archive(tmp_path / "missing") == []


def test_to_video_fields():
    item = make_item(
        source=SourceType.YOUTUBE,
        url="https://www.youtube.com/watch?v=abc123DEF45",
        title="نموذج جديد يتفوق",
        score=1_800_000,
        extra={"feed": "Fireship", "published": "2026-10-08T00:00:00+00:00", "duration": 370},
    )
    video = to_video(item)
    assert video.url == item.url
    assert video.title == "نموذج جديد يتفوق"
    assert video.channel == "Fireship"
    assert video.image == "https://i.ytimg.com/vi/abc123DEF45/hqdefault.jpg"
    assert video.published == datetime(2026, 10, 8, tzinfo=UTC)
    assert video.views == 1_800_000
    assert video.duration == 370


def test_assemble_carries_videos(fixture_items):
    history = History()
    kept, _drops = curate(fixture_items, Config(spam_patterns=[], github_repo_spam=[]), history, NOW)
    video = make_item(
        source=SourceType.YOUTUBE,
        url="https://www.youtube.com/watch?v=abc123DEF45",
        extra={"feed": "Fireship", "published": "2026-10-08T00:00:00+00:00"},
    )
    issue = assemble(kept, history, 1, TODAY, NOW, videos=[video])
    assert [v.url for v in issue.videos] == [video.url]


def test_lead_prefers_a_story_with_an_editorial_picture(fixture_items):
    items = [
        make_item(source=SourceType.GITHUB, title="مستودع جديد", description="وصف المستودع"),
        make_item(source=SourceType.HACKERNEWS, title="خبر بلا صورة", description="وصف الخبر"),
        make_item(source=SourceType.RSS, title="خبر بصورة", description="وصف مصور"),
    ]
    for score, item in zip((90.0, 80.0, 70.0), items, strict=True):
        item.extra.update({"editorial_score": score, "section": "ai"})
    items[2].extra["image"] = "https://cdn.test/a.jpg"

    issue = assemble(items, History(), 1, date(2026, 10, 9), datetime.now(UTC))

    assert issue.lead.url == items[2].url


def test_entries_without_engagement_numbers_have_no_momentum():
    item = make_item(source=SourceType.RSS, score=0)
    item.extra["editorial_score"] = 50.0
    history = History()
    now = datetime.now(UTC)
    for hours, score in ((9, 4), (6, 4), (3, 0)):
        history.record(item.url, score, now - timedelta(hours=hours))

    story = to_story(item, history)

    assert (story.spark, story.change_pct, story.trajectory) == ([], None, "new")


def test_rising_list_never_shows_a_falling_story():
    now = datetime.now(UTC)
    history = History()
    items = []
    for title, scores in (("هابط", (90, 60, 30)), ("صاعد", (10, 20, 40))):
        item = make_item(source=SourceType.HACKERNEWS, title=title, score=scores[-1])
        item.extra.update({"editorial_score": 50.0, "section": "ai"})
        for hours, score in zip((9, 6, 3), scores, strict=True):
            history.record(item.url, score, now - timedelta(hours=hours))
        items.append(item)

    issue = assemble(items, history, 1, date(2026, 10, 9), now)

    assert [story.title for story in issue.radar] == ["صاعد"]


def test_lead_passes_over_a_picture_too_small_for_the_cover():
    items = []
    for score, (title, width) in zip((90.0, 80.0), (("خبر أول", 640), ("خبر ثان", 1600)), strict=True):
        item = make_item(source=SourceType.RSS, title=title, description="وصف الخبر")
        item.extra.update(
            editorial_score=score, section="ai", image=f"https://cdn.test/{width}.jpg", image_width=width
        )
        items.append(item)

    issue = assemble(items, History(), 1, date(2026, 10, 9), datetime.now(UTC))

    assert issue.lead.title == "خبر ثان"
    assert issue.lead.image_width == 1600

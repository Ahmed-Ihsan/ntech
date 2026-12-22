"""Assemble curated items into the daily issue and manage the issue archive."""

import json
from datetime import date, datetime
from pathlib import Path

from trend_radar.models import IntelItem

from ntech_builder.curate import assign_section, clean_summary, extract_image, is_arabic
from ntech_builder.history import History, momentum
from ntech_builder.models import SECTIONS, Issue, Section, Story, Video

# classify_trajectory calls a spike "viral" on absolute score growth, which
# view-count sources clear every run; relative growth is what readers mean.
BREAKING_MIN_CONFIDENCE = 0.6
BREAKING_MIN_CHANGE_PCT = 50.0
SECONDS_COUNT = 3
LATEST_COUNT = 5
RADAR_COUNT = 5
ENGAGED_COUNT = 5
DEV_BLOGS_COUNT = 4
FEATURE_SOURCES = {"arxiv", "github"}
FEATURE_MIN_SUMMARY = 120
DEV_BLOG_SOURCES = {"devto", "medium", "lobsters"}
# Their pictures are generated cards or video frames, not editorial photography.
NOT_EDITORIAL_PICTURES = {"github", "youtube"}
# A picture only decides between stories that already rank near the top.
LEAD_PICTURE_POOL = 10
# The cover runs the picture large; anything narrower would look soft there.
COVER_MIN_WIDTH = 900


def to_story(item: IntelItem, history: History) -> Story:
    # Feed entries carry no engagement numbers, so there is nothing to chart.
    wave = momentum(history.points(item.url) if item.score else [])
    return Story(
        url=item.url,
        title=item.title,
        summary=clean_summary(item.description),
        source=item.source.value,
        section=item.extra.get("section") or assign_section(item),
        score=item.extra["editorial_score"],
        raw_score=item.score,
        first_seen=history.first_seen(item.url) or item.fetched_at,
        translated=is_arabic(item.title) or item.extra.get("lang") == "ar",
        source_label=str(item.extra.get("feed", "")),
        image=extract_image(item),
        image_width=int(item.extra.get("image_width", 0)),
        spark=wave.spark,
        change_pct=wave.change_pct,
        trajectory=wave.trajectory,
        confidence=wave.confidence,
        velocity=wave.velocity,
    )


def to_video(item: IntelItem) -> Video:
    duration = item.extra.get("duration")
    return Video(
        url=item.url,
        title=item.title,
        channel=str(item.extra.get("feed") or item.author),
        image=extract_image(item),
        published=datetime.fromisoformat(str(item.extra["published"])),
        views=int(item.score or 0),
        duration=int(duration) if duration else None,
    )


def assemble(
    items: list[IntelItem],
    history: History,
    number: int,
    today: date,
    now: datetime,
    videos: list[IntelItem] | None = None,
) -> Issue:
    stories = [to_story(item, history) for item in items]

    breaking = next(
        (
            story
            for story in stories
            if story.trajectory == "viral"
            and story.confidence >= BREAKING_MIN_CONFIDENCE
            and story.change_pct is not None
            and story.change_pct >= BREAKING_MIN_CHANGE_PCT
        ),
        None,
    )
    used = {breaking.url} if breaking else set()

    candidates = [
        story for story in stories if story.url not in used and story.translated and story.summary
    ]
    lead = next(
        (
            story
            for story in candidates[:LEAD_PICTURE_POOL]
            if story.image
            and story.source not in NOT_EDITORIAL_PICTURES
            and not 0 < story.image_width < COVER_MIN_WIDTH
        ),
        candidates[0] if candidates else None,
    )
    if lead:
        used.add(lead.url)

    taken_sections = {lead.section} if lead else set()
    seconds: list[Story] = []
    for story in stories:
        if len(seconds) == SECONDS_COUNT:
            break
        if story.url in used or story.section in taken_sections:
            continue
        seconds.append(story)
        taken_sections.add(story.section)
        used.add(story.url)

    latest = sorted(stories, key=lambda story: story.first_seen, reverse=True)[:LATEST_COUNT]

    radar = sorted(
        (
            story
            for story in stories
            if story.change_pct is not None and story.change_pct > 0 and len(story.spark) >= 3
        ),
        key=lambda story: story.change_pct,
        reverse=True,
    )[:RADAR_COUNT]
    if len(radar) < RADAR_COUNT:
        in_radar = {story.url for story in radar}
        for story in stories:
            if len(radar) == RADAR_COUNT:
                break
            falling = story.change_pct is not None and story.change_pct < 0
            if story.url not in in_radar and not falling:
                radar.append(story)
                in_radar.add(story.url)

    feature = next(
        (
            story
            for story in stories
            if story.url not in used
            and story.source in FEATURE_SOURCES
            and len(story.summary) >= FEATURE_MIN_SUMMARY
        ),
        None,
    )
    if feature:
        used.add(feature.url)

    most_engaged: list[Story] = []
    for story in stories:
        if len(most_engaged) == ENGAGED_COUNT:
            break
        if story.url not in used:
            most_engaged.append(story)
            used.add(story.url)

    dev_blogs: list[Story] = []
    for story in stories:
        if len(dev_blogs) == DEV_BLOGS_COUNT:
            break
        if story.url not in used and story.source in DEV_BLOG_SOURCES:
            dev_blogs.append(story)
            used.add(story.url)

    sections = []
    for _topic, slug, name in SECTIONS:
        members = sorted(
            (story for story in stories if story.section == slug),
            key=lambda story: story.score,
            reverse=True,
        )
        if members:
            sections.append(Section(slug=slug, name=name, stories=members))

    return Issue(
        number=number,
        date=today,
        built_at=now,
        breaking=breaking,
        lead=lead,
        seconds=seconds,
        latest=latest,
        radar=radar,
        feature=feature,
        most_engaged=most_engaged,
        dev_blogs=dev_blogs,
        sections=sections,
        videos=[to_video(item) for item in videos or []],
    )


def save_current(data_dir: Path, issue: Issue) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    text = json.dumps(issue.to_dict(), ensure_ascii=False, indent=1)
    (data_dir / "current.json").write_text(text, encoding="utf-8")


def freeze_if_needed(data_dir: Path, today: date) -> Issue | None:
    current_path = data_dir / "current.json"
    if not current_path.exists():
        return None
    current = Issue.from_dict(json.loads(current_path.read_text(encoding="utf-8")))
    if current.date >= today:
        return None
    issues_dir = data_dir / "issues"
    frozen_path = issues_dir / f"{current.date.isoformat()}.json"
    if frozen_path.exists():
        current_path.unlink()
        return None
    issues_dir.mkdir(parents=True, exist_ok=True)
    frozen_path.write_text(json.dumps(current.to_dict(), ensure_ascii=False, indent=1), "utf-8")
    current_path.unlink()
    return current


def issue_number(issues_dir: Path) -> int:
    if not issues_dir.is_dir():
        return 1
    return sum(1 for path in issues_dir.glob("*.json") if path.is_file()) + 1


def load_archive(issues_dir: Path) -> list[Issue]:
    if not issues_dir.is_dir():
        return []
    issues = [
        Issue.from_dict(json.loads(path.read_text(encoding="utf-8")))
        for path in issues_dir.glob("*.json")
        if path.is_file()
    ]
    issues.sort(key=lambda issue: issue.date, reverse=True)
    return issues

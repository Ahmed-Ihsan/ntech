"""Decide where each story of an issue appears on the front page.

The page is composed like a magazine: a cover, a few pictured stories, short items
from the communities, one block per department, and a list of repositories.
"""

import re
from dataclasses import dataclass, field

from ntech_builder.curate import is_arabic
from ntech_builder.models import Issue, Section, Story, Video

COVER_LINES = 3
TOP_COUNT = 4
BRIEFS_COUNT = 8
REPOS_COUNT = 6
RISING_COUNT = 5
RISING_MIN = 3
VIDEOS_COUNT = 4
# A department shows a lead and four more; with fewer than three it reads as empty.
DEPARTMENT_SIZE = 5
DEPARTMENT_MIN = 3
# Links shared by developers, mostly short notes rather than reported stories.
BRIEF_SOURCES = {"hackernews", "lobsters", "devto", "reddit", "medium"}
_REPO_NAME_RE = re.compile(r"^[\w.-]+/[\w.-]+$")


@dataclass
class Department:
    slug: str
    name: str
    lead: Story
    rest: list[Story]
    total: int
    layout: str  # "split": one large story beside a list; "trio": three side by side


@dataclass
class FrontPage:
    cover: Story | None
    cover_lines: list[Story] = field(default_factory=list)
    top: list[Story] = field(default_factory=list)
    rising: list[Story] = field(default_factory=list)
    briefs: list[Story] = field(default_factory=list)
    departments: list[Department] = field(default_factory=list)
    also: list[Section] = field(default_factory=list)
    repos: list[Story] = field(default_factory=list)
    videos: list[Video] = field(default_factory=list)


def is_repository(story: Story) -> bool:
    """A GitHub project titled by its name, which reads as a listing, not a headline."""
    return story.source == "github" and bool(_REPO_NAME_RE.match(story.title))


def _spread(candidates: list[Story], count: int, used: set[str], avoid: set[str]) -> list[Story]:
    """Up to count unused stories, one per section first, then by rank."""
    chosen: list[Story] = []
    taken = set(avoid)
    for distinct in (True, False):
        for story in candidates:
            if len(chosen) == count:
                return chosen
            if story.url in used or (distinct and story.section in taken):
                continue
            chosen.append(story)
            used.add(story.url)
            taken.add(story.section)
    return chosen


def _department(section: Section, pool: list[Story], index: int) -> Department:
    # A lead without a picture leaves a hole beside the list, so the picture counts first.
    pictured_pool = [story for story in pool if story.picture]
    lead = next(
        (story for story in pictured_pool if is_arabic(story.summary)),
        pictured_pool[0] if pictured_pool else pool[0],
    )
    rest = [story for story in pool if story is not lead][: DEPARTMENT_SIZE - 1]
    pictures = sum(bool(story.picture) for story in [lead, *rest])
    layout = "trio" if index % 2 and pictures >= 3 else "split"
    return Department(section.slug, section.name, lead, rest, len(section.stories), layout)


def page_urls(front: FrontPage, breaking: Story | None) -> set[str]:
    """Every story the front page already shows."""
    stories = [front.cover, breaking, *front.cover_lines, *front.top, *front.rising]
    stories += [*front.briefs, *front.repos]
    for department in front.departments:
        stories += [department.lead, *department.rest]
    for section in front.also:
        stories += section.stories
    return {story.url for story in stories if story}


def front_page(issue: Issue) -> FrontPage:
    unique = {story.url: story for section in issue.sections for story in section.stories}
    ranked = sorted(unique.values(), key=lambda story: story.score, reverse=True)
    ordinary = [story for story in ranked if not is_repository(story)]

    cover = issue.lead or next((story for story in ordinary if story.translated), None)
    page = FrontPage(cover=cover)
    used = {cover.url} if cover else set()

    translated = [story for story in ordinary if story.translated]
    page.cover_lines = _spread(translated, COVER_LINES, used, {cover.section} if cover else set())
    pictured = [story for story in translated if story.picture]
    page.top = _spread(pictured, TOP_COUNT, used, set())

    rising = [
        story
        for story in issue.radar
        if story.change_pct is not None and story.change_pct > 0 and len(story.spark) >= 3
    ][:RISING_COUNT]
    page.rising = rising if len(rising) >= RISING_MIN else []
    # The briefs sit beside the rising list; a story in both reads as a mistake.
    beside = used | {story.url for story in page.rising}
    page.briefs = [
        story for story in ordinary if story.source in BRIEF_SOURCES and story.url not in beside
    ][:BRIEFS_COUNT]
    used.update(story.url for story in page.briefs)
    page.repos = sorted(
        (story for story in ranked if is_repository(story) and story.url not in used),
        key=lambda story: story.raw_score,
        reverse=True,
    )[:REPOS_COUNT]

    for section in issue.sections:
        pool = [
            story for story in section.stories if story.url not in used and not is_repository(story)
        ]
        if len(pool) >= DEPARTMENT_MIN:
            page.departments.append(_department(section, pool, len(page.departments)))
        elif pool:
            page.also.append(Section(slug=section.slug, name=section.name, stories=pool))

    page.videos = sorted(issue.videos, key=lambda video: video.views, reverse=True)[:VIDEOS_COUNT]
    return page

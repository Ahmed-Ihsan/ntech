from datetime import UTC, date, datetime

from ntech_builder.layout import front_page, is_repository, page_urls
from ntech_builder.models import Issue, Section, Story, Video

NOW = datetime(2026, 10, 9, tzinfo=UTC)


def story(slug: str, n: int, **kw) -> Story:
    fields = {
        "url": f"https://example.com/{slug}/{n}",
        "title": f"خبر {slug} {n}",
        "summary": "وصف تجريبي للقصة.",
        "source": "rss",
        "section": slug,
        "score": 100.0 - n,
        "raw_score": 0,
        "first_seen": NOW,
        "translated": True,
        "spark": [],
        "change_pct": None,
        "trajectory": "new",
        "confidence": 0.0,
        "velocity": 0.0,
        "image": f"https://cdn.test/{slug}-{n}.jpg",
    }
    return Story(**{**fields, **kw})


def issue(sections: dict[str, list[Story]], **kw) -> Issue:
    fields = {
        "number": 1,
        "date": date(2026, 10, 9),
        "built_at": NOW,
        "breaking": None,
        "lead": next((stories[0] for stories in sections.values() if stories), None),
        "seconds": [],
        "latest": [],
        "radar": [],
        "feature": None,
        "most_engaged": [],
        "dev_blogs": [],
        "sections": [Section(slug=s, name=s.upper(), stories=list(v)) for s, v in sections.items()],
    }
    return Issue(**{**fields, **kw})


def placed(page) -> list[str]:
    """Every story on the page outside the rising list, which ranks stories again."""
    stories = [page.cover, *page.cover_lines, *page.top, *page.briefs, *page.repos]
    for department in page.departments:
        stories += [department.lead, *department.rest]
    for section in page.also:
        stories += section.stories
    return [item.url for item in stories]


def test_cover_takes_the_lead_and_lines_from_other_sections():
    page = front_page(issue({s: [story(s, n) for n in range(4)] for s in ("ai", "web", "data", "lang")}))

    assert page.cover.url == "https://example.com/ai/0"
    assert len(page.cover_lines) == 3
    assert {line.section for line in page.cover_lines} == {"web", "data", "lang"}


def test_no_story_is_placed_twice():
    sections = {s: [story(s, n) for n in range(9)] for s in ("ai", "web", "data", "lang")}
    sections["web"][1].source = "lobsters"

    urls = placed(front_page(issue(sections)))

    assert len(urls) == len(set(urls))


def test_top_stories_all_have_pictures():
    sections = {s: [story(s, n, image="") for n in range(3)] for s in ("ai", "web")}
    for n in range(3, 6):
        sections["ai"].append(story("ai", n))

    page = front_page(issue(sections))

    assert [item.picture for item in page.top] == [f"https://cdn.test/ai-{n}.jpg" for n in (3, 4, 5)]


def test_repositories_have_their_own_list_ordered_by_stars():
    repos = [
        story("lang", n, source="github", title=f"owner/repo{n}", raw_score=stars)
        for n, stars in enumerate((10, 900, 50))
    ]
    page = front_page(issue({"ai": [story("ai", n) for n in range(4)], "lang": repos}))

    assert [item.title for item in page.repos] == ["owner/repo1", "owner/repo2", "owner/repo0"]
    assert all(department.slug != "lang" for department in page.departments)
    assert is_repository(repos[0])
    assert not is_repository(story("ai", 1, source="github", title="أداة جديدة للمطورين"))


def test_community_links_are_briefs_and_thin_sections_are_grouped():
    sections = {
        "ai": [story("ai", n, image="") for n in range(12)],
        "web": [story("web", n, image="") for n in range(2)],
        "misc": [story("misc", n, image="", source="hackernews") for n in range(3)],
    }

    page = front_page(issue(sections))

    assert [item.section for item in page.briefs] == ["misc", "misc"]
    assert [department.slug for department in page.departments] == ["ai"]
    assert "web" in [section.slug for section in page.also]
    lead = page.departments[0]
    assert len(lead.rest) == 4 and lead.total == 12


def test_departments_with_pictures_alternate_between_two_layouts():
    sections = {s: [story(s, n) for n in range(12)] for s in ("ai", "web", "data")}

    layouts = [department.layout for department in front_page(issue(sections)).departments]

    assert layouts == ["split", "trio", "split"]


def test_rising_needs_three_rising_stories():
    climbing = [story("ai", n, spark=[1, 2, 3], change_pct=50.0) for n in range(3)]
    falling = story("ai", 7, spark=[3, 2, 1], change_pct=-50.0)

    full = front_page(issue({"ai": climbing}, radar=[*climbing, falling]))
    thin = front_page(issue({"ai": climbing}, radar=climbing[:2]))

    assert full.rising == climbing
    assert thin.rising == []


def test_most_viewed_videos_first_and_empty_issue_is_safe():
    videos = [
        Video(f"https://youtu.be/{n}", f"v{n}", "c", "", NOW, views, 60)
        for n, views in enumerate((5, 50, 1, 9, 7))
    ]

    page = front_page(issue({}, videos=videos))

    assert [video.views for video in page.videos] == [50, 9, 7, 5]
    assert page.cover is None and page.departments == [] and page.top == []


def test_briefs_skip_what_is_already_rising():
    hot = [
        story("misc", n, source="hackernews", translated=False, spark=[1, 2, 3], change_pct=50.0)
        for n in range(3)
    ]
    quiet = story("misc", 9, source="hackernews", translated=False)

    page = front_page(issue({"misc": [*hot, quiet]}, radar=hot, lead=story("web", 0)))

    assert page.rising == hot
    assert [item.url for item in page.briefs] == [quiet.url]


def test_a_department_leads_with_a_picture_before_a_summary():
    pool = [
        story("ai", 1, image="", translated=False),
        story("ai", 2, summary="An English summary.", translated=False),
        story("ai", 3, image="", translated=False),
    ]

    page = front_page(issue({"ai": pool}, lead=story("web", 0)))

    assert page.departments[0].lead.url == pool[1].url


def test_page_urls_covers_every_place_a_story_can_appear():
    sections = {
        "ai": [story("ai", n) for n in range(12)],
        "security": [story("security", n) for n in range(6)],
        "web": [story("web", n, source="hackernews") for n in range(2)],
        "devops": [story("devops", n, source="github", title=f"owner/repo{n}") for n in range(2)],
        "data": [story("data", 0)],
    }
    built = issue(sections)
    page = front_page(built)
    breaking = story("misc", 99)

    urls = page_urls(page, breaking)

    expected = {breaking.url, page.cover.url}
    for group in (page.cover_lines, page.top, page.rising, page.briefs, page.repos):
        expected |= {item.url for item in group}
    for department in page.departments:
        expected |= {item.url for item in [department.lead, *department.rest]}
    for section in page.also:
        expected |= {item.url for item in section.stories}
    assert urls == expected
    assert page.departments and page.repos
    assert page_urls(front_page(issue({})), None) == set()

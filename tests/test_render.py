"""Tests for ntech_builder.render and ntech_builder.feed."""

from datetime import UTC, date, datetime, timedelta, timezone
from html.parser import HTMLParser
from xml.etree import ElementTree as ET

import jinja2
import pytest
from trend_radar.models import IntelItem

from ntech_builder import render
from ntech_builder.config import Config
from ntech_builder.curate import curate
from ntech_builder.feed import build_feed
from ntech_builder.history import History
from ntech_builder.issue import assemble
from ntech_builder.labs import LabEntry
from ntech_builder.models import Issue, Section, Story, Video
from ntech_builder.render import (
    excerpt,
    format_duration,
    format_stars,
    format_views,
    render_site,
    spark_points,
)

RIYADH = timezone(timedelta(hours=3))
NOW = datetime(2026, 10, 9, 12, 0, tzinfo=RIYADH)
TODAY = date(2026, 10, 9)


def build_issue(items: list[IntelItem]) -> Issue:
    """Assemble an issue where a few items carry a 4-point history."""
    history = History()
    for offset, item in enumerate(items):
        history.record(item.url, item.score, NOW)
        if offset < 6:
            history.record(item.url, max(1, item.score - 50), NOW - timedelta(hours=9))
            history.record(item.url, max(1, item.score - 25), NOW - timedelta(hours=6))
            history.record(item.url, max(1, item.score - 10), NOW - timedelta(hours=3))
    kept, _drops = curate(items, Config(), history, NOW)
    return assemble(kept, history, 41, TODAY, NOW)


def synthetic_story(
    url: str, title: str, section: str, translated: bool = True, summary: str = "وصف تجريبي للقصة"
) -> Story:
    return Story(
        url=url,
        title=title,
        summary=summary,
        source="github",
        section=section,
        score=50.0,
        raw_score=50,
        first_seen=NOW,
        translated=translated,
        spark=[],
        change_pct=None,
        trajectory="new",
        confidence=0.0,
        velocity=0.0,
    )


@pytest.fixture
def issue(fixture_items):
    return build_issue(fixture_items)


@pytest.fixture
def site(tmp_path, issue):
    out = tmp_path / "site"
    render_site(out, issue, [], Config(), {})
    return out


class LinkCollector(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag != "a":
            return
        href = dict(attrs).get("href", "")
        if href.startswith("http"):
            self.links.append(dict(attrs))


def issue_urls(issue: Issue) -> set[str]:
    urls = set()
    for slot in (issue.breaking, issue.lead, issue.feature):
        if slot:
            urls.add(slot.url)
    for story in issue.seconds + issue.latest + issue.radar + issue.most_engaged + issue.dev_blogs:
        urls.add(story.url)
    for section in issue.sections:
        urls.update(story.url for story in section.stories)
    return urls


def test_writes_pages(site, issue):
    assert (site / "index.html").is_file()
    assert (site / "archive.html").is_file()
    assert (site / "feed.xml").is_file()
    assert (site / "static" / "styles.css").is_file()
    assert (site / "static" / "app.js").is_file()
    for section in issue.sections:
        assert (site / "sections" / f"{section.slug}.html").is_file()


def test_external_links_from_items(site, issue):
    collector = LinkCollector()
    collector.feed((site / "index.html").read_text(encoding="utf-8"))
    assert collector.links
    known = issue_urls(issue)
    for attrs in collector.links:
        assert attrs["href"] in known
        assert "noopener" in attrs.get("rel", "")


def test_escapes_titles(tmp_path, issue):
    section = issue.sections[0]
    issue.sections[0].stories.insert(
        0, synthetic_story("https://example.com/xss", "<script>alert(1)</script>", section.slug)
    )
    out = tmp_path / "site"
    render_site(out, issue, [], Config(), {})
    html = (out / "index.html").read_text(encoding="utf-8")
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "<script>alert" not in html


def test_untranslated_marked_ltr(tmp_path, issue):
    section = issue.sections[0]
    issue.sections[0].stories.insert(
        0,
        synthetic_story("https://example.com/en", "Plain English Title", section.slug, translated=False),
    )
    out = tmp_path / "site"
    render_site(out, issue, [], Config(), {})
    html = (out / "index.html").read_text(encoding="utf-8")
    assert '<span lang="en" dir="ltr">Plain English Title</span>' in html
    section_html = (out / "sections" / f"{section.slug}.html").read_text(encoding="utf-8")
    assert '<span lang="en" dir="ltr">Plain English Title</span>' in section_html


def test_story_without_history_has_no_chart_or_badge(tmp_path, issue):
    target = issue.sections[0].stories[0]
    target.spark = []
    target.change_pct = None
    out = tmp_path / "site"
    render_site(out, issue, [], Config(), {})
    html = (out / "index.html").read_text(encoding="utf-8")
    marker = f'href="{target.url}"'
    pos = 0
    cards = []
    while True:
        start = html.find(marker, pos)
        if start == -1:
            break
        pos = start + 1
        open_tag = html.rindex("<article", 0, start)
        if "</article>" in html[open_tag:start]:
            continue
        end = html.index("</article>", start)
        cards.append(html[open_tag : end + len("</article>")])
    assert cards
    for card in cards:
        assert "data-spark" not in card
        assert 'class="mo' not in card


def test_mixed_language_story(tmp_path, issue):
    section = issue.sections[0]
    issue.sections[0].stories.insert(
        0,
        synthetic_story(
            "https://example.com/mixed",
            "عنوان عربي بالكامل",
            section.slug,
            summary="Plain English summary text",
        ),
    )
    out = tmp_path / "site"
    render_site(out, issue, [], Config(), {})
    html = (out / "index.html").read_text(encoding="utf-8")
    assert ">عنوان عربي بالكامل</a>" in html
    assert '<span lang="en" dir="ltr">عنوان عربي بالكامل</span>' not in html
    # An Arabic magazine prints no English prose; the headline stands on its own.
    assert "Plain English summary text" not in html


def test_source_label_shown_on_cards(tmp_path, issue):
    section = issue.sections[0]
    story = synthetic_story(
        "https://example.com/feed", "عنوان من تغذية خارجية", section.slug
    )
    story.source_label = "BleepingComputer"
    section.stories.insert(0, story)
    issue.seconds.insert(0, story)
    out = tmp_path / "site"
    render_site(out, issue, [], Config(), {})
    html = (out / "index.html").read_text(encoding="utf-8")
    assert "عبر BleepingComputer" in html
    section_html = (out / "sections" / f"{section.slug}.html").read_text(encoding="utf-8")
    assert "عبر BleepingComputer" in section_html


def test_atomic_on_failure(tmp_path, monkeypatch, issue):
    out = tmp_path / "site"
    out.mkdir()
    (out / "index.html").write_text("OLD", encoding="utf-8")
    original = jinja2.Environment.get_template

    def failing(self, name, *args, **kwargs):
        if name == "archive.html":
            raise RuntimeError("boom")
        return original(self, name, *args, **kwargs)

    monkeypatch.setattr("jinja2.Environment.get_template", failing)
    with pytest.raises(RuntimeError):
        render_site(out, issue, [], Config(), {})
    assert (out / "index.html").read_text(encoding="utf-8") == "OLD"
    assert not (tmp_path / "site.tmp").exists()


def test_feed_valid_xml(issue):
    xml = build_feed(issue, Config())
    root = ET.fromstring(xml)
    assert root.tag == "rss"
    assert root.find("channel/title").text == Config().title
    assert root.find("channel/language").text == "ar"
    expected = []
    for section in issue.sections:
        for story in section.stories:
            if story.url not in expected:
                expected.append(story.url)
    items = root.findall("channel/item")
    assert len(items) == len(expected)


def test_relative_paths(site, issue):
    slug = issue.sections[0].slug
    index_html = (site / "index.html").read_text(encoding="utf-8")
    section_html = (site / "sections" / f"{slug}.html").read_text(encoding="utf-8")
    assert 'href="static/styles.css?v=' in index_html
    assert 'href="../static/styles.css?v=' in section_html


def test_static_addresses_change_with_the_file(tmp_path, monkeypatch):
    monkeypatch.setattr(render, "STATIC_DIR", tmp_path)
    (tmp_path / "app.js").write_text("one", encoding="utf-8")
    before = render.static_url("app.js")
    (tmp_path / "app.js").write_text("two", encoding="utf-8")

    assert before.startswith("static/app.js?v=")
    assert render.static_url("app.js") != before


def test_archive_lists_issues_with_pdf(tmp_path, issue):
    archived = assemble([], History(), 7, date(2026, 10, 8), NOW)
    out = tmp_path / "site"
    render_site(out, issue, [archived], Config(), {archived.date: "ntech-2026-10-08.pdf"})
    archive_html = (out / "archive.html").read_text(encoding="utf-8")
    assert "العدد 7" in archive_html
    assert "لا توجد أعداد مؤرشفة بعد." not in archive_html
    assert (out / "issues" / "2026-10-08" / "index.html").is_file()
    issue_html = (out / "issues" / "2026-10-08" / "index.html").read_text(encoding="utf-8")
    assert 'href="ntech-2026-10-08.pdf" download' in issue_html
    # The PDF sits beside its issue, not at the site root.
    assert 'href="issues/2026-10-08/ntech-2026-10-08.pdf" download' in archive_html
    assert 'href="../../static/styles.css?v=' in issue_html


def test_print_edition_for_archived_issue(tmp_path, issue):
    out = tmp_path / "site"
    render_site(out, issue, [issue], Config(), {})
    edition = (out / "issues" / issue.date.isoformat() / "print.html").read_text(encoding="utf-8")
    assert 'href="../../static/edition.css?v=' in edition
    assert (out / "static" / "edition.css").is_file()
    assert f"العدد {issue.number}" in edition
    assert 'class="cover"' in edition and 'class="back"' in edition
    for section in issue.sections:
        assert f'id="s-{section.slug}"' in edition


def test_print_edition_prints_each_story_once(tmp_path):
    issue = assemble([], History(), 7, TODAY, NOW)
    for slug in ("ai", "web"):
        stories = [
            synthetic_story(f"https://example.com/{slug}/{n}", f"خبر {slug} {n}", slug)
            for n in range(8)
        ]
        for story in stories:
            story.image = f"https://cdn.test/{slug}.jpg"
        issue.sections.append(Section(slug=slug, name=slug, stories=stories))
    issue.lead = issue.sections[0].stories[0]
    out = tmp_path / "site"
    render_site(out, issue, [], Config(), {})
    edition = (out / "print.html").read_text(encoding="utf-8")

    for section in issue.sections:
        for story in section.stories:
            assert edition.count(f'href="{story.url}"') == 1, story.url


def test_download_button_opens_print_edition(tmp_path, issue):
    archived = assemble([], History(), 7, date(2026, 10, 8), NOW)
    out = tmp_path / "site"
    render_site(out, issue, [archived], Config(), {})
    assert (out / "print.html").is_file()
    home = (out / "index.html").read_text(encoding="utf-8")
    assert 'href="print.html#print"' in home
    section = issue.sections[0].slug
    section_html = (out / "sections" / f"{section}.html").read_text(encoding="utf-8")
    assert 'href="../print.html#print"' in section_html
    archived_html = (out / "issues" / "2026-10-08" / "index.html").read_text(encoding="utf-8")
    assert 'href="print.html#print"' in archived_html
    edition = (out / "print.html").read_text(encoding="utf-8")
    assert 'href="static/edition.css?v=' in edition
    assert f"العدد {issue.number}" in edition


def test_spark_points_span_the_box():
    assert spark_points([5]) == ""
    points = [pair.split(",") for pair in spark_points([0, 10, 5], width=100, height=24).split()]
    assert [float(x) for x, _y in points] == [0.0, 50.0, 100.0]
    assert float(points[1][1]) == 1.0
    assert float(points[0][1]) == 23.0


def make_video(video_id: str, title: str, published: datetime, views: int, duration=300) -> Video:
    return Video(
        url=f"https://www.youtube.com/watch?v={video_id}",
        title=title,
        channel="Fireship",
        image=f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg",
        published=published,
        views=views,
        duration=duration,
    )


def test_format_views_and_duration():
    assert format_views(1_800_000) == "1.8 مليون مشاهدة"
    assert format_views(2_000_000) == "2 مليون مشاهدة"
    assert format_views(245_300) == "245 ألف مشاهدة"
    assert format_views(830) == "830 مشاهدة"
    assert format_views(0) == ""
    assert format_duration(370) == "6:10"
    assert format_duration(3725) == "1:02:05"
    assert format_duration(None) == ""


def test_videos_page_features_most_viewed_and_groups_by_day(tmp_path, issue):
    issue.videos = [
        make_video("today000001", "مقطع اليوم", NOW - timedelta(hours=2), 5_000),
        make_video("yester00001", "<script>alert(1)</script>", NOW - timedelta(days=1), 40_000),
        make_video("popular0001", "الأكثر مشاهدة", NOW - timedelta(days=2), 2_000_000),
    ]
    out = tmp_path / "site"
    render_site(out, issue, [], Config(), {})
    html = (out / "videos.html").read_text(encoding="utf-8")

    stage, _, rest = html.partition('class="video-days"')
    assert "الأكثر مشاهدة" in stage and "2 مليون مشاهدة" in stage
    assert "الأكثر مشاهدة" not in rest
    assert rest.index("اليوم") < rest.index("مقطع اليوم") < rest.index("أمس")
    assert "<script>alert" not in html
    assert '<span lang="en" dir="ltr">&lt;script&gt;' in html
    assert 'href="videos.html"' in (out / "index.html").read_text(encoding="utf-8")


def test_no_videos_no_page_and_no_link(site):
    assert not (site / "videos.html").exists()
    assert "videos.html" not in (site / "index.html").read_text(encoding="utf-8")


def test_repository_social_card_is_never_shown(tmp_path, issue):
    section = issue.sections[0]
    story = synthetic_story("https://github.com/a/b", "a/b", section.slug)
    story.image = "https://opengraph.githubassets.com/1/a/b"
    section.stories.insert(0, story)
    out = tmp_path / "site"

    render_site(out, issue, [issue], Config(), {})

    pages = ["index.html", f"sections/{section.slug}.html", "print.html", "archive.html"]
    for page in pages:
        assert "opengraph.githubassets.com" not in (out / page).read_text(encoding="utf-8")


def test_every_section_is_on_the_front_page(site, issue):
    home = (site / "index.html").read_text(encoding="utf-8")

    for section in issue.sections:
        assert f'href="sections/{section.slug}.html"' in home


def test_front_page_pictures_keep_no_placeholder(tmp_path, issue):
    for section in issue.sections:
        for story in section.stories:
            story.image = ""
    out = tmp_path / "site"
    render_site(out, issue, [], Config(), {})

    assert "<figure" not in (out / "index.html").read_text(encoding="utf-8")


def test_excerpt_ends_on_a_whole_sentence():
    cut = "تطلق الشركة اليوم نسخة جديدة من أداتها للمطورين. وتقول إنها أسرع من…"
    assert excerpt(cut, 200) == "تطلق الشركة اليوم نسخة جديدة من أداتها للمطورين."
    assert excerpt("نص قصير.", 200) == "نص قصير."
    assert excerpt("كلمة " * 80, 40).endswith("كلمة…")
    version = "الإصدار 3.5 متاح الآن للمطورين في كل مكان…"
    assert excerpt(version, 100) == version


def test_format_stars():
    assert format_stars(41_654) == "41.7 ألف نجمة"
    assert format_stars(980) == "980 نجمة"
    assert format_stars(7) == "7 نجوم"
    assert format_stars(0) == ""


def lab(url="https://a.test/1", company="anthropic", kind="news", title="إعلان",
        original="Announcement", published=NOW):
    return LabEntry(url, company, kind, title, "ملخص", original, "Summary", published)


def render_labs(tmp_path, issue, labs):
    out = tmp_path / "site"
    render_site(out, issue, [], Config(), {}, labs=labs)
    return out


def test_labs_page_tab_and_entry(tmp_path, issue):
    out = render_labs(tmp_path, issue, [lab(kind="research")])
    page = (out / "labs.html").read_text(encoding="utf-8")
    for text in ("المختبرات", "Anthropic", "أبحاث", "إعلان", "Announcement"):
        assert text in page
    assert 'data-company="anthropic"' in page
    assert 'data-company="openai"' not in page
    assert "data-lab-controls hidden" in page
    nav = page[page.index('class="sections"') : page.index("</nav>")]
    assert 'href="labs.html" aria-current="page">المختبرات</a>' in nav
    assert "من المختبرات" in (out / "index.html").read_text(encoding="utf-8")


def test_day_headings_follow_site_timezone(tmp_path, issue):
    late = datetime(2026, 10, 8, 22, 0, tzinfo=UTC)
    out = render_labs(tmp_path, issue, [lab(published=late)])
    page = (out / "labs.html").read_text(encoding="utf-8")
    days = page[page.index('class="lab-day"'):]
    assert "اليوم" in days and "أمس" not in days


def test_an_untranslated_entry_shows_its_title_once(tmp_path, issue):
    entry = lab(title="Announcement only", original="Announcement only")
    out = render_labs(tmp_path, issue, [entry])
    page = (out / "labs.html").read_text(encoding="utf-8")
    assert 'class="lab-original"' not in page


def test_lab_text_is_escaped(tmp_path, issue):
    out = render_labs(tmp_path, issue, [lab(original='"><script>x</script>')])
    assert "<script>x" not in (out / "labs.html").read_text(encoding="utf-8")


def test_strip_holds_five_entries_not_already_on_the_page(tmp_path, issue):
    shown = issue.sections[0].stories[0].url
    labs = [lab(url=shown), *[lab(url=f"https://a.test/{n}") for n in range(7)]]
    out = render_labs(tmp_path, issue, labs)
    index = (out / "index.html").read_text(encoding="utf-8")
    strip = index[index.index('class="wrap lab-strip"'):].split("</section>")[0]
    assert shown not in strip
    assert strip.count("<li") == 5


def test_without_entries_there_is_no_page_tab_or_strip(site):
    index = (site / "index.html").read_text(encoding="utf-8")
    assert not (site / "labs.html").exists()
    assert "labs.html" not in index and "من المختبرات" not in index


def test_strip_skips_a_variant_of_an_address_on_the_page(tmp_path, issue):
    shown = issue.sections[0].stories[0].url
    variant = shown.rstrip("/") + "/?utm_source=rss"
    out = render_labs(tmp_path, issue, [lab(url=variant), lab(url="https://a.test/other")])
    index = (out / "index.html").read_text(encoding="utf-8")
    strip = index[index.index('class="wrap lab-strip"'):].split("</section>")[0]
    assert "utm_source" not in strip
    assert strip.count("<li") == 1


def test_section_page_marks_its_group_and_itself(tmp_path, issue):
    issue.sections = [
        Section(slug, slug, [synthetic_story(f"https://example.com/{slug}", "عنوان", slug)])
        for slug in ("web", "lang")
    ]
    out = tmp_path / "site"
    render_site(out, issue, [], Config(), {})
    html = (out / "sections" / "lang.html").read_text(encoding="utf-8")
    assert 'href="../sections/web.html" aria-current="true">التطوير</a>' in html
    assert 'href="../sections/lang.html" aria-current="page">البرمجة</a>' in html
    assert 'class="members wrap"' not in (out / "index.html").read_text(encoding="utf-8")


def test_mine_page_lists_the_pool_by_source(tmp_path, issue):
    story = synthetic_story("https://example.com/pool", "<b>x</b>", "web")
    story.source_label = "Tom's Hardware"
    out = tmp_path / "site"
    render_site(out, issue, [], Config(), {}, pool=[story])
    html = (out / "mine.html").read_text(encoding="utf-8")
    assert 'data-source="Tom&#39;s Hardware"' in html
    assert 'value="Tom&#39;s Hardware"' in html
    assert "&lt;b&gt;x&lt;/b&gt;" in html
    assert 'href="mine.html" aria-current="page">خلاصتي</a>' in html


def test_without_a_pool_there_is_no_mine_page(site):
    assert not (site / "mine.html").exists()
    assert "mine.html" not in (site / "index.html").read_text(encoding="utf-8")


def test_section_page_names_each_story_source(site, issue):
    section = issue.sections[0]
    html = (site / "sections" / f"{section.slug}.html").read_text(encoding="utf-8")
    assert html.count('data-source="') == len(section.stories)
    assert "data-source-note" in html

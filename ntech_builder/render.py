"""Render issues into the static site, written atomically."""

import hashlib
import re
import shutil
from collections import Counter
from datetime import date
from pathlib import Path
from zoneinfo import ZoneInfo

from jinja2 import Environment, PackageLoader
from trend_radar.dedup import normalize_url

from ntech_builder.config import Config
from ntech_builder.curate import is_arabic
from ntech_builder.feed import build_feed
from ntech_builder.labs import LabEntry
from ntech_builder.layout import front_page, is_repository, page_urls
from ntech_builder.models import SECTIONS, Issue, Story, Video
from ntech_builder.nav import build_nav
from ntech_builder.sources import source_groups

WEEKDAY_NAMES = ["الأحد", "الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت"]
MONTH_NAMES = [
    "يناير",
    "فبراير",
    "مارس",
    "أبريل",
    "مايو",
    "يونيو",
    "يوليو",
    "أغسطس",
    "سبتمبر",
    "أكتوبر",
    "نوفمبر",
    "ديسمبر",
]
LAB_KIND_NAMES = {"news": "أخبار", "research": "أبحاث", "engineering": "هندسة"}
LAB_STRIP_COUNT = 5
STATIC_DIR = Path(__file__).parent / "static"
# A full stop inside a number (3.5) is not followed by a space.
_SENTENCE_END_RE = re.compile(r"[.!?؟](?=\s|$)")


def arabic_date(value: date) -> str:
    weekday = WEEKDAY_NAMES[value.isoweekday() % 7]
    return f"{weekday} {value.day} {MONTH_NAMES[value.month - 1]} {value.year}"


def format_pct(value: float) -> str:
    text = f"{abs(value):.1f}".rstrip("0").rstrip(".")
    return text or "0"


def format_views(views: int) -> str:
    if views <= 0:
        return ""
    if views >= 1_000_000:
        millions = f"{views / 1_000_000:.1f}".rstrip("0").rstrip(".")
        return f"{millions} مليون مشاهدة"
    if views >= 1_000:
        return f"{views // 1_000} ألف مشاهدة"
    return f"{views} مشاهدة"


def format_duration(seconds: int | None) -> str:
    if not seconds:
        return ""
    hours, rest = divmod(int(seconds), 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def arabic_count(n: int, one: str, two: str, few: str, many: str) -> str:
    """Arabic counted nouns change form with the number (1, 2, 3–10, 11+)."""
    if n == 1:
        return f"{one} واحد" if not one.endswith("ة") else f"{one} واحدة"
    if n == 2:
        return two
    if 3 <= n % 100 <= 10:
        return f"{n} {few}"
    return f"{n} {many}"


def excerpt(text: str, limit: int) -> str:
    """Shorten to whole sentences; a cut-off sentence reads like a mistake in print."""
    text = text.strip()
    if len(text) <= limit and not text.endswith(("…", "...")):
        return text
    body = text.rstrip(".… ")
    window = body[:limit]
    ends = [match.end() for match in _SENTENCE_END_RE.finditer(window)]
    if ends and ends[-1] >= len(window) * 0.4:
        return window[: ends[-1]]
    if len(body) > limit:
        window = window.rsplit(" ", 1)[0]
    return window.rstrip() + "…"


def dek(summary: str, limit: int) -> str:
    """The standfirst under a headline; untranslated text is left out of an Arabic page."""
    return excerpt(summary, limit) if is_arabic(summary) else ""


def format_stars(stars: int) -> str:
    if stars <= 0:
        return ""
    if stars >= 1_000:
        thousands = f"{stars / 1_000:.1f}".rstrip("0").rstrip(".")
        return f"{thousands} ألف نجمة"
    return arabic_count(stars, "نجمة", "نجمتان", "نجوم", "نجمة")


def spark_points(values: list[int], width: float = 100, height: float = 24) -> str:
    """SVG polyline points for a sparkline, scaled to fill width × height."""
    if len(values) < 2:
        return ""
    low, high = min(values), max(values)
    span = (high - low) or 1
    step = width / (len(values) - 1)
    return " ".join(
        f"{index * step:.1f},{height - (value - low) / span * (height - 2) - 1:.1f}"
        for index, value in enumerate(values)
    )


def count_stories(n: int) -> str:
    return arabic_count(n, "قصة", "قصتان", "قصص", "قصة")


def edition_sources(issue: Issue) -> list[str]:
    names = {story.source_name for section in issue.sections for story in section.stories}
    return sorted(names, key=str.casefold)


def _print_edition(issue: Issue) -> dict:
    sources = edition_sources(issue)
    total = sum(len(section.stories) for section in issue.sections)
    sections = arabic_count(len(issue.sections), "قسم", "قسمين", "أقسام", "قسمًا")
    origin = arabic_count(len(sources), "مصدر", "مصدرين", "مصادر", "مصدرًا")
    return {
        "sources": sources,
        "story_count": total,
        "edition_intro": f"{count_stories(total)} في {sections}، جمعناها من {origin}.",
    }


def _day_label(day: date, today: date) -> str:
    gap = (today - day).days
    if gap <= 0:
        return "اليوم"
    if gap == 1:
        return "أمس"
    return arabic_date(day)


def _video_page(issue: Issue, cfg: Config) -> dict:
    """The most-watched video takes the stage; the rest are grouped by publish day.

    Publish dates come from YouTube's relative labels ("2 days ago"), so they are
    only accurate to the day; grouping by day shows no more precision than that.
    """
    tz = ZoneInfo(cfg.timezone)
    videos = issue.videos
    featured = max(videos, key=lambda video: video.views)
    rest = [video for video in videos if video is not featured]
    days: list[tuple[str, list[Video]]] = []
    for video in rest:
        label = _day_label(video.published.astimezone(tz).date(), issue.date)
        if days and days[-1][0] == label:
            days[-1][1].append(video)
        else:
            days.append((label, [video]))
    channel_counts = Counter(video.channel for video in rest)
    channels = sorted(channel_counts.items(), key=lambda entry: (-entry[1], entry[0]))
    window_days = cfg.max_age_hours // 24
    window = (
        arabic_count(window_days, "يوم", "يومين", "أيام", "يومًا")
        if cfg.max_age_hours % 24 == 0
        else arabic_count(cfg.max_age_hours, "ساعة", "ساعتين", "ساعات", "ساعة")
    )
    all_channels = {video.channel for video in videos}
    return {
        "featured": featured,
        "featured_day": _day_label(featured.published.astimezone(tz).date(), issue.date),
        "days": days,
        "channels": channels,
        "rest_count": len(rest),
        "summary": (
            f"{arabic_count(len(videos), 'مقطع', 'مقطعان', 'مقاطع', 'مقطعًا')}"
            f" من {arabic_count(len(all_channels), 'قناة', 'قناتين', 'قنوات', 'قناة')}"
            f"، نُشرت خلال آخر {window}"
        ),
    }


def _labs_page(entries: list[LabEntry], issue: Issue, cfg: Config) -> dict:
    tz = ZoneInfo(cfg.timezone)
    days: list[tuple[str, list[LabEntry]]] = []
    for entry in entries:
        label = _day_label(entry.published.astimezone(tz).date(), issue.date)
        if days and days[-1][0] == label:
            days[-1][1].append(entry)
        else:
            days.append((label, [entry]))
    counts = Counter(entry.company for entry in entries)
    present = {entry.kind for entry in entries}
    return {
        "days": days,
        "companies": [
            (company.slug, company.name, counts[company.slug])
            for company in cfg.labs
            if counts[company.slug]
        ],
        "kinds": [(kind, name) for kind, name in LAB_KIND_NAMES.items() if kind in present],
        "total": len(entries),
        "window": arabic_count(cfg.labs_window_days, "يوم", "يومين", "أيام", "يومًا"),
    }


def static_url(name: str) -> str:
    """The file's address, changed with its content: a page never meets a cached older style."""
    digest = hashlib.sha256((STATIC_DIR / name).read_bytes()).hexdigest()[:10]
    return f"static/{name}?v={digest}"


def _environment() -> Environment:
    env = Environment(loader=PackageLoader("ntech_builder", "templates"), autoescape=True)
    env.filters["ar_date"] = arabic_date
    env.filters["pct"] = format_pct
    env.filters["views"] = format_views
    env.filters["duration"] = format_duration
    env.filters["spark_points"] = spark_points
    env.filters["stories"] = count_stories
    env.filters["stars"] = format_stars
    env.filters["dek"] = dek
    env.filters["excerpt"] = excerpt
    # Title and summary are translated independently, so direction follows the
    # text itself, not the story-level translated flag (which gates lead choice).
    env.tests["arabic"] = is_arabic
    env.tests["repository"] = is_repository
    env.globals["static_url"] = static_url
    env.globals["section_names"] = {slug: name for _topic, slug, name in SECTIONS}
    return env


def _edition(
    cfg: Config,
    issue: Issue,
    root: str,
    active: str | None,
    pdf_href: str | None,
    edition_dir: str | None = None,
) -> dict:
    """edition_dir is where this issue's print.html lives, relative to the page."""
    return {
        "root": root,
        "active": active,
        "issue": issue,
        "pdf_href": pdf_href,
        "edition_href": f"{root if edition_dir is None else edition_dir}print.html#print",
        "number": issue.number,
        "front": front_page(issue),
        "date_text": arabic_date(issue.date),
        "date_iso": issue.date.isoformat(),
        "pdf_name": f"{cfg.title} - العدد {issue.number}",
        "year": issue.date.year,
    }


def _render_into(
    tmp_dir: Path,
    current: Issue,
    archive: list[Issue],
    cfg: Config,
    pdfs: dict,
    labs: list[LabEntry],
    pool: list[Story],
) -> None:
    env = _environment()
    shared = {
        "cfg": cfg,
        "tz": ZoneInfo(cfg.timezone),
        "nav_sections": current.sections,
        "archive": archive,
        "pdfs": pdfs,
        "has_labs": bool(labs),
        "has_mine": bool(pool),
        "lab_names": {company.slug: company.name for company in cfg.labs},
        "lab_kinds": LAB_KIND_NAMES,
    }

    present = {"home"} | {section.slug for section in current.sections}
    if labs:
        present.add("labs")
    if current.videos:
        present.add("videos")
    if pool:
        present.add("mine")

    def page(rel_path: str, template: str, **extra) -> None:
        path = tmp_dir / rel_path
        path.parent.mkdir(parents=True, exist_ok=True)
        nav = build_nav(present, extra.get("active"))
        rendered = env.get_template(template).render(**shared, nav=nav, **extra)
        path.write_text(rendered, encoding="utf-8")

    home = _edition(cfg, current, "", "home", None)
    shown = {normalize_url(url) for url in page_urls(home["front"], current.breaking)}
    strip = [entry for entry in labs if normalize_url(entry.url) not in shown][:LAB_STRIP_COUNT]
    page("index.html", "index.html", lab_strip=strip, **home)
    if labs:
        page(
            "labs.html",
            "labs.html",
            **_labs_page(labs, current, cfg),
            **_edition(cfg, current, "", "labs", None),
        )
    if pool:
        page(
            "mine.html",
            "mine.html",
            stories=pool,
            source_groups=source_groups(cfg, pool),
            **_edition(cfg, current, "", "mine", None),
        )
    for section in current.sections:
        page(
            f"sections/{section.slug}.html",
            "section.html",
            section=section,
            **_edition(cfg, current, "../", section.slug, None),
        )
    for archived in archive:
        page(
            f"issues/{archived.date.isoformat()}/index.html",
            "issue.html",
            **_edition(cfg, archived, "../../", None, pdfs.get(archived.date), ""),
        )
        page(
            f"issues/{archived.date.isoformat()}/print.html",
            "edition.html",
            **_print_edition(archived),
            **_edition(cfg, archived, "../../", None, None),
        )
    if current.videos:
        page(
            "videos.html",
            "videos.html",
            **_video_page(current, cfg),
            **_edition(cfg, current, "", "videos", None),
        )
    page("archive.html", "archive.html", **_edition(cfg, current, "", None, None))
    page("print.html", "edition.html", **_print_edition(current), **_edition(cfg, current, "", None, None))
    (tmp_dir / "feed.xml").write_text(build_feed(current, cfg), encoding="utf-8")
    shutil.copytree(STATIC_DIR, tmp_dir / "static")


def render_site(
    out_dir: Path,
    current: Issue,
    archive: list[Issue],
    cfg: Config,
    pdfs: dict[date, str],
    labs: list[LabEntry] | tuple = (),
    pool: list[Story] | tuple = (),
) -> None:
    out_dir = Path(out_dir)
    tmp_dir = out_dir.with_name(out_dir.name + ".tmp")
    try:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        _render_into(tmp_dir, current, archive, cfg, pdfs, list(labs), list(pool))
    except BaseException:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        raise
    if out_dir.exists():
        shutil.rmtree(out_dir)
    tmp_dir.rename(out_dir)

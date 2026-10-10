"""Render issues into the static site, written atomically."""

import shutil
from collections import Counter
from datetime import date
from pathlib import Path
from zoneinfo import ZoneInfo

from jinja2 import Environment, PackageLoader

from ntech_builder.config import Config
from ntech_builder.curate import is_arabic
from ntech_builder.feed import build_feed
from ntech_builder.models import SECTIONS, Issue, Video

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


def _environment() -> Environment:
    env = Environment(loader=PackageLoader("ntech_builder", "templates"), autoescape=True)
    env.filters["ar_date"] = arabic_date
    env.filters["pct"] = format_pct
    env.filters["views"] = format_views
    env.filters["duration"] = format_duration
    # Title and summary are translated independently, so direction follows the
    # text itself, not the story-level translated flag (which gates lead choice).
    env.tests["arabic"] = is_arabic
    env.globals["section_names"] = {slug: name for _topic, slug, name in SECTIONS}
    return env


def _edition(cfg: Config, issue: Issue, root: str, active: str | None, pdf_href: str | None) -> dict:
    return {
        "root": root,
        "active": active,
        "issue": issue,
        "pdf_href": pdf_href,
        "number": issue.number,
        "date_text": arabic_date(issue.date),
        "date_iso": issue.date.isoformat(),
        "pdf_name": f"{cfg.title} - العدد {issue.number}",
        "year": issue.date.year,
    }


def _render_into(tmp_dir: Path, current: Issue, archive: list[Issue], cfg: Config, pdfs: dict) -> None:
    env = _environment()
    shared = {
        "cfg": cfg,
        "tz": ZoneInfo(cfg.timezone),
        "nav_sections": current.sections,
        "archive": archive,
        "pdfs": pdfs,
        "has_videos": bool(current.videos),
    }

    def page(rel_path: str, template: str, **extra) -> None:
        path = tmp_dir / rel_path
        path.parent.mkdir(parents=True, exist_ok=True)
        rendered = env.get_template(template).render(**shared, **extra)
        path.write_text(rendered, encoding="utf-8")

    page("index.html", "index.html", **_edition(cfg, current, "", "home", None))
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
            **_edition(cfg, archived, "../../", None, pdfs.get(archived.date)),
        )
    if current.videos:
        page(
            "videos.html",
            "videos.html",
            **_video_page(current, cfg),
            **_edition(cfg, current, "", "videos", None),
        )
    page("archive.html", "archive.html", **_edition(cfg, current, "", None, None))
    (tmp_dir / "feed.xml").write_text(build_feed(current, cfg), encoding="utf-8")
    shutil.copytree(Path(__file__).parent / "static", tmp_dir / "static")


def render_site(
    out_dir: Path, current: Issue, archive: list[Issue], cfg: Config, pdfs: dict[date, str]
) -> None:
    out_dir = Path(out_dir)
    tmp_dir = out_dir.with_name(out_dir.name + ".tmp")
    try:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        _render_into(tmp_dir, current, archive, cfg, pdfs)
    except BaseException:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        raise
    if out_dir.exists():
        shutil.rmtree(out_dir)
    tmp_dir.rename(out_dir)

"""Render issues into the static site, written atomically."""

import shutil
from datetime import date
from pathlib import Path
from zoneinfo import ZoneInfo

from jinja2 import Environment, PackageLoader

from ntech_builder.config import Config
from ntech_builder.curate import is_arabic
from ntech_builder.feed import build_feed
from ntech_builder.models import SECTIONS, Issue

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


def _environment() -> Environment:
    env = Environment(loader=PackageLoader("ntech_builder", "templates"), autoescape=True)
    env.filters["ar_date"] = arabic_date
    env.filters["pct"] = format_pct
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

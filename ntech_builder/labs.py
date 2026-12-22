"""What the AI companies announced themselves, kept for longer than a daily issue."""

import json
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta
from pathlib import Path

from trend_radar.dedup import normalize_url
from trend_radar.models import IntelItem, SourceType

from ntech_builder.config import Config
from ntech_builder.curate import is_arabic, is_unwanted


@dataclass
class LabEntry:
    url: str
    company: str
    kind: str
    title: str
    summary: str
    original_title: str
    original_summary: str
    published: datetime

    def to_dict(self) -> dict:
        return {**asdict(self), "published": self.published.isoformat()}

    @classmethod
    def from_dict(cls, data: dict) -> "LabEntry":
        # A record of the wrong shape would break every later render, so none gets in.
        if not isinstance(data, dict) or not all(isinstance(v, str) for v in data.values()):
            raise TypeError("an entry is a mapping of text fields")
        published = datetime.fromisoformat(data["published"])
        if published.tzinfo is None:
            raise ValueError("published has no timezone")
        return cls(**{**data, "published": published})


def entries_from_items(items: list[IntelItem], cfg: Config) -> tuple[list[LabEntry], int]:
    """Entries of the configured feeds, and how many had to be skipped for lack of a date."""
    owners = {
        feed.name: (company.slug, feed.kind) for company in cfg.labs for feed in company.feeds
    }
    entries: list[LabEntry] = []
    undated = 0
    for item in items:
        owner = owners.get(item.extra.get("feed"))
        if owner is None:
            continue
        try:
            published = datetime.fromisoformat(str(item.extra.get("published") or ""))
        except ValueError:
            undated += 1
            continue
        company, kind = owner
        entries.append(
            LabEntry(
                url=item.url,
                company=company,
                kind=kind,
                title=item.title,
                summary=item.description,
                original_title=str(item.extra.get("original_title") or item.title),
                original_summary=str(item.extra.get("original_description") or item.description),
                published=published,
            )
        )
    return entries, undated


def _combine(known: LabEntry, seen: LabEntry) -> LabEntry:
    changes = {}
    # A translation that failed earlier may succeed now; a later failure must not undo one.
    for name in ("title", "summary"):
        if is_arabic(getattr(seen, name)) and not is_arabic(getattr(known, name)):
            changes[name] = getattr(seen, name)
    # A company often lists a research post among its news as well.
    if known.kind == "news" and seen.kind != "news":
        changes["kind"] = seen.kind
    return replace(known, **changes)


def _wanted(entry: LabEntry, cfg: Config) -> bool:
    item = IntelItem(
        title=entry.title,
        source=SourceType.RSS,
        url=entry.url,
        description=entry.summary,
        score=0,
    )
    item.extra.update(
        original_title=entry.original_title, original_description=entry.original_summary
    )
    return not is_unwanted(item, cfg)


def merge(
    stored: list[LabEntry], fresh: list[LabEntry], cfg: Config, now: datetime
) -> list[LabEntry]:
    """Stored and newly read entries as one list inside the window, newest first."""
    # One post is often linked with and without a trailing slash by two feeds.
    by_url: dict[str, LabEntry] = {}
    for entry in [*stored, *fresh]:
        key = normalize_url(entry.url)
        known = by_url.get(key)
        by_url[key] = _combine(known, entry) if known else entry

    companies = {company.slug for company in cfg.labs}
    oldest = now - timedelta(days=cfg.labs_window_days)
    kept = [
        replace(entry, published=min(entry.published, now))
        for entry in by_url.values()
        if entry.company in companies and entry.published >= oldest and _wanted(entry, cfg)
    ]
    return sorted(kept, key=lambda entry: entry.published, reverse=True)


def load_labs(path: Path) -> list[LabEntry]:
    """Whatever can be read; a damaged file or record must not stop a build."""
    try:
        records = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    entries = []
    for record in records if isinstance(records, list) else []:
        try:
            entries.append(LabEntry.from_dict(record))
        except (KeyError, TypeError, ValueError):
            continue
    return entries


def save_labs(path: Path, entries: list[LabEntry]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + ".tmp")
    records = [entry.to_dict() for entry in entries]
    partial.write_text(json.dumps(records, ensure_ascii=False, indent=1), encoding="utf-8")
    partial.replace(path)

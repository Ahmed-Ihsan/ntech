"""Configuration loading for the NTech builder."""

from dataclasses import dataclass, field
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml

_DEFAULT_SOURCES = [
    "github",
    "hackernews",
    "reddit",
    "arxiv",
    "producthunt",
    "rss",
    "devto",
    "lobsters",
    "medium",
    "youtube",
]


class ConfigError(ValueError):
    pass


@dataclass
class Config:
    title: str = "NTech"
    base_url: str = ""
    timezone: str = "Asia/Riyadh"
    sources: list[str] = field(default_factory=lambda: list(_DEFAULT_SOURCES))
    limit_per_source: int = 30
    min_items: int = 25
    translate: bool = True
    min_score: float = 20.0
    max_age_hours: int = 72
    block_words: list[str] = field(default_factory=list)
    block_domains: list[str] = field(default_factory=list)
    source_weights: dict[str, float] = field(default_factory=lambda: {"youtube": 0.7})


def _string(section: dict, key: str, dotted: str, default: str) -> str:
    value = section.get(key)
    if value is None:
        return default
    if not isinstance(value, str):
        raise ConfigError(f"{dotted} must be a string")
    return value


def _integer(section: dict, key: str, dotted: str, default: int) -> int:
    value = section.get(key)
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigError(f"{dotted} must be an integer")
    return value


def _number(section: dict, key: str, dotted: str, default: float) -> float:
    value = section.get(key)
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError(f"{dotted} must be a number")
    return float(value)


def _boolean(section: dict, key: str, dotted: str, default: bool) -> bool:
    value = section.get(key)
    if value is None:
        return default
    if not isinstance(value, bool):
        raise ConfigError(f"{dotted} must be a boolean")
    return value


def _string_list(section: dict, key: str, dotted: str, default: list[str]) -> list[str]:
    value = section.get(key)
    if value is None:
        return list(default)
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ConfigError(f"{dotted} must be a list of strings")
    return list(value)


def _number_map(
    section: dict, key: str, dotted: str, default: dict[str, float]
) -> dict[str, float]:
    value = section.get(key)
    if value is None:
        return dict(default)
    if not isinstance(value, dict):
        raise ConfigError(f"{dotted} must be a mapping of source keys to numbers")
    weights: dict[str, float] = {}
    for source, weight in value.items():
        if isinstance(weight, bool) or not isinstance(weight, (int, float)):
            raise ConfigError(f"{dotted}.{source} must be a number")
        weights[str(source)] = float(weight)
    return weights


def _section(raw: dict, name: str) -> dict:
    value = raw.get(name)
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ConfigError(f"{name} must be a mapping")
    return value


def load_config(path: Path) -> Config:
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigError(f"invalid YAML in {path}: {exc}") from exc
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise ConfigError("config root must be a mapping")

    site = _section(raw, "site")
    build = _section(raw, "build")
    filters = _section(raw, "filters")
    blocklist = _section(filters, "blocklist")
    ranking = _section(raw, "ranking")

    timezone = _string(site, "timezone", "site.timezone", "Asia/Riyadh")
    try:
        ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ConfigError(f"site.timezone: unknown timezone {timezone!r}") from exc

    return Config(
        title=_string(site, "title", "site.title", "NTech"),
        base_url=_string(site, "base_url", "site.base_url", ""),
        timezone=timezone,
        sources=_string_list(build, "sources", "build.sources", _DEFAULT_SOURCES),
        limit_per_source=_integer(build, "limit_per_source", "build.limit_per_source", 30),
        min_items=_integer(build, "min_items", "build.min_items", 25),
        translate=_boolean(build, "translate", "build.translate", True),
        min_score=_number(filters, "min_score", "filters.min_score", 20.0),
        max_age_hours=_integer(filters, "max_age_hours", "filters.max_age_hours", 72),
        block_words=_string_list(blocklist, "words", "filters.blocklist.words", []),
        block_domains=_string_list(blocklist, "domains", "filters.blocklist.domains", []),
        source_weights=_number_map(
            ranking, "source_weights", "ranking.source_weights", {"youtube": 0.7}
        ),
    )

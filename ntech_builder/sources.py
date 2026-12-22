"""The sources a reader can switch on and off, grouped for the picker."""

from collections import Counter
from dataclasses import dataclass

from ntech_builder.config import Config
from ntech_builder.curate import is_arabic
from ntech_builder.models import SOURCE_NAMES, Story

# Their stories carry the name of a channel or feed, so a switch bearing the
# platform's own name would stop nothing.
_NAMED_BY_FEED = {"youtube", "rss", "medium", "news"}


@dataclass
class SourceGroup:
    label: str
    # Name, and how many of the reader's candidate stories it has.
    sources: list[tuple[str, int]]


def source_groups(cfg: Config, pool: list[Story]) -> list[SourceGroup]:
    """Every configured source, and any other the pool holds, each listed once.

    A configured source with no story today is still listed, so it can be stopped.
    """
    counts = Counter(story.source_name for story in pool)
    platforms = [SOURCE_NAMES.get(s, s) for s in cfg.sources if s not in _NAMED_BY_FEED]
    arabic = [feed.name for feed in cfg.feeds if feed.lang == "ar" or is_arabic(feed.name)]
    press = [feed.name for feed in cfg.feeds if feed.name not in arabic]
    labs = [feed.name for company in cfg.labs for feed in company.feeds]
    channels = [story.source_name for story in pool if story.source == "youtube"]
    known = {*platforms, *press, *arabic, *labs, *channels}
    platforms += [name for name in counts if name not in known]

    groups = []
    listed: set[str] = set()
    for label, names in (
        ("المنصات", platforms),
        ("الصحافة العالمية", press),
        ("المصادر العربية", arabic),
        ("المختبرات", labs),
        ("يوتيوب", channels),
    ):
        fresh = [name for name in dict.fromkeys(names) if name not in listed]
        listed.update(fresh)
        if fresh:
            groups.append(SourceGroup(label, [(name, counts[name]) for name in fresh]))
    return groups

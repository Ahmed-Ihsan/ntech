"""The navigation bar: groups of pages, and which of them the reader is on."""

from collections.abc import Collection
from dataclasses import dataclass

from ntech_builder.models import NAV_GROUPS, SECTION_SHORT_NAMES

_PAGES = {"home": "index.html", "mine": "mine.html", "labs": "labs.html", "videos": "videos.html"}
_MEMBER_NAMES = {**SECTION_SHORT_NAMES, "labs": "المختبرات"}


@dataclass
class NavLink:
    label: str
    href: str
    # The aria-current value, or None.
    current: str | None


@dataclass
class NavGroup:
    label: str
    href: str
    current: str | None
    # Empty when the group leads to a single page.
    links: list[NavLink]


def _href(member: str) -> str:
    return _PAGES.get(member, f"sections/{member}.html")


def build_nav(present: Collection[str], active: str | None) -> list[NavGroup]:
    """The groups that lead somewhere; `present` names the pages this build has."""
    groups = []
    for label, members in NAV_GROUPS:
        available = [member for member in members if member in present]
        if not available:
            continue
        links = []
        if len(available) > 1:
            links = [
                NavLink(_MEMBER_NAMES[m], _href(m), "page" if m == active else None)
                for m in available
            ]
        current = None
        if active in available:
            current = "true" if links else "page"
        groups.append(NavGroup(label, _href(available[0]), current, links))
    return groups

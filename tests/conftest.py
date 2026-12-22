"""Shared test fixtures and helpers."""

import json
from itertools import count
from pathlib import Path

import pytest
from trend_radar.models import IntelItem, SourceType

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"

_item_counter = count(1)


def make_item(**kw) -> IntelItem:
    """Build an IntelItem with sensible defaults; pass kwargs to override."""
    n = next(_item_counter)
    defaults = {
        "title": f"Test item {n}",
        "source": SourceType.GITHUB,
        "url": f"https://example.com/{n}",
        "score": 100,
        "description": f"A test item number {n}.",
    }
    defaults.update(kw)
    return IntelItem(**defaults)


@pytest.fixture
def fixture_items() -> list[IntelItem]:
    data = json.loads((FIXTURES_DIR / "items.json").read_text(encoding="utf-8"))
    return [IntelItem.from_dict(entry) for entry in data]


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    """Builds read pages for link previews; a test must supply its own pages."""

    def refuse(url, limit):
        raise OSError("tests never touch the network")

    monkeypatch.setattr("ntech_builder.previews.download", refuse)

"""Tests for the companies' own announcements and their storage."""

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from conftest import make_item
from trend_radar.models import SourceType

from ntech_builder.config import Company, Config, LabFeed
from ntech_builder.labs import entries_from_items, load_labs, merge, save_labs

NOW = datetime(2026, 10, 9, 12, tzinfo=UTC)
CFG = Config(labs=[Company("Acme", "acme", [
    LabFeed("Acme News", "https://a.test/n"),
    LabFeed("Acme Research", "https://a.test/r", kind="research"),
])])


def item(url="https://a.test/1", feed="Acme News", published=NOW, title="Title", original=None):
    extra = {"feed": feed, "published": published.isoformat() if published else ""}
    if original:
        extra.update(original_title=original, original_description="About it")
    return make_item(
        url=url, title=title, source=SourceType.RSS, description="About it", extra=extra
    )


def entries(*items):
    return entries_from_items(list(items), CFG)[0]


def test_entry_takes_company_and_kind_from_its_feed():
    [entry] = entries(item(feed="Acme Research", title="عنوان", original="Title"))
    assert (entry.company, entry.kind, entry.title, entry.original_title) == (
        "acme", "research", "عنوان", "Title",
    )


def test_undated_entries_are_skipped_and_counted():
    assert entries_from_items([item(published=None)], CFG) == ([], 1)


def test_same_url_keeps_the_specific_kind():
    merged = merge([], entries(item(), item(feed="Acme Research")), CFG, NOW)
    assert [entry.kind for entry in merged] == ["research"]


def test_window_company_and_order():
    old = item(url="https://a.test/old", published=NOW - timedelta(days=31))
    older = item(url="https://a.test/mid", published=NOW - timedelta(days=2))
    newer = item(url="https://a.test/new")
    gone = replace(entries(item(url="https://b.test/1"))[0], company="removed")
    merged = merge([gone], entries(old, older, newer), CFG, NOW)
    assert [entry.url for entry in merged] == ["https://a.test/new", "https://a.test/mid"]


def test_future_date_is_clamped_to_now():
    [entry] = merge([], entries(item(published=NOW + timedelta(days=3))), CFG, NOW)
    assert entry.published == NOW


def test_late_translation_replaces_english_but_not_the_reverse():
    english = entries(item(title="Title"))
    arabic = entries(item(title="عنوان", original="Title"))
    assert merge(english, arabic, CFG, NOW)[0].title == "عنوان"
    assert merge(arabic, english, CFG, NOW)[0].title == "عنوان"


def test_blocklist_applies_to_stored_entries():
    stored = entries(item(title="Crypto giveaway"))
    cfg = replace(CFG, block_words=["giveaway"])
    assert merge(stored, [], cfg, NOW) == []


def test_round_trip_and_damaged_files(tmp_path):
    path = tmp_path / "labs.json"
    assert load_labs(path) == []
    stored = entries(item())
    save_labs(path, stored)
    assert load_labs(path) == stored
    records = json.loads(path.read_text("utf-8"))
    path.write_text(json.dumps([{"url": "x"}, "junk", *records]), "utf-8")
    assert load_labs(path) == stored
    path.write_text("{not json", "utf-8")
    assert load_labs(path) == []


def test_variants_of_one_address_are_one_entry():
    listed = item(url="https://www.a.test/post")
    researched = item(url="https://a.test/post/?utm_source=rss", feed="Acme Research")
    [entry] = merge([], entries(listed, researched), CFG, NOW)
    assert (entry.url, entry.kind) == ("https://www.a.test/post", "research")


@pytest.mark.parametrize(("field", "value"), [("title", None), ("summary", 5), ("company", ["x"])])
def test_a_wrongly_typed_record_is_skipped(tmp_path, field, value):
    path = tmp_path / "labs.json"
    [good] = entries(item())
    bad = {**good.to_dict(), "url": "https://a.test/bad", field: value}
    path.write_text(json.dumps([bad, good.to_dict()]), "utf-8")
    assert load_labs(path) == [good]

"""Tests for ntech_builder.history."""

import json
from datetime import datetime, timedelta, timezone

import pytest

from ntech_builder.history import History, momentum

RIYADH = timezone(timedelta(hours=3))
BASE = datetime(2026, 10, 9, 12, 0, tzinfo=RIYADH)


def hourly(scores: list[int], start: datetime = BASE) -> list[tuple[datetime, int]]:
    return [(start + timedelta(hours=i), score) for i, score in enumerate(scores)]


def test_record_and_first_seen():
    history = History()
    earlier = BASE
    later = BASE + timedelta(hours=3)
    history.record("https://a.example", 10, later)
    history.record("https://a.example", 5, earlier)
    assert history.first_seen("https://a.example") == earlier
    assert history.points("https://a.example") == [(earlier, 5), (later, 10)]


def test_record_same_timestamp_not_duplicated():
    history = History()
    history.record("https://a.example", 5, BASE)
    history.record("https://a.example", 7, BASE)
    assert history.points("https://a.example") == [(BASE, 7)]


def test_prune_drops_old(tmp_path):
    history = History()
    now = BASE
    history.record("https://old.example", 1, now - timedelta(days=8))
    history.record("https://keep.example", 2, now - timedelta(days=8))
    history.record("https://keep.example", 3, now - timedelta(days=6))
    history.prune(now)
    assert history.points("https://old.example") == []
    assert history.first_seen("https://old.example") is None
    assert history.points("https://keep.example") == [(now - timedelta(days=6), 3)]
    path = tmp_path / "history.json"
    history.save(path)
    assert "https://old.example" not in json.loads(path.read_text(encoding="utf-8"))


def test_roundtrip_file(tmp_path):
    history = History()
    history.record("https://b.example", 3, BASE)
    history.record("https://a.example", 5, BASE)
    history.record("https://a.example", 9, BASE + timedelta(hours=1))
    path = tmp_path / "history.json"
    history.save(path)
    parsed = json.loads(path.read_text(encoding="utf-8"))
    assert list(parsed) == sorted(parsed)
    loaded = History.load(path)
    assert loaded.points("https://a.example") == history.points("https://a.example")
    assert loaded.points("https://b.example") == history.points("https://b.example")


def test_load_missing_file_empty(tmp_path):
    loaded = History.load(tmp_path / "missing.json")
    assert loaded.points("https://a.example") == []
    assert loaded.first_seen("https://a.example") is None


def test_load_invalid_json_raises(tmp_path):
    path = tmp_path / "history.json"
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(ValueError) as excinfo:
        History.load(path)
    assert str(path) in str(excinfo.value)


def test_record_rejects_naive_datetime():
    history = History()
    with pytest.raises(ValueError):
        history.record("https://a.example", 5, datetime(2026, 10, 9, 12, 0))  # noqa: DTZ001


def test_momentum_rising():
    points = hourly([100, 120, 150, 200])
    result = momentum(points)
    assert result.spark == [100, 120, 150, 200]
    assert result.change_pct == 100.0
    assert result.velocity > 0
    assert result.trajectory == "rising"
    assert result.confidence == 0.5


def test_momentum_too_few_points():
    result = momentum(hourly([100, 120]))
    assert result.spark == []
    assert result.change_pct is None
    assert result.velocity == 0.0
    assert result.acceleration == 0.0
    assert result.trajectory == "new"
    assert result.confidence == 0.0


def test_spark_capped_at_20():
    scores = list(range(30))
    result = momentum(hourly(scores))
    assert len(result.spark) == 20
    assert result.spark == scores[-20:]


def test_momentum_zero_hours_gap():
    stamp = BASE + timedelta(hours=1)
    points = [(BASE, 100), (stamp, 120), (stamp, 150)]
    result = momentum(points)
    assert result.velocity == 0.0
    assert result.acceleration == 0.0

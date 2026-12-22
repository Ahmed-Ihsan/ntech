"""Tests for the local AI filter; no model and no network."""

import json
import sys
from dataclasses import replace

from conftest import make_item
from trend_radar.models import SourceType

from ntech_builder import ai
from ntech_builder.ai import Verdict, filter_selection, load_decisions, run_jev, save_decisions
from ntech_builder.config import Config

GOOD = Verdict(tech=0.9, promo=0.1)


def _cfg(**kw) -> Config:
    return replace(Config(max_source_share=1.0, ai_python=sys.executable), **kw)


def _candidate(url: str, score: float = 90.0, source=SourceType.HACKERNEWS, **extra):
    item = make_item(url=url, source=source)
    item.extra.update({"editorial_score": score, "section": "ai", **extra})
    return item


class Judge:
    def __init__(self, verdicts: dict[str, Verdict]):
        self.verdicts = verdicts
        self.calls: list[list[str]] = []

    def __call__(self, records):
        urls = [record["url"] for record in records]
        self.calls.append(urls)
        return {url: self.verdicts[url] for url in urls if url in self.verdicts}


def _fake_worker(tmp_path, monkeypatch, body: str) -> None:
    script = tmp_path / "worker.py"
    script.write_text("import json, sys, time\n" + body, encoding="utf-8")
    monkeypatch.setattr(ai, "WORKER", script)


def _records(*urls: str) -> list[dict]:
    return [{"url": url, "title": "t", "summary": "s", "source": "rss"} for url in urls]


def test_rejects_by_thresholds():
    urls = ["https://a.test/1", "https://a.test/2", "https://a.test/3", "https://a.test/4"]
    judge = Judge(
        {
            urls[0]: Verdict(0.19, 0.0),
            urls[1]: Verdict(0.2, 0.0),
            urls[2]: Verdict(0.9, 0.7),
            urls[3]: Verdict(0.9, 0.69),
        }
    )

    kept, rejected = filter_selection([_candidate(u) for u in urls], _cfg(), {}, judge)

    assert [item.url for item in kept] == [urls[1], urls[3]]
    assert [item.url for item in rejected] == [urls[0], urls[2]]


def test_replacement_is_judged_too():
    items = [_candidate(f"https://a.test/{n}", 100 - n) for n in range(3)]
    judge = Judge({items[0].url: Verdict(0.0, 0.0), items[1].url: GOOD, items[2].url: GOOD})

    kept, _ = filter_selection(items, _cfg(max_stories=2), {}, judge)

    assert [item.url for item in kept] == [items[1].url, items[2].url]
    assert judge.calls == [[items[0].url, items[1].url], [items[2].url]]


def test_cached_verdicts_are_not_rejudged():
    item = _candidate("https://a.test/1")
    judge = Judge({})

    kept, _ = filter_selection([item], _cfg(), {item.url: GOOD}, judge)

    assert kept == [item]
    assert judge.calls == []


def test_native_arabic_is_not_judged():
    item = _candidate("https://a.test/1", lang="ar")
    judge = Judge({})

    kept, _ = filter_selection([item], _cfg(), {item.url: Verdict(0.0, 1.0)}, judge)

    assert kept == [item]
    assert judge.calls == []


def test_judge_sees_the_original_text():
    item = _candidate(
        "https://a.test/1", original_title="Real title", original_description="<b>Body</b>"
    )
    seen = []

    filter_selection([item], _cfg(), {}, lambda records: seen.extend(records) or {})

    assert seen == [
        {"url": item.url, "title": "Real title", "summary": "Body", "source": "hackernews"}
    ]


def test_failing_judge_is_not_called_again():
    items = [_candidate(f"https://a.test/{n}", 100 - n) for n in range(3)]
    judge = Judge({})

    kept, rejected = filter_selection(
        items, _cfg(max_stories=2), {items[0].url: Verdict(0.0, 0.0)}, judge
    )

    assert [item.url for item in kept] == [items[1].url, items[2].url]
    assert [item.url for item in rejected] == [items[0].url]
    assert len(judge.calls) == 1


def test_worker_scores_each_item_with_the_model(tmp_path):
    (tmp_path / "jev_style_decision_gguf.py").write_text(
        "class JevStyleDecisionGGUF:\n"
        "    def __init__(self, model_dir, **kw):\n"
        "        pass\n"
        "    def decide_many(self, state, questions):\n"
        "        if state['title'] == 'too long':\n"
        "            raise ValueError('over budget')\n"
        "        return [{'probabilities': {'true': p}} for p in (0.8, 0.3)]\n"
        "    def close(self):\n"
        "        pass\n",
        encoding="utf-8",
    )
    records = _records("https://a.test/1", "https://a.test/2")
    records[0]["title"] = "too long"

    verdicts = run_jev(records, _cfg(ai_jev_dir=str(tmp_path)))

    assert verdicts == {"https://a.test/2": Verdict(0.8, 0.3)}


def test_missing_python_returns_empty(capsys):
    assert run_jev(_records("https://a.test/1"), _cfg(ai_python="/nonexistent")) == {}
    assert "تعذّر" in capsys.readouterr().err


def test_missing_model_returns_empty_with_reason(tmp_path, capsys):
    cfg = _cfg(ai_jev_dir=str(tmp_path / "absent"))

    assert run_jev(_records("https://a.test/1"), cfg) == {}
    assert "jev_style_decision_gguf" in capsys.readouterr().err


def test_timeout_keeps_finished_lines(tmp_path, monkeypatch, capsys):
    _fake_worker(
        tmp_path,
        monkeypatch,
        "print(json.dumps({'url': 'https://a.test/1', 'tech': 0.9, 'promo': 0.1}), flush=True)\n"
        "time.sleep(30)\n",
    )
    monkeypatch.setattr(ai, "TIMEOUT_BASE_SECONDS", 2)
    monkeypatch.setattr(ai, "TIMEOUT_PER_ITEM_SECONDS", 0)

    verdicts = run_jev(_records("https://a.test/1", "https://a.test/2"), _cfg())

    assert verdicts == {"https://a.test/1": GOOD}
    assert "المهلة" in capsys.readouterr().err


def test_bad_lines_are_ignored(tmp_path, monkeypatch):
    lines = [
        "loading model...",
        "[1, 2]",
        '{"url": "https://other.test/", "tech": 0.9, "promo": 0.1}',
        '{"url": "https://a.test/1", "tech": 7, "promo": 0.1}',
        '{"url": "https://a.test/2", "tech": NaN, "promo": 0.1}',
        '{"url": ["x"], "tech": 0.9, "promo": 0.1}',
        '{"url": "https://a.test/3", "tech": 0.9, "promo": 0.1}',
    ]
    _fake_worker(tmp_path, monkeypatch, f"print({chr(10).join(lines)!r})\n")

    verdicts = run_jev(_records(*(f"https://a.test/{n}" for n in (1, 2, 3))), _cfg())

    assert verdicts == {"https://a.test/3": GOOD}


def test_corrupt_cache_loads_empty(tmp_path):
    path = tmp_path / "ai_decisions.json"
    path.write_text("{oops", encoding="utf-8")

    assert load_decisions(path) == {}


def test_bad_cache_entries_are_skipped(tmp_path):
    path = tmp_path / "ai_decisions.json"
    path.write_text(
        json.dumps({"a": {"tech": "x"}, "b": [], "c": {"tech": 0.9, "promo": 0.1}}),
        encoding="utf-8",
    )

    assert load_decisions(path) == {"c": GOOD}


def test_decisions_round_trip(tmp_path):
    path = tmp_path / "new" / "ai_decisions.json"

    save_decisions(path, {"https://a.test/1": GOOD})

    assert load_decisions(path) == {"https://a.test/1": GOOD}


def test_absurd_worker_values_do_not_crash(tmp_path, monkeypatch):
    huge = '{"url": "https://a.test/1", "tech": 1' + "0" * 400 + ', "promo": 0.1}'
    good = '{"url": "https://a.test/2", "tech": 0.9, "promo": 0.1}'
    _fake_worker(
        tmp_path, monkeypatch, f"print({huge!r})\nprint('[' * 100000)\nprint({good!r})\n"
    )

    verdicts = run_jev(_records("https://a.test/1", "https://a.test/2"), _cfg())

    assert verdicts == {"https://a.test/2": GOOD}


def test_absurd_cache_values_do_not_crash(tmp_path):
    huge = tmp_path / "huge.json"
    huge.write_text('{"a": {"tech": 1' + "0" * 400 + ', "promo": 0.1}}', encoding="utf-8")
    deep = tmp_path / "deep.json"
    deep.write_text("[" * 100000, encoding="utf-8")

    assert load_decisions(huge) == {}
    assert load_decisions(deep) == {}


def test_one_failing_item_does_not_stop_the_rest(tmp_path, capsys):
    (tmp_path / "jev_style_decision_gguf.py").write_text(
        "class JevStyleDecisionGGUF:\n"
        "    def __init__(self, model_dir, **kw):\n"
        "        pass\n"
        "    def decide_many(self, state, questions):\n"
        "        if state['title'] == 'decode':\n"
        "            raise RuntimeError('jev-score: decode failed')\n"
        "        if state['title'] == 'nan':\n"
        "            raise FloatingPointError('non-finite decision scores')\n"
        "        return [{'probabilities': {'true': p}} for p in (0.9, 0.1)]\n"
        "    def close(self):\n"
        "        pass\n",
        encoding="utf-8",
    )
    records = _records("https://a.test/1", "https://a.test/2", "https://a.test/3")
    records[0]["title"] = "decode"
    records[1]["title"] = "nan"

    verdicts = run_jev(records, _cfg(ai_jev_dir=str(tmp_path)))

    assert verdicts == {"https://a.test/3": GOOD}
    assert "لم يُحكم على 2" in capsys.readouterr().err


def test_github_projects_are_exempt_from_the_promo_threshold():
    promoted = _candidate("https://github.com/a/promoted", source=SourceType.GITHUB)
    off_topic = _candidate("https://github.com/a/off-topic", source=SourceType.GITHUB)
    judge = Judge({promoted.url: Verdict(0.9, 1.0), off_topic.url: Verdict(0.0, 0.0)})

    kept, rejected = filter_selection([promoted, off_topic], _cfg(), {}, judge)

    assert kept == [promoted]
    assert rejected == [off_topic]


def test_without_rejected_applies_stored_verdicts():
    bad, good, unjudged = (_candidate(f"https://a.test/{n}") for n in ("bad", "good", "new"))
    arabic = _candidate("https://a.test/ar", lang="ar")
    decisions = {bad.url: Verdict(0.0, 0.0), good.url: GOOD, arabic.url: Verdict(0.0, 0.0)}

    kept = ai.without_rejected([bad, good, unjudged, arabic], _cfg(), decisions)

    assert [item.url for item in kept] == [good.url, unjudged.url, arabic.url]


def test_judge_rest_asks_only_about_unjudged_items_in_batches(monkeypatch):
    monkeypatch.setattr(ai, "JUDGE_BATCH", 2)
    items = [_candidate(f"https://a.test/{n}") for n in range(5)]
    arabic = _candidate("https://a.test/ar", lang="ar")
    decisions = {items[0].url: GOOD}
    judge = Judge({item.url: GOOD for item in items})

    ai.judge_rest([*items, arabic], decisions, judge)

    assert judge.calls == [[items[1].url, items[2].url], [items[3].url, items[4].url]]
    assert set(decisions) == {item.url for item in items}


def test_judge_rest_stops_when_the_model_breaks(monkeypatch):
    monkeypatch.setattr(ai, "JUDGE_BATCH", 1)
    judge = Judge({})

    ai.judge_rest([_candidate("https://a.test/1"), _candidate("https://a.test/2")], {}, judge)

    assert len(judge.calls) == 1

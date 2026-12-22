"""Tests for the build CLI pipeline."""

import json
import shutil
import threading
from http.client import HTTPConnection
from pathlib import Path
from typing import ClassVar

import pytest
from conftest import FIXTURES_DIR, make_item
from markupsafe import escape
from trend_radar.models import SourceType

from ntech_builder import cli
from ntech_builder.ai import Verdict
from ntech_builder.collect import Collected, load_offline
from ntech_builder.issue import Issue
from ntech_builder.pdf import make_pdf

FIXTURE = str(FIXTURES_DIR / "items.json")
NOW_BUILD = "2026-10-09T12:00:00+03:00"


def _no_pdf(html_path: Path, pdf_path: Path) -> bool:
    return False


def _offline_args(data: Path, out: Path, now: str = NOW_BUILD) -> list[str]:
    return [
        "build",
        "--offline",
        FIXTURE,
        "--now",
        now,
        "--data",
        str(data),
        "--out",
        str(out),
    ]


def test_offline_build(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "make_pdf", _no_pdf)
    data, out = tmp_path / "data", tmp_path / "site"

    code = cli.main(_offline_args(data, out))

    assert code == 0
    assert (out / "index.html").exists()
    assert (data / "history.json").exists()
    assert (data / "current.json").exists()


def test_too_few_items_keeps_site(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "make_pdf", _no_pdf)
    small = tmp_path / "small.json"
    small.write_text(json.dumps([make_item().to_dict() for _ in range(5)]), encoding="utf-8")
    data, out = tmp_path / "data", tmp_path / "site"
    out.mkdir()
    (out / "index.html").write_text("OLD", encoding="utf-8")

    code = cli.main([
        "build",
        "--offline",
        str(small),
        "--now",
        NOW_BUILD,
        "--data",
        str(data),
        "--out",
        str(out),
    ])

    assert code == 1
    assert (out / "index.html").read_text(encoding="utf-8") == "OLD"
    assert not (data / "current.json").exists()
    assert not (data / "history.json").exists()


def test_bad_config_exit_2(tmp_path):
    config = tmp_path / "bad.yaml"
    config.write_text("filters:\n  min_score: high\n", encoding="utf-8")
    data, out = tmp_path / "data", tmp_path / "site"

    code = cli.main([
        "build",
        "--config",
        str(config),
        "--offline",
        FIXTURE,
        "--now",
        NOW_BUILD,
        "--data",
        str(data),
        "--out",
        str(out),
    ])

    assert code == 2


def test_issue_size_capped_and_reported(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, "make_pdf", _no_pdf)
    config = tmp_path / "capped.yaml"
    config.write_text(
        "build:\n  min_items: 5\nissue:\n  max_stories: 10\n  max_per_section: 4\n",
        encoding="utf-8",
    )
    data, out = tmp_path / "data", tmp_path / "site"

    code = cli.main(["build", "--config", str(config), *_offline_args(data, out)[1:]])

    assert code == 0
    issue = Issue.from_dict(json.loads((data / "current.json").read_text(encoding="utf-8")))
    assert sum(len(section.stories) for section in issue.sections) == 10
    assert all(len(section.stories) <= 4 for section in issue.sections)
    assert "over_cap: " in capsys.readouterr().out


def test_min_items_counts_selected_stories(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "make_pdf", _no_pdf)
    config = tmp_path / "tiny.yaml"
    config.write_text("build:\n  min_items: 25\nissue:\n  max_stories: 10\n", encoding="utf-8")
    data, out = tmp_path / "data", tmp_path / "site"

    code = cli.main(["build", "--config", str(config), *_offline_args(data, out)[1:]])

    assert code == 1
    assert not (data / "current.json").exists()


def test_midnight_freeze(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "make_pdf", _no_pdf)
    data, out = tmp_path / "data", tmp_path / "site"

    first = cli.main(_offline_args(data, out, "2026-10-09T23:30:00+03:00"))
    second = cli.main(_offline_args(data, out, "2026-10-10T00:30:00+03:00"))

    assert first == 0
    assert second == 0
    assert (data / "issues" / "2026-10-09.json").exists()
    assert (out / "issues" / "2026-10-09" / "index.html").exists()
    assert "العدد 2" in (out / "index.html").read_text(encoding="utf-8")


def test_pdfs_survive_rebuild(tmp_path, monkeypatch):
    produced = []
    sources = []

    def recording_pdf(html_path: Path, pdf_path: Path) -> bool:
        produced.append(pdf_path)
        sources.append(html_path)
        pdf_path.write_bytes(b"%PDF-fake")
        return True

    monkeypatch.setattr(cli, "make_pdf", recording_pdf)
    data, out = tmp_path / "data", tmp_path / "site"

    cli.main(_offline_args(data, out, "2026-10-09T23:30:00+03:00"))
    cli.main(_offline_args(data, out, "2026-10-10T00:30:00+03:00"))
    stored_pdf = data / "pdfs" / "ntech-2026-10-09.pdf"
    frozen_pdf = out / "issues" / "2026-10-09" / "ntech-2026-10-09.pdf"
    assert stored_pdf.exists()
    assert frozen_pdf.exists()

    shutil.rmtree(out)
    cli.main(_offline_args(data, out, "2026-10-10T12:00:00+03:00"))

    assert frozen_pdf.exists()
    assert produced == [stored_pdf]
    assert sources[0].name == "print.html" and sources[0].exists()
    issue_page = (out / "issues" / "2026-10-09" / "index.html").read_text(encoding="utf-8")
    assert 'href="ntech-2026-10-09.pdf"' in issue_page


def _issue(date_iso: str) -> Issue:
    return Issue.from_dict({
        "number": 1,
        "date": date_iso,
        "built_at": "2026-10-09T12:00:00+00:00",
        "breaking": None,
        "lead": None,
        "seconds": [],
        "latest": [],
        "radar": [],
        "feature": None,
        "most_engaged": [],
        "dev_blogs": [],
        "sections": [],
    })


def test_copy_pdfs_places_stored_pdfs_in_out(tmp_path):
    pdf_dir = tmp_path / "pdfs"
    pdf_dir.mkdir()
    (pdf_dir / "ntech-2026-10-01.pdf").write_bytes(b"%PDF-stored")
    out = tmp_path / "site"

    cli._copy_pdfs(pdf_dir, out, [_issue("2026-10-01")])
    copied = out / "issues" / "2026-10-01" / "ntech-2026-10-01.pdf"
    assert copied.read_bytes() == b"%PDF-stored"

    copied.write_bytes(b"stale")
    cli._copy_pdfs(pdf_dir, out, [_issue("2026-10-01")])
    assert copied.read_bytes() == b"%PDF-stored"


def test_pdf_missing_browser(monkeypatch, tmp_path):
    monkeypatch.setattr("ntech_builder.pdf.shutil.which", lambda name: None)
    html_path = tmp_path / "page.html"
    html_path.write_text("<html></html>", encoding="utf-8")
    pdf_path = tmp_path / "page.pdf"

    ok = make_pdf(html_path, pdf_path)

    assert ok is False
    assert not pdf_path.exists()


def test_offline_skips_translation(tmp_path, monkeypatch):
    class FailTranslator:
        def __init__(self, *args, **kwargs):
            raise AssertionError("Translator must not be instantiated in --offline mode")

    monkeypatch.setattr(cli, "Translator", FailTranslator)
    data, out = tmp_path / "data", tmp_path / "site"

    code = cli.main(_offline_args(data, out))

    assert code == 0


def test_translation_keeps_github_repo_titles(tmp_path, monkeypatch):
    class FakeTranslator:
        def __init__(self, target=None, cache_path=None):
            self.target = target

        def translate_items(self, items):
            for item in items:
                item.extra["original_title"] = item.title
                item.extra["original_description"] = item.description
                item.extra["translated_to"] = self.target
                item.title = f"مترجم {item.title}"
                item.description = f"مترجم {item.description}"
            return items

    monkeypatch.setattr(cli, "Translator", FakeTranslator)
    monkeypatch.setattr(cli, "collect", lambda cfg: Collected(cli.load_offline(Path(FIXTURE)), [], []))
    config = tmp_path / "config.yaml"
    config.write_text(
        "filters:\n  spam_patterns: []\n  github_repo_spam: []\n", encoding="utf-8"
    )
    data, out = tmp_path / "data", tmp_path / "site"

    code = cli.main([
        "build",
        "--config",
        str(config),
        "--now",
        NOW_BUILD,
        "--data",
        str(data),
        "--out",
        str(out),
    ])

    assert code == 0
    issue = json.loads((data / "current.json").read_text(encoding="utf-8"))
    stories = _all_stories(issue)
    github = [story for story in stories if story["source"] == "github"]
    others = [story for story in stories if story["source"] != "github"]
    assert github and others
    assert all(not story["title"].startswith("مترجم ") for story in github)
    fixture = json.loads(Path(FIXTURE).read_text(encoding="utf-8"))
    untranslated = {entry["title"] for entry in fixture if entry["source"] == "github"}
    assert {story["title"] for story in github} <= untranslated
    assert all(story["title"].startswith("مترجم ") for story in others)


def _all_stories(issue: dict) -> list[dict]:
    slots = [
        issue["breaking"],
        issue["lead"],
        issue["feature"],
        *issue["seconds"],
        *issue["latest"],
        *issue["radar"],
        *issue["most_engaged"],
        *issue["dev_blogs"],
    ]
    stories = [story for story in slots if story]
    for section in issue["sections"]:
        stories.extend(section["stories"])
    return stories


def test_native_arabic_items_skip_translation(tmp_path, monkeypatch):
    class SpyTranslator:
        seen_urls: ClassVar[list[str]] = []

        def __init__(self, target=None, cache_path=None):
            pass

        def translate_items(self, items):
            SpyTranslator.seen_urls = [item.url for item in items]
            for item in items:
                item.extra["original_title"] = item.title
                item.title = f"مترجم {item.title}"
            return items

    arabic = make_item(
        source=SourceType.RSS,
        title="خبر عربي تقني جديد",
        url="https://aitnews.example/1",
        extra={"lang": "ar", "feed": "البوابة العربية للأخبار التقنية"},
    )
    fixture_items = cli.load_offline(Path(FIXTURE))
    monkeypatch.setattr(cli, "Translator", SpyTranslator)
    monkeypatch.setattr(cli, "collect", lambda cfg: Collected(fixture_items + [arabic], [], []))
    config = tmp_path / "config.yaml"
    config.write_text(
        "filters:\n  spam_patterns: []\n  github_repo_spam: []\n", encoding="utf-8"
    )
    data, out = tmp_path / "data", tmp_path / "site"

    code = cli.main([
        "build",
        "--config",
        str(config),
        "--now",
        NOW_BUILD,
        "--data",
        str(data),
        "--out",
        str(out),
    ])

    assert code == 0
    assert arabic.url not in SpyTranslator.seen_urls
    issue = json.loads((data / "current.json").read_text(encoding="utf-8"))
    story = next(s for s in _all_stories(issue) if s["url"] == arabic.url)
    assert story["title"] == "خبر عربي تقني جديد"
    assert story["section"] == "arabic"
    assert story["translated"] is True
    assert story["source_label"] == "البوابة العربية للأخبار التقنية"


def test_restore_name_titles_keeps_repo_and_product_names():
    from trend_radar.models import SourceType

    from tests.conftest import make_item

    items = [
        make_item(title="owner/repo", source=SourceType.GITHUB),
        make_item(title="Voicera", source=SourceType.PRODUCTHUNT),
        make_item(title="A story", source=SourceType.HACKERNEWS),
    ]
    for item in items:
        item.extra["original_title"] = item.title
        item.title = f"مترجم {item.title}"

    cli.restore_name_titles(items)

    assert [item.title for item in items] == ["owner/repo", "Voicera", "مترجم A story"]


def _ai_build_args(tmp_path: Path, monkeypatch) -> list[str]:
    monkeypatch.setattr(cli, "make_pdf", _no_pdf)
    monkeypatch.setattr(cli, "collect", lambda cfg: Collected(load_offline(Path(FIXTURE)), [], []))
    config = tmp_path / "ai.yaml"
    config.write_text(
        "build:\n  min_items: 5\n  translate: false\nai:\n  enabled: true\n", encoding="utf-8"
    )
    data, out = tmp_path / "data", tmp_path / "site"
    online = [arg for arg in _offline_args(data, out) if arg not in ("--offline", FIXTURE)]
    return [*online, "--config", str(config)]


def _story_urls(data: Path) -> set[str]:
    issue = Issue.from_dict(json.loads((data / "current.json").read_text(encoding="utf-8")))
    return {story.url for section in issue.sections for story in section.stories}


def test_build_drops_rejected_stories(tmp_path, monkeypatch, capsys):
    rejected: list[dict] = []

    def judge(records, cfg):
        if not rejected:
            rejected.append(next(r for r in records if r["source"] != "youtube"))
        return {
            r["url"]: Verdict(0.0 if r["url"] == rejected[0]["url"] else 0.9, 0.0)
            for r in records
        }

    monkeypatch.setattr(cli, "run_jev", judge)

    code = cli.main(_ai_build_args(tmp_path, monkeypatch))

    assert code == 0
    assert rejected[0]["url"] not in _story_urls(tmp_path / "data")
    assert rejected[0]["url"] in (tmp_path / "data" / "ai_decisions.json").read_text("utf-8")
    output = capsys.readouterr().out
    assert "استبعد الذكاء الاصطناعي: 1" in output
    assert rejected[0]["title"] in output


def test_build_ignores_ai_when_it_rejects_everything(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(
        cli, "run_jev", lambda records, cfg: {r["url"]: Verdict(0.0, 1.0) for r in records}
    )

    code = cli.main(_ai_build_args(tmp_path, monkeypatch))

    assert code == 0
    assert len(_story_urls(tmp_path / "data")) >= 5
    assert "تجاهل الفرز" in capsys.readouterr().err
    assert 'data-source="' in (tmp_path / "site" / "mine.html").read_text("utf-8")


def test_feed_page_holds_every_unrejected_candidate(tmp_path, monkeypatch):
    rejected: list[str] = []

    def judge(records, cfg):
        if not rejected:
            rejected.append(next(r["url"] for r in records if r["source"] != "youtube"))
        return {r["url"]: Verdict(0.0 if r["url"] == rejected[0] else 0.9, 0.0) for r in records}

    args = _ai_build_args(tmp_path, monkeypatch)
    (tmp_path / "ai.yaml").write_text(
        "build:\n  min_items: 5\n  translate: false\nai:\n  enabled: true\n"
        "issue:\n  max_stories: 10\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(cli, "run_jev", judge)

    assert cli.main(args) == 0

    page = (tmp_path / "site" / "mine.html").read_text(encoding="utf-8")
    assert page.count('data-source="') > 10
    assert str(escape(rejected[0])) not in page
    assert len(_story_urls(tmp_path / "data")) <= 10


def test_offline_build_never_calls_model(tmp_path, monkeypatch):
    def judge(records, cfg):
        raise AssertionError("offline builds must not run the model")

    args = _ai_build_args(tmp_path, monkeypatch)
    monkeypatch.setattr(cli, "run_jev", judge)

    code = cli.main([*args, "--offline", FIXTURE])

    assert code == 0
    assert not (tmp_path / "data" / "ai_decisions.json").exists()


def test_verdicts_survive_an_interrupted_build(tmp_path, monkeypatch):
    rounds: list[list[dict]] = []

    def judge(records, cfg):
        rounds.append(records)
        if len(rounds) > 1:
            raise KeyboardInterrupt
        first = next(r for r in records if r["source"] != "youtube")
        return {r["url"]: Verdict(0.0 if r is first else 0.9, 0.0) for r in records}

    args = _ai_build_args(tmp_path, monkeypatch)
    config = tmp_path / "ai.yaml"
    config.write_text(
        config.read_text("utf-8") + "issue:\n  max_stories: 10\n  max_source_share: 1.0\n", "utf-8"
    )
    monkeypatch.setattr(cli, "run_jev", judge)

    with pytest.raises(KeyboardInterrupt):
        cli.main(args)

    saved = json.loads((tmp_path / "data" / "ai_decisions.json").read_text("utf-8"))
    assert {r["url"] for r in rounds[0]} == set(saved)


def test_online_build_adds_link_previews_and_translates_new_summaries(tmp_path, monkeypatch):
    chosen: dict[str, str] = {}

    def fake_enrich(items, cache_path, keep, fetch=None):
        item = next(item for item in items if item.source.value != "youtube")
        item.description = "An English summary taken from the page itself."
        item.extra.update(preview_summary=True, image="https://cdn.test/a.jpg", image_width=1200)
        chosen["url"], chosen["cache"] = item.url, cache_path.name
        return 1

    class FakeTranslator:
        def __init__(self, target=None, cache_path=None):
            pass

        def translate_items(self, items):
            return items

        def translate(self, text):
            return "ملخص مترجم من الصفحة"

    monkeypatch.setattr(cli, "make_pdf", _no_pdf)
    monkeypatch.setattr(cli, "Translator", FakeTranslator)
    monkeypatch.setattr(cli, "enrich", fake_enrich)
    monkeypatch.setattr(cli, "collect", lambda cfg: Collected(load_offline(Path(FIXTURE)), [], []))
    config = tmp_path / "config.yaml"
    config.write_text("build:\n  min_items: 5\n", encoding="utf-8")
    data, out = tmp_path / "data", tmp_path / "site"
    online = [arg for arg in _offline_args(data, out) if arg not in ("--offline", FIXTURE)]

    assert cli.main([*online, "--config", str(config)]) == 0

    issue = json.loads((data / "current.json").read_text(encoding="utf-8"))
    story = next(story for story in _all_stories(issue) if story["url"] == chosen["url"])
    assert chosen["cache"] == "previews.json"
    assert story["summary"] == "ملخص مترجم من الصفحة"
    assert (story["image"], story["image_width"]) == ("https://cdn.test/a.jpg", 1200)


def test_offline_build_never_reads_pages(tmp_path, monkeypatch):
    def enrich(*args, **kwargs):
        raise AssertionError("offline builds must not read pages")

    monkeypatch.setattr(cli, "make_pdf", _no_pdf)
    monkeypatch.setattr(cli, "enrich", enrich)

    assert cli.main(_offline_args(tmp_path / "data", tmp_path / "site")) == 0


def _lab_item():
    return make_item(
        source=SourceType.RSS,
        title="A new model",
        url="https://anthropic.test/a",
        extra={"feed": "Anthropic News", "published": "2026-10-08T12:00:00+00:00"},
    )


def test_online_build_stores_lab_entries(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, "make_pdf", _no_pdf)
    collected = Collected(load_offline(Path(FIXTURE)), [], [_lab_item()])
    monkeypatch.setattr(cli, "collect", lambda cfg: collected)
    config = tmp_path / "config.yaml"
    config.write_text("build:\n  min_items: 5\n  translate: false\n", encoding="utf-8")
    data, out = tmp_path / "data", tmp_path / "site"
    online = [arg for arg in _offline_args(data, out) if arg not in ("--offline", FIXTURE)]

    assert cli.main([*online, "--config", str(config)]) == 0

    stored = json.loads((data / "labs.json").read_text(encoding="utf-8"))
    assert [(e["company"], e["url"]) for e in stored] == [("anthropic", "https://anthropic.test/a")]
    assert "المختبرات: 1" in capsys.readouterr().out


def test_an_aborted_build_still_keeps_lab_entries(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "collect", lambda cfg: Collected([], [], [_lab_item()]))
    config = tmp_path / "config.yaml"
    config.write_text("build:\n  translate: false\n", encoding="utf-8")
    data, out = tmp_path / "data", tmp_path / "site"
    online = [arg for arg in _offline_args(data, out) if arg not in ("--offline", FIXTURE)]

    assert cli.main([*online, "--config", str(config)]) == 1
    assert (data / "labs.json").exists()


def test_offline_build_leaves_stored_labs_untouched(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, "make_pdf", _no_pdf)
    data, out = tmp_path / "data", tmp_path / "site"
    data.mkdir()
    record = {
        "url": "https://anthropic.test/a",
        "company": "anthropic",
        "kind": "news",
        "title": "A new model",
        "summary": "",
        "original_title": "A new model",
        "original_summary": "",
        "published": "2026-10-08T12:00:00+00:00",
    }
    (data / "labs.json").write_text(json.dumps([record]), encoding="utf-8")

    assert cli.main(_offline_args(data, out)) == 0

    assert json.loads((data / "labs.json").read_text(encoding="utf-8")) == [record]
    assert "المختبرات: 1" in capsys.readouterr().out


def test_feed_stories_outside_the_issue_are_judged_too(tmp_path, monkeypatch, capsys):
    judged: list[dict] = []

    def judge(records, cfg):
        judged.extend(records)
        # Only the issue's own ten or so are fine, so whatever is turned down was outside it.
        return {
            r["url"]: Verdict(0.9 if len(judged) <= 10 else 0.0, 0.0) for r in records
        }

    args = _ai_build_args(tmp_path, monkeypatch)
    (tmp_path / "ai.yaml").write_text(
        "build:\n  min_items: 5\n  translate: false\nai:\n  enabled: true\n"
        "issue:\n  max_stories: 10\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(cli, "run_jev", judge)

    assert cli.main(args) == 0

    page = (tmp_path / "site" / "mine.html").read_text(encoding="utf-8")
    assert len(judged) > 10
    assert all(str(escape(record["url"])) not in page for record in judged[10:])
    assert len(_story_urls(tmp_path / "data")) == 10
    output = capsys.readouterr().out
    assert f"استُبعد من «خلاصتي»: {len(judged) - 10}" in output
    assert judged[-1]["title"] in output


def test_a_broken_model_is_not_asked_again_for_the_feed(tmp_path, monkeypatch):
    calls: list[int] = []
    monkeypatch.setattr(cli, "run_jev", lambda records, cfg: calls.append(len(records)) or {})

    assert cli.main(_ai_build_args(tmp_path, monkeypatch)) == 0

    assert len(calls) == 1


def test_served_pages_are_always_revalidated(tmp_path):
    (tmp_path / "index.html").write_text("page", encoding="utf-8")
    server = cli.site_server(tmp_path, 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        connection = HTTPConnection("127.0.0.1", server.server_address[1], timeout=5)
        connection.request("GET", "/index.html")
        assert connection.getresponse().headers["Cache-Control"] == "no-cache"
        connection.close()
    finally:
        server.shutdown()
        server.server_close()

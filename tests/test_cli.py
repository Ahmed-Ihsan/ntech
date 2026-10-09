"""Tests for the build CLI pipeline."""

import json
from pathlib import Path

from conftest import FIXTURES_DIR, make_item

from ntech_builder import cli
from ntech_builder.pdf import make_pdf

FIXTURE = str(FIXTURES_DIR / "items.json")
NOW_BUILD = "2026-10-09T12:00:00+03:00"


def _no_pdf(html_path: Path, pdf_path: Path) -> bool:
    return False


def _yes_pdf(html_path: Path, pdf_path: Path) -> bool:
    pdf_path.write_bytes(b"%PDF-fake")
    return True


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
    monkeypatch.setattr(cli, "make_pdf", _yes_pdf)
    data, out = tmp_path / "data", tmp_path / "site"

    cli.main(_offline_args(data, out, "2026-10-09T23:30:00+03:00"))
    cli.main(_offline_args(data, out, "2026-10-10T00:30:00+03:00"))
    frozen_pdf = out / "issues" / "2026-10-09" / "ntech-2026-10-09.pdf"
    assert frozen_pdf.exists()

    cli.main(_offline_args(data, out, "2026-10-10T12:00:00+03:00"))

    assert frozen_pdf.exists()
    issue_page = (out / "issues" / "2026-10-09" / "index.html").read_text(encoding="utf-8")
    assert 'href="ntech-2026-10-09.pdf"' in issue_page


def test_carry_pdfs_copies_and_keeps_existing(tmp_path):
    old_out = tmp_path / "old"
    new_out = tmp_path / "new"
    (old_out / "issues" / "2026-10-01").mkdir(parents=True)
    (new_out / "issues" / "2026-10-01").mkdir(parents=True)
    (old_out / "issues" / "2026-10-01" / "ntech-2026-10-01.pdf").write_bytes(b"pdf")
    (new_out / "issues" / "2026-10-01" / "ntech-2026-10-01.pdf").write_bytes(b"kept")

    cli._carry_pdfs(old_out, new_out)

    assert (new_out / "issues" / "2026-10-01" / "ntech-2026-10-01.pdf").read_bytes() == b"kept"
    (new_out / "issues" / "2026-10-01" / "ntech-2026-10-01.pdf").unlink()
    cli._carry_pdfs(old_out, new_out)
    assert (new_out / "issues" / "2026-10-01" / "ntech-2026-10-01.pdf").read_bytes() == b"pdf"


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

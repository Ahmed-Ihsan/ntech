"""Tests for ntech_builder.config."""

from pathlib import Path

import pytest

from ntech_builder.config import Config, ConfigError, load_config

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_load_default_config():
    cfg = load_config(REPO_ROOT / "ntech.yaml")
    assert cfg.timezone == "Asia/Riyadh"
    assert cfg.min_score == 20
    assert cfg.max_age_hours == 72
    assert cfg.min_items == 25


def test_source_weights_default():
    cfg = load_config(REPO_ROOT / "ntech.yaml")
    assert cfg.source_weights == {"youtube": 0.7}


def test_default_spam_patterns_cover_required_groups():
    cfg = load_config(REPO_ROOT / "ntech.yaml")
    for token in [
        "crack",
        "keygen",
        "kms",
        "activat",
        "nitro",
        "robux",
        "hwid",
        "aimbot",
        "cheat",
        "license",
        "serial",
        "full",
        "professional desktop software utility",
        "organic seo",
    ]:
        assert any(token in pattern for pattern in cfg.spam_patterns), token
    for token in [
        "adobe",
        "office",
        "windows",
        "autodesk",
        "studio",
        "cinema",
        "catia",
        "borisfx",
        "ashampoo",
        "aida",
        "exitlag",
        "imei",
        "anyunlock",
        "startallback",
        "coreldraw",
        "vegas",
        "photoshop",
        "premiere",
        "dvd",
    ]:
        assert any(token in pattern for pattern in cfg.github_repo_spam), token


def test_filter_defaults_defined_once():
    from_file = load_config(REPO_ROOT / "ntech.yaml")
    assert from_file.spam_patterns == Config().spam_patterns
    assert from_file.github_repo_spam == Config().github_repo_spam


def test_filter_defaults_nonempty():
    assert Config().spam_patterns
    assert Config().github_repo_spam


def test_spam_patterns_loaded_from_config(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text(
        "filters:\n  spam_patterns: [keygen, 'full[-_ ]?version']\n", encoding="utf-8"
    )
    cfg = load_config(path)
    assert cfg.spam_patterns == ["keygen", "full[-_ ]?version"]


def test_github_repo_spam_loaded_from_config(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text("filters:\n  github_repo_spam: ['winrar']\n", encoding="utf-8")
    cfg = load_config(path)
    assert cfg.github_repo_spam == ["winrar"]


def test_invalid_spam_regex_names_key(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text("filters:\n  spam_patterns: ['([']\n", encoding="utf-8")
    with pytest.raises(ConfigError) as exc_info:
        load_config(path)
    assert "filters.spam_patterns" in str(exc_info.value)


def test_invalid_github_repo_spam_regex_names_key(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text("filters:\n  github_repo_spam: ['([']\n", encoding="utf-8")
    with pytest.raises(ConfigError) as exc_info:
        load_config(path)
    assert "filters.github_repo_spam" in str(exc_info.value)


def test_bad_config_names_key(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text("filters:\n  min_score: high\n", encoding="utf-8")
    with pytest.raises(ConfigError) as exc_info:
        load_config(path)
    assert "filters.min_score" in str(exc_info.value)


def test_unknown_timezone(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text("site:\n  timezone: Mars/Base\n", encoding="utf-8")
    with pytest.raises(ConfigError) as exc_info:
        load_config(path)
    assert "site.timezone" in str(exc_info.value)

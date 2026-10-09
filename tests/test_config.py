"""Tests for ntech_builder.config."""

from pathlib import Path

import pytest

from ntech_builder.config import ConfigError, load_config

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

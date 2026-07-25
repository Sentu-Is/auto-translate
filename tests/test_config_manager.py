from __future__ import annotations

import json

import pytest

from src.config_manager import (
    ConfigManager,
    ConfigParseError,
    ConfigValidationError,
)


def test_creates_default_configuration(tmp_path):
    path = tmp_path / "config.json"
    manager = ConfigManager(path)

    config = manager.load()

    assert path.exists()
    assert config["translation"]["model"] == "Helsinki-NLP/opus-mt-es-en"
    assert config["hotkeys"]["translate_selection"] == "F8"


def test_invalid_json_is_not_destroyed(tmp_path):
    path = tmp_path / "config.json"
    invalid = '{"translation": '
    path.write_text(invalid, encoding="utf-8")

    with pytest.raises(ConfigParseError):
        ConfigManager(path).load()

    assert path.read_text(encoding="utf-8") == invalid


def test_partial_config_is_merged_with_defaults(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"translation": {"device": "cpu"}}), encoding="utf-8")

    config = ConfigManager(path).load()

    assert config["translation"]["device"] == "cpu"
    assert config["translation"]["num_beams"] == 1


def test_rejects_invalid_range(tmp_path):
    manager = ConfigManager(tmp_path / "config.json")
    config = manager.defaults()
    config["behavior"]["copy_timeout_ms"] = 0

    with pytest.raises(ConfigValidationError) as error:
        manager.save(config)

    assert "copy_timeout_ms" in str(error.value)


def test_rejects_duplicate_hotkeys(tmp_path):
    manager = ConfigManager(tmp_path / "config.json")
    config = manager.defaults()
    config["hotkeys"]["restore_original"] = "f8"

    with pytest.raises(ConfigValidationError):
        manager.save(config)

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
    assert config["translation"]["provider"] == "deepl"
    assert config["translation"]["target_language"] == "EN-US"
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
    config = ConfigManager.defaults()
    config["translation"] = {
        "provider": "deepl",
        "target_language": "EN-GB",
    }
    path.write_text(json.dumps(config), encoding="utf-8")

    loaded = ConfigManager(path).load()

    assert loaded["translation"]["target_language"] == "EN-GB"
    assert loaded["translation"]["retry_attempts"] == 2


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


def test_migrates_marian_config_with_backup(tmp_path):
    path = tmp_path / "config.json"
    legacy = {
        "translation": {
            "model": "Helsinki-NLP/opus-mt-es-en",
            "source_language": "es",
            "target_language": "en",
            "device": "cpu",
            "num_beams": 3,
            "use_cache": False,
        },
        "hotkeys": {
            "translate_selection": "F9",
            "translate_clipboard": "Ctrl+Shift+F8",
            "restore_original": "F7",
        },
        "behavior": ConfigManager.defaults()["behavior"],
        "interface": ConfigManager.defaults()["interface"],
        "logging": ConfigManager.defaults()["logging"],
    }
    original = json.dumps(legacy)
    path.write_text(original, encoding="utf-8")

    migrated = ConfigManager(path).load()

    backups = list(tmp_path.glob("config.marian-backup-*.json"))
    assert len(backups) == 1
    assert backups[0].read_text(encoding="utf-8") == original
    assert migrated["translation"]["provider"] == "deepl"
    assert migrated["translation"]["target_language"] == "EN-US"
    assert migrated["translation"]["use_cache"] is False
    assert "model" not in migrated["translation"]
    assert "device" not in migrated["translation"]
    assert "num_beams" not in migrated["translation"]
    assert migrated["hotkeys"]["translate_selection"] == "F9"

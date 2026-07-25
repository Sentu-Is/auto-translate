from __future__ import annotations

import copy
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DEFAULT_CONFIG: dict[str, Any] = {
    "translation": {
        "model": "Helsinki-NLP/opus-mt-es-en",
        "source_language": "es",
        "target_language": "en",
        "device": "auto",
        "max_input_characters": 2000,
        "num_beams": 1,
        "use_cache": True,
        "persistent_cache": False,
        "cache_max_entries": 512,
    },
    "hotkeys": {
        "translate_selection": "F8",
        "translate_clipboard": "Ctrl+Shift+F8",
        "restore_original": "F7",
    },
    "behavior": {
        "select_all_before_copy": True,
        "replace_selected_text": True,
        "preserve_original_clipboard": True,
        "restore_clipboard_after_paste": False,
        "copy_timeout_ms": 1500,
        "selection_settle_ms": 60,
        "paste_delay_ms": 30,
        "start_minimized": False,
        "minimize_to_tray": True,
        "start_with_windows": False,
    },
    "interface": {
        "language": "es",
        "show_notifications": True,
        "show_translation_preview": False,
        "show_timing": True,
    },
    "logging": {
        "level": "INFO",
        "keep_days": 7,
        "log_full_text_debug": False,
    },
    "glossary": {
        "enabled": True,
        "path": "glossary.json",
    },
}


class ConfigError(Exception):
    """Base configuration error."""


class ConfigParseError(ConfigError):
    """The JSON file cannot be parsed."""


class ConfigValidationError(ConfigError):
    """The configuration has invalid values."""

    def __init__(self, errors: list[str]) -> None:
        self.errors = errors
        super().__init__("; ".join(errors))


@dataclass(frozen=True)
class ConfigPaths:
    config: Path
    example: Path


class ConfigManager:
    """Loads, validates and atomically saves external JSON configuration."""

    HOTKEY_RE = re.compile(
        r"^(?:(?:Ctrl|Alt|Shift|Win)\+)*(?:F(?:[1-9]|1[0-9]|2[0-4])|"
        r"[A-Z0-9]|Space|Tab|Escape|Insert|Delete|Home|End|PageUp|PageDown)$",
        re.IGNORECASE,
    )

    def __init__(self, config_path: Path, example_path: Path | None = None) -> None:
        self.paths = ConfigPaths(
            config=config_path,
            example=example_path or config_path.with_name("config.example.json"),
        )

    @staticmethod
    def defaults() -> dict[str, Any]:
        return copy.deepcopy(DEFAULT_CONFIG)

    def ensure_exists(self) -> bool:
        """Create the user config only when absent. Returns True if created."""
        if self.paths.config.exists():
            return False
        self.save(self.defaults())
        return True

    def load(self) -> dict[str, Any]:
        self.ensure_exists()
        try:
            raw = self.paths.config.read_text(encoding="utf-8")
            loaded = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ConfigParseError(
                f"JSON inválido en línea {exc.lineno}, columna {exc.colno}: {exc.msg}"
            ) from exc
        except OSError as exc:
            raise ConfigError(f"No se pudo leer la configuración: {exc}") from exc
        if not isinstance(loaded, dict):
            raise ConfigValidationError(["La raíz debe ser un objeto JSON"])
        merged = _deep_merge(self.defaults(), loaded)
        self.validate(merged)
        return merged

    def save(self, config: Mapping[str, Any]) -> None:
        materialized = copy.deepcopy(dict(config))
        self.validate(materialized)
        self.paths.config.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.paths.config.with_suffix(self.paths.config.suffix + ".tmp")
        try:
            temporary.write_text(
                json.dumps(materialized, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            temporary.replace(self.paths.config)
        except OSError as exc:
            raise ConfigError(f"No se pudo guardar la configuración: {exc}") from exc

    def restore_defaults(self) -> dict[str, Any]:
        defaults = self.defaults()
        self.save(defaults)
        return defaults

    def write_example(self) -> None:
        self.paths.example.write_text(
            json.dumps(self.defaults(), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    @classmethod
    def validate(cls, config: Mapping[str, Any]) -> None:
        errors: list[str] = []
        required_sections = {
            "translation",
            "hotkeys",
            "behavior",
            "interface",
            "logging",
        }
        for section in required_sections:
            if not isinstance(config.get(section), Mapping):
                errors.append(f"'{section}' debe ser un objeto")
        if errors:
            raise ConfigValidationError(errors)

        translation = config["translation"]
        cls._require_string(translation, "model", errors)
        cls._require_string(translation, "source_language", errors)
        cls._require_string(translation, "target_language", errors)
        device = translation.get("device")
        if not isinstance(device, str) or device.lower() not in {"auto", "cpu", "cuda"}:
            errors.append("translation.device debe ser auto, cpu o cuda")
        cls._integer_range(translation, "max_input_characters", 1, 100_000, errors)
        cls._integer_range(translation, "num_beams", 1, 16, errors)
        cls._integer_range(translation, "cache_max_entries", 1, 100_000, errors)
        cls._require_bool(translation, "use_cache", errors)
        cls._require_bool(translation, "persistent_cache", errors)

        hotkeys = config["hotkeys"]
        for name in (
            "translate_selection",
            "translate_clipboard",
            "restore_original",
        ):
            value = hotkeys.get(name)
            if not isinstance(value, str) or not cls.HOTKEY_RE.fullmatch(value):
                errors.append(f"hotkeys.{name} no es una combinación admitida")
        normalized_hotkeys = [
            str(hotkeys.get(name, "")).casefold()
            for name in (
                "translate_selection",
                "translate_clipboard",
                "restore_original",
            )
        ]
        if len(set(normalized_hotkeys)) != len(normalized_hotkeys):
            errors.append("Los hotkeys deben ser diferentes")

        behavior = config["behavior"]
        for name in (
            "select_all_before_copy",
            "replace_selected_text",
            "preserve_original_clipboard",
            "restore_clipboard_after_paste",
            "start_minimized",
            "minimize_to_tray",
            "start_with_windows",
        ):
            cls._require_bool(behavior, name, errors)
        cls._integer_range(behavior, "copy_timeout_ms", 50, 10_000, errors)
        cls._integer_range(behavior, "selection_settle_ms", 0, 1_000, errors)
        cls._integer_range(behavior, "paste_delay_ms", 0, 5_000, errors)

        interface = config["interface"]
        cls._require_string(interface, "language", errors)
        for name in (
            "show_notifications",
            "show_translation_preview",
            "show_timing",
        ):
            cls._require_bool(interface, name, errors)

        logging_config = config["logging"]
        level = logging_config.get("level")
        if not isinstance(level, str) or level.upper() not in {
            "DEBUG",
            "INFO",
            "WARNING",
            "ERROR",
            "CRITICAL",
        }:
            errors.append("logging.level no es válido")
        cls._integer_range(logging_config, "keep_days", 1, 3650, errors)
        cls._require_bool(logging_config, "log_full_text_debug", errors)

        glossary = config.get("glossary", {})
        if glossary and not isinstance(glossary, Mapping):
            errors.append("'glossary' debe ser un objeto")
        elif glossary:
            cls._require_bool(glossary, "enabled", errors)
            cls._require_string(glossary, "path", errors)

        if errors:
            raise ConfigValidationError(errors)

    @staticmethod
    def _require_string(
        section: Mapping[str, Any], name: str, errors: list[str]
    ) -> None:
        if not isinstance(section.get(name), str) or not section.get(name, "").strip():
            errors.append(f"{name} debe ser texto no vacío")

    @staticmethod
    def _require_bool(section: Mapping[str, Any], name: str, errors: list[str]) -> None:
        if not isinstance(section.get(name), bool):
            errors.append(f"{name} debe ser booleano")

    @staticmethod
    def _integer_range(
        section: Mapping[str, Any],
        name: str,
        minimum: int,
        maximum: int,
        errors: list[str],
    ) -> None:
        value = section.get(name)
        if isinstance(value, bool) or not isinstance(value, int):
            errors.append(f"{name} debe ser entero")
        elif not minimum <= value <= maximum:
            errors.append(f"{name} debe estar entre {minimum} y {maximum}")


def _deep_merge(base: dict[str, Any], updates: Mapping[str, Any]) -> dict[str, Any]:
    for key, value in updates.items():
        if isinstance(value, Mapping) and isinstance(base.get(key), dict):
            base[key] = _deep_merge(base[key], value)
        else:
            base[key] = copy.deepcopy(value)
    return base

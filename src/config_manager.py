from __future__ import annotations

import copy
import json
import logging
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

LOGGER = logging.getLogger(__name__)
CONFIG_SCHEMA_VERSION = 2
LEGACY_TRANSLATION_KEYS = {
    "model",
    "device",
    "max_input_characters",
    "num_beams",
    "max_new_tokens",
    "model_path",
}

DEFAULT_CONFIG: dict[str, Any] = {
    "schema_version": CONFIG_SCHEMA_VERSION,
    "translation": {
        "provider": "deepl",
        "source_language": "ES",
        "target_language": "EN-US",
        "formality": "default",
        "preserve_formatting": True,
        "use_cache": True,
        "persistent_cache": False,
        "cache_max_entries": 512,
        "request_timeout_seconds": 10,
        "retry_attempts": 2,
    },
    "deepl": {
        "check_usage_on_startup": True,
        "usage_refresh_minutes": 15,
        "show_usage_warnings": True,
        "warning_threshold_percent": 80,
        "critical_threshold_percent": 95,
        "glossary_id": None,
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
        if self._needs_migration(loaded):
            loaded = self._migrate_legacy_config(loaded, raw)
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

    @staticmethod
    def _needs_migration(config: Mapping[str, Any]) -> bool:
        translation = config.get("translation")
        if not isinstance(translation, Mapping):
            return False
        return (
            config.get("schema_version") != CONFIG_SCHEMA_VERSION
            or translation.get("provider") != "deepl"
            or any(key in translation for key in LEGACY_TRANSLATION_KEYS)
        )

    def _migrate_legacy_config(
        self, legacy: Mapping[str, Any], original_json: str
    ) -> dict[str, Any]:
        backup_path = self._next_backup_path()
        try:
            backup_path.write_text(original_json, encoding="utf-8")
        except OSError as exc:
            raise ConfigError(
                "No se pudo crear el respaldo previo a la migración"
            ) from exc

        migrated = self.defaults()
        for key, value in legacy.items():
            if key not in {"schema_version", "translation", "deepl", "glossary"}:
                if isinstance(value, Mapping) and isinstance(migrated.get(key), dict):
                    migrated[key] = _deep_merge(migrated[key], value)
                else:
                    migrated[key] = copy.deepcopy(value)

        old_translation = legacy.get("translation", {})
        if isinstance(old_translation, Mapping):
            allowed = set(migrated["translation"])
            preserved = {
                key: copy.deepcopy(value)
                for key, value in old_translation.items()
                if key in allowed
            }
            source = str(old_translation.get("source_language", "ES")).upper()
            target = str(old_translation.get("target_language", "EN-US")).upper()
            preserved["source_language"] = "ES" if source == "ES" else source
            preserved["target_language"] = (
                "EN-US" if target in {"EN", "EN_US"} else target.replace("_", "-")
            )
            migrated["translation"] = _deep_merge(migrated["translation"], preserved)

        old_deepl = legacy.get("deepl")
        if isinstance(old_deepl, Mapping):
            migrated["deepl"] = _deep_merge(migrated["deepl"], old_deepl)

        migrated["schema_version"] = CONFIG_SCHEMA_VERSION
        self.validate(migrated)
        self.save(migrated)
        LOGGER.info("Configuración migrada a DeepL; respaldo=%s", backup_path.name)
        return migrated

    def _next_backup_path(self) -> Path:
        timestamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        candidate = self.paths.config.with_name(
            f"{self.paths.config.stem}.marian-backup-{timestamp}.json"
        )
        counter = 1
        while candidate.exists():
            candidate = self.paths.config.with_name(
                f"{self.paths.config.stem}.marian-backup-{timestamp}-{counter}.json"
            )
            counter += 1
        return candidate

    @classmethod
    def validate(cls, config: Mapping[str, Any]) -> None:
        errors: list[str] = []
        if config.get("schema_version") != CONFIG_SCHEMA_VERSION:
            errors.append(f"schema_version debe ser {CONFIG_SCHEMA_VERSION}")
        required_sections = {
            "translation",
            "deepl",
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
        if translation.get("provider") != "deepl":
            errors.append("translation.provider debe ser deepl")
        cls._require_string(translation, "source_language", errors)
        cls._require_string(translation, "target_language", errors)
        if translation.get("source_language") != "ES":
            errors.append("translation.source_language debe ser ES")
        if translation.get("target_language") not in {"EN-US", "EN-GB"}:
            errors.append("translation.target_language debe ser EN-US o EN-GB")
        if translation.get("formality") not in {
            "default",
            "more",
            "less",
            "prefer_more",
            "prefer_less",
        }:
            errors.append("translation.formality no es válida")
        cls._require_bool(translation, "preserve_formatting", errors)
        cls._integer_range(translation, "cache_max_entries", 1, 100_000, errors)
        cls._require_bool(translation, "use_cache", errors)
        cls._require_bool(translation, "persistent_cache", errors)
        cls._number_range(translation, "request_timeout_seconds", 1, 120, errors)
        cls._integer_range(translation, "retry_attempts", 0, 10, errors)

        deepl_config = config["deepl"]
        cls._require_bool(deepl_config, "check_usage_on_startup", errors)
        cls._integer_range(deepl_config, "usage_refresh_minutes", 1, 1440, errors)
        cls._require_bool(deepl_config, "show_usage_warnings", errors)
        cls._number_range(deepl_config, "warning_threshold_percent", 1, 100, errors)
        cls._number_range(deepl_config, "critical_threshold_percent", 1, 100, errors)
        warning = deepl_config.get("warning_threshold_percent")
        critical = deepl_config.get("critical_threshold_percent")
        if (
            isinstance(warning, (int, float))
            and not isinstance(warning, bool)
            and isinstance(critical, (int, float))
            and not isinstance(critical, bool)
            and warning >= critical
        ):
            errors.append(
                "deepl.warning_threshold_percent debe ser menor que critical_threshold_percent"
            )
        glossary_id = deepl_config.get("glossary_id")
        if glossary_id is not None and (
            not isinstance(glossary_id, str) or not glossary_id.strip()
        ):
            errors.append("deepl.glossary_id debe ser texto no vacío o null")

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

    @staticmethod
    def _number_range(
        section: Mapping[str, Any],
        name: str,
        minimum: float,
        maximum: float,
        errors: list[str],
    ) -> None:
        value = section.get(name)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            errors.append(f"{name} debe ser numérico")
        elif not minimum <= value <= maximum:
            errors.append(f"{name} debe estar entre {minimum} y {maximum}")


def _deep_merge(base: dict[str, Any], updates: Mapping[str, Any]) -> dict[str, Any]:
    for key, value in updates.items():
        if isinstance(value, Mapping) and isinstance(base.get(key), dict):
            base[key] = _deep_merge(base[key], value)
        else:
            base[key] = copy.deepcopy(value)
    return base

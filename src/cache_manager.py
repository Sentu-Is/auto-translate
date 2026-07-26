from __future__ import annotations

import hashlib
import json
import threading
import unicodedata
from collections import OrderedDict
from pathlib import Path

CACHE_KEY_SCHEMA_VERSION = 2


def normalize_cache_text(text: str) -> str:
    """Normalize Unicode and insignificant whitespace without changing case."""
    normalized = unicodedata.normalize("NFC", text)
    return " ".join(normalized.split())


def build_deepl_cache_key(
    text: str,
    *,
    source_language: str,
    target_language: str,
    formality: str,
    preserve_formatting: bool,
    glossary_id: str | None,
) -> str:
    payload = {
        "schema_version": CACHE_KEY_SCHEMA_VERSION,
        "text": normalize_cache_text(text),
        "provider": "deepl",
        "source_language": source_language.upper(),
        "target_language": target_language.upper(),
        "formality": formality.lower(),
        "preserve_formatting": preserve_formatting,
        "glossary_id": glossary_id,
    }
    canonical = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class CacheManager:
    """Thread-safe in-memory LRU cache with optional JSON persistence."""

    FORMAT_VERSION = 2

    def __init__(
        self,
        max_entries: int = 512,
        persistent_path: Path | None = None,
    ) -> None:
        if max_entries < 1:
            raise ValueError("max_entries debe ser positivo")
        self.max_entries = max_entries
        self.persistent_path = persistent_path
        self._entries: OrderedDict[str, str] = OrderedDict()
        self._lock = threading.RLock()
        if persistent_path is not None:
            self._load()

    def get(self, key: str) -> str | None:
        with self._lock:
            value = self._entries.get(key)
            if value is not None:
                self._entries.move_to_end(key)
            return value

    def set(self, key: str, value: str) -> None:
        with self._lock:
            self._entries[key] = value
            self._entries.move_to_end(key)
            while len(self._entries) > self.max_entries:
                self._entries.popitem(last=False)
            self._persist()

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()
            self._persist()

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)

    def _load(self) -> None:
        assert self.persistent_path is not None
        if not self.persistent_path.exists():
            return
        try:
            payload = json.loads(self.persistent_path.read_text(encoding="utf-8"))
            if payload.get("format_version") != self.FORMAT_VERSION:
                return
            entries = payload.get("entries", [])
            for key, value in entries[-self.max_entries :]:
                if isinstance(key, str) and isinstance(value, str):
                    self._entries[key] = value
        except (OSError, ValueError, TypeError):
            # Cache corruption must never prevent application startup.
            self._entries.clear()

    def _persist(self) -> None:
        if self.persistent_path is None:
            return
        self.persistent_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.persistent_path.with_suffix(
            self.persistent_path.suffix + ".tmp"
        )
        payload = {
            "format_version": self.FORMAT_VERSION,
            "entries": list(self._entries.items()),
        }
        temporary.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        temporary.replace(self.persistent_path)

from __future__ import annotations

import json

from src.cache_manager import (
    CacheManager,
    build_deepl_cache_key,
    normalize_cache_text,
)


def test_normalize_cache_text():
    assert normalize_cache_text("  Hola \n  mundo  ") == "Hola mundo"
    assert normalize_cache_text("cafe\u0301") == "café"


def test_cache_key_contains_deepl_options():
    common = {
        "source_language": "ES",
        "formality": "default",
        "preserve_formatting": True,
        "glossary_id": None,
    }
    first = build_deepl_cache_key("hola", target_language="EN-US", **common)
    normalized = build_deepl_cache_key("  hola  ", target_language="EN-US", **common)
    british = build_deepl_cache_key("hola", target_language="EN-GB", **common)
    glossary = build_deepl_cache_key(
        "hola",
        target_language="EN-US",
        **{**common, "glossary_id": "glossary-1"},
    )
    assert first == normalized
    assert len({first, british, glossary}) == 3


def test_lru_evicts_oldest_entry():
    cache = CacheManager(max_entries=2)
    cache.set("a", "A")
    cache.set("b", "B")
    assert cache.get("a") == "A"
    cache.set("c", "C")
    assert cache.get("b") is None
    assert cache.get("a") == "A"


def test_persistent_cache_round_trip(tmp_path):
    path = tmp_path / "translations.json"
    CacheManager(max_entries=2, persistent_path=path).set("key", "value")
    restored = CacheManager(max_entries=2, persistent_path=path)
    assert restored.get("key") == "value"


def test_old_marian_cache_format_is_invalidated(tmp_path):
    path = tmp_path / "translations.json"
    path.write_text(
        json.dumps({"format_version": 1, "entries": [["old", "Marian result"]]}),
        encoding="utf-8",
    )
    restored = CacheManager(max_entries=2, persistent_path=path)
    assert restored.get("old") is None

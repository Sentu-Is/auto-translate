from __future__ import annotations

from src.cache_manager import CacheManager, build_cache_key, normalize_cache_text


def test_normalize_cache_text():
    assert normalize_cache_text("  Hola \n  mundo  ") == "Hola mundo"
    assert normalize_cache_text("cafe\u0301") == "café"


def test_cache_key_changes_with_model_and_options():
    common = {
        "source_language": "es",
        "target_language": "en",
        "generation_options": {"num_beams": 1},
    }
    first = build_cache_key("hola", model="model-a", **common)
    second = build_cache_key("hola", model="model-b", **common)
    third = build_cache_key(
        "hola",
        model="model-a",
        source_language="es",
        target_language="en",
        generation_options={"num_beams": 2},
    )
    assert len({first, second, third}) == 3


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

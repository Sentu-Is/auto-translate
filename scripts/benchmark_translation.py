from __future__ import annotations

import argparse
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.cache_manager import CacheManager
from src.config_manager import ConfigManager
from src.glossary_manager import GlossaryManager
from src.translation_service import TranslationService


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Benchmark local de MarianMT (descarga el modelo si falta)."
    )
    parser.add_argument("--device", choices=("auto", "cpu", "cuda"), default="auto")
    parser.add_argument("--model", default="Helsinki-NLP/opus-mt-es-en")
    parser.add_argument("--runs", type=int, default=3)
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("--runs debe ser al menos 1")

    config = ConfigManager.defaults()
    config["translation"]["device"] = args.device
    config["translation"]["model"] = args.model
    config["translation"]["persistent_cache"] = False
    cache = CacheManager(max_entries=64)
    glossary = GlossaryManager(ROOT / "glossary.json")
    glossary.load()
    service = TranslationService(config, cache=cache, glossary=glossary)

    started = time.perf_counter()
    service.load()
    load_ms = (time.perf_counter() - started) * 1000
    print(f"Modelo: {args.model}")
    print(f"Dispositivo: {service.device}")
    print(f"Carga: {load_ms:.1f} ms")
    print()
    print("Caracteres | primera (ms) | posteriores media (ms) | caché (ms)")
    print("-" * 66)
    for length in (20, 50, 100, 200):
        text = _spanish_text(length)
        first = service.translate(text)
        # Clear makes these actual inference runs rather than cache measurements.
        later_times: list[float] = []
        for run_index in range(args.runs):
            cache.clear()
            variant = _spanish_text(length - 1) + str(run_index % 10)
            later_times.append(service.translate(variant).elapsed_ms)
        cache.clear()
        service.translate(text)
        cached = service.translate(text)
        print(
            f"{length:10d} | {first.elapsed_ms:12.1f} | "
            f"{statistics.mean(later_times):21.1f} | {cached.elapsed_ms:9.3f}"
        )
    service.close()
    return 0


def _spanish_text(length: int) -> str:
    seed = (
        "El jugador mueve el personaje y revisa el inventario mientras "
        "la cámara sigue la acción. "
    )
    repeats = (length // len(seed)) + 1
    return (seed * repeats)[:length]


if __name__ == "__main__":
    raise SystemExit(main())

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.cache_manager import CacheManager
from src.config_manager import ConfigManager
from src.credential_manager import CredentialError, CredentialManager
from src.deepl_translation_service import DeepLTranslationService
from src.translation_contracts import TranslationError

DEFAULT_PHRASE = "El jugador remueve dos bloques de la parte frontal del auto."


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Prueba manual de calidad con DeepL; consume cuota si no hay caché."
    )
    parser.add_argument("--text", default=DEFAULT_PHRASE)
    parser.add_argument("--target", choices=("EN-US", "EN-GB"))
    args = parser.parse_args()

    manager = ConfigManager(ROOT / "config.json")
    config = manager.load()
    if args.target:
        config["translation"]["target_language"] = args.target
    service = DeepLTranslationService(
        config,
        CredentialManager(),
        cache=CacheManager(max_entries=32),
    )
    try:
        result = service.translate(args.text)
    except (TranslationError, CredentialError) as exc:
        print(f"Error: {exc}")
        return 1
    finally:
        service.close()

    print(f"Original: {result.original_text}")
    print(f"DeepL: {result.translated_text}")
    print(f"Tiempo: {result.elapsed_ms:.1f} ms")
    print(f"Caracteres enviados: {result.characters_sent}")
    print(f"Caché: {'sí' if result.from_cache else 'no'}")
    print(f"Destino: {result.target_language}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

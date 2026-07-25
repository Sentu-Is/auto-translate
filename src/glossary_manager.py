from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping
from pathlib import Path

DEFAULT_GLOSSARY = {
    "jugador": "player",
    "personaje": "character",
    "cámara": "camera",
    "inventario": "inventory",
}


class GlossaryError(Exception):
    pass


class GlossaryManager:
    """Applies source-side whole-word glossary substitutions."""

    def __init__(self, path: Path, enabled: bool = True) -> None:
        self.path = path
        self.enabled = enabled
        self._terms: dict[str, str] = {}

    def ensure_exists(self) -> None:
        if not self.path.exists():
            self.path.write_text(
                json.dumps(DEFAULT_GLOSSARY, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )

    def load(self) -> None:
        self.ensure_exists()
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise GlossaryError(f"No se pudo cargar el glosario: {exc}") from exc
        if not isinstance(payload, dict) or not all(
            isinstance(key, str)
            and key.strip()
            and isinstance(value, str)
            and value.strip()
            for key, value in payload.items()
        ):
            raise GlossaryError(
                "El glosario debe ser un objeto de términos y reemplazos no vacíos"
            )
        self._terms = dict(payload)

    def set_terms(self, terms: Mapping[str, str]) -> None:
        self._terms = dict(terms)

    @property
    def fingerprint(self) -> str:
        canonical = json.dumps(
            self._terms, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def apply(self, text: str) -> str:
        if not self.enabled or not self._terms:
            return text
        result = text
        # Longer terms win when expressions overlap.
        for source in sorted(self._terms, key=len, reverse=True):
            target = self._terms[source]
            pattern = re.compile(
                rf"(?<![\w]){re.escape(source)}(?![\w])", re.IGNORECASE
            )
            result = pattern.sub(
                lambda match, replacement=target: _match_case(
                    replacement, match.group()
                ),
                result,
            )
        return result


def _match_case(replacement: str, original: str) -> str:
    if original.isupper():
        return replacement.upper()
    if original[:1].isupper():
        return replacement[:1].upper() + replacement[1:]
    return replacement

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any


class CredentialError(Exception):
    """Base credential error safe to surface to the user."""


class CredentialStorageError(CredentialError):
    pass


@dataclass(frozen=True)
class CredentialInfo:
    available: bool
    source: str
    masked_key: str
    plan_hint: str


def mask_api_key(api_key: str) -> str:
    stripped = api_key.strip()
    if not stripped:
        return ""
    suffix = stripped[-4:] if len(stripped) >= 4 else stripped
    return f"****{suffix}"


def infer_plan_hint(api_key: str) -> str:
    return "Free" if api_key.strip().lower().endswith(":fx") else "Pro"


class CredentialManager:
    """Resolves DeepL credentials without persisting plaintext in project files."""

    ENVIRONMENT_VARIABLE = "DEEPL_API_KEY"
    KEYRING_SERVICE = "SelectionTranslatorDeepL"
    KEYRING_USERNAME = "DEEPL_API_KEY"

    def __init__(
        self,
        *,
        environment: Mapping[str, str] | None = None,
        keyring_module: Any | None = None,
    ) -> None:
        self._environment = environment if environment is not None else os.environ
        if keyring_module is None:
            try:
                import keyring as keyring_module
            except ImportError as exc:
                raise CredentialStorageError(
                    "Falta keyring; instálalo para usar el almacén seguro de Windows"
                ) from exc
        self._keyring = keyring_module

    def get_api_key(self) -> str | None:
        environment_key = self._environment.get(self.ENVIRONMENT_VARIABLE, "").strip()
        if environment_key:
            return environment_key
        try:
            stored = self._keyring.get_password(
                self.KEYRING_SERVICE, self.KEYRING_USERNAME
            )
        except Exception as exc:
            raise CredentialStorageError(
                "No se pudo leer el gestor de credenciales de Windows"
            ) from exc
        return stored.strip() if stored and stored.strip() else None

    def get_info(self) -> CredentialInfo:
        environment_key = self._environment.get(self.ENVIRONMENT_VARIABLE, "").strip()
        if environment_key:
            return CredentialInfo(
                True,
                "environment",
                mask_api_key(environment_key),
                infer_plan_hint(environment_key),
            )
        key = self.get_api_key()
        if key:
            return CredentialInfo(
                True, "keyring", mask_api_key(key), infer_plan_hint(key)
            )
        return CredentialInfo(False, "none", "", "Desconocido")

    def save_api_key(self, api_key: str) -> CredentialInfo:
        normalized = api_key.strip()
        if not normalized:
            raise CredentialError("La API key no puede estar vacía")
        try:
            self._keyring.set_password(
                self.KEYRING_SERVICE, self.KEYRING_USERNAME, normalized
            )
        except Exception as exc:
            raise CredentialStorageError(
                "No se pudo guardar la clave en Credential Manager"
            ) from exc
        return CredentialInfo(
            True, "keyring", mask_api_key(normalized), infer_plan_hint(normalized)
        )

    def delete_stored_api_key(self) -> None:
        try:
            self._keyring.delete_password(self.KEYRING_SERVICE, self.KEYRING_USERNAME)
        except Exception as exc:
            if exc.__class__.__name__ != "PasswordDeleteError":
                raise CredentialStorageError(
                    "No se pudo eliminar la clave de Credential Manager"
                ) from exc

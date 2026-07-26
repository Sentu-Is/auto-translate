from __future__ import annotations

import logging
import time
from collections.abc import Callable
from datetime import UTC, datetime
from threading import RLock
from typing import Any

import deepl

from src.cache_manager import CacheManager, build_deepl_cache_key
from src.credential_manager import CredentialManager, infer_plan_hint
from src.translation_contracts import (
    ConnectionTestResult,
    EmptyTranslationError,
    InvalidApiKeyError,
    MissingApiKeyError,
    ProviderInternalError,
    QuotaExceededError,
    RateLimitError,
    TranslationConfigurationError,
    TranslationDnsError,
    TranslationNetworkError,
    TranslationResult,
    TranslationTimeoutError,
    UnknownProviderError,
    UsageResult,
)

LOGGER = logging.getLogger(__name__)


class DeepLTranslationService:
    PROVIDER = "deepl"

    def __init__(
        self,
        config: dict[str, Any],
        credentials: CredentialManager,
        *,
        cache: CacheManager | None = None,
        client_factory: Callable[[str], Any] | None = None,
        clock: Callable[[], float] = time.perf_counter,
    ) -> None:
        translation = config["translation"]
        deepl_config = config["deepl"]
        self.source_language = str(translation["source_language"]).upper()
        self.target_language = str(translation["target_language"]).upper()
        self.formality = str(translation["formality"]).lower()
        self.preserve_formatting = bool(translation["preserve_formatting"])
        self.use_cache = bool(translation["use_cache"])
        self.request_timeout_seconds = float(translation["request_timeout_seconds"])
        self.retry_attempts = int(translation["retry_attempts"])
        self.glossary_id = deepl_config.get("glossary_id")
        self.warning_threshold = float(deepl_config["warning_threshold_percent"])
        self.critical_threshold = float(deepl_config["critical_threshold_percent"])
        self.credentials = credentials
        self.cache = cache
        self._client_factory = client_factory or deepl.DeepLClient
        self._clock = clock
        self._client: Any | None = None
        self._api_key_plan = "Desconocido"
        self._ready = False
        self._connection_checked_at: datetime | None = None
        self._last_usage: UsageResult | None = None
        self._estimated_characters = 0
        self._quota_exhausted = False
        self._lock = RLock()

    @property
    def is_ready(self) -> bool:
        return self._ready and self._client is not None

    @property
    def plan_hint(self) -> str:
        return self._api_key_plan

    @property
    def connection_checked_at(self) -> datetime | None:
        return self._connection_checked_at

    def initialize(self) -> None:
        with self._lock:
            if self.is_ready:
                return
            api_key = self.credentials.get_api_key()
            if not api_key:
                raise MissingApiKeyError("No hay una API key de DeepL configurada")
            self._configure_sdk()
            try:
                client = self._client_factory(api_key)
                if hasattr(client, "set_app_info"):
                    client.set_app_info("selection-translator-deepl", "0.2.0")
            except Exception as exc:
                raise UnknownProviderError(
                    "No se pudo inicializar el cliente de DeepL"
                ) from exc
            self._client = client
            self._api_key_plan = infer_plan_hint(api_key)
            self._ready = True
            LOGGER.info(
                "Servicio DeepL inicializado: plan_aparente=%s reintentos=%d timeout=%.1fs",
                self._api_key_plan,
                self.retry_attempts,
                self.request_timeout_seconds,
            )

    def test_connection(self) -> ConnectionTestResult:
        self._ensure_ready()
        started = self._clock()
        try:
            self.get_usage()
        except Exception:
            self._connection_checked_at = _utc_now()
            raise
        latency_ms = (self._clock() - started) * 1000
        self._connection_checked_at = _utc_now()
        LOGGER.info("Conexión DeepL comprobada: latencia_ms=%.1f", latency_ms)
        return ConnectionTestResult(
            success=True,
            latency_ms=latency_ms,
            checked_at=self._connection_checked_at,
            plan_hint=self.plan_hint,
            message="Conexión con DeepL correcta",
        )

    def translate(self, text: str) -> TranslationResult:
        self._ensure_ready()
        if not isinstance(text, str) or not text.strip():
            raise TranslationConfigurationError("El texto está vacío")
        key = build_deepl_cache_key(
            text,
            source_language=self.source_language,
            target_language=self.target_language,
            formality=self.formality,
            preserve_formatting=self.preserve_formatting,
            glossary_id=self.glossary_id,
        )
        if self.use_cache and self.cache is not None:
            cached = self.cache.get(key)
            if cached is not None:
                LOGGER.info("Traducción DeepL recuperada de caché")
                return self._result(
                    text, cached, elapsed_ms=0.0, from_cache=True, characters_sent=0
                )
        if self._quota_exhausted:
            raise QuotaExceededError(
                "La cuota de DeepL está agotada; actualiza el uso para comprobarla"
            )

        started = self._clock()
        try:
            response = self._client.translate_text(
                text,
                source_lang=self.source_language,
                target_lang=self.target_language,
                preserve_formatting=self.preserve_formatting,
                formality=self.formality,
                glossary=self.glossary_id,
            )
        except Exception as exc:
            mapped = self._map_sdk_error(exc)
            if isinstance(mapped, InvalidApiKeyError):
                self._ready = False
            elif isinstance(mapped, QuotaExceededError):
                self._quota_exhausted = True
            raise mapped from exc
        elapsed_ms = (self._clock() - started) * 1000
        translated = getattr(response, "text", None)
        if not isinstance(translated, str) or not translated.strip():
            raise EmptyTranslationError("DeepL devolvió una traducción vacía")
        if self.use_cache and self.cache is not None:
            self.cache.set(key, translated)
        characters = len(text)
        self._estimated_characters += characters
        LOGGER.info(
            "Traducción DeepL completada: latencia_ms=%.1f caracteres=%d cache=False",
            elapsed_ms,
            characters,
        )
        return self._result(
            text,
            translated,
            elapsed_ms=elapsed_ms,
            from_cache=False,
            characters_sent=characters,
        )

    def get_usage(self) -> UsageResult:
        self._ensure_ready()
        try:
            usage = self._client.get_usage()
        except Exception as exc:
            mapped = self._map_sdk_error(exc)
            if isinstance(mapped, InvalidApiKeyError):
                self._ready = False
            elif isinstance(mapped, QuotaExceededError):
                self._quota_exhausted = True
            raise mapped from exc
        detail = getattr(usage, "character", None)
        if detail is None or not bool(getattr(detail, "valid", False)):
            raise ProviderInternalError(
                "DeepL no devolvió información de uso por caracteres"
            )
        count = int(getattr(detail, "count", 0))
        raw_limit = getattr(detail, "limit", None)
        limit = int(raw_limit) if raw_limit is not None else None
        result = self._make_usage(count, limit, confirmed=True, estimated_added=0)
        self._last_usage = result
        self._estimated_characters = 0
        self._quota_exhausted = bool(getattr(detail, "limit_reached", False)) or (
            limit is not None and count >= limit
        )
        LOGGER.info(
            "Uso DeepL consultado: usados=%d limite=%s porcentaje=%s",
            count,
            limit if limit is not None else "sin_dato",
            (
                f"{result.percent_used:.1f}"
                if result.percent_used is not None
                else "sin_dato"
            ),
        )
        return result

    def estimated_usage(self) -> UsageResult | None:
        if self._last_usage is None:
            return None
        used = self._last_usage.characters_used + self._estimated_characters
        return self._make_usage(
            used,
            self._last_usage.character_limit,
            confirmed=self._estimated_characters == 0,
            estimated_added=self._estimated_characters,
        )

    def close(self) -> None:
        with self._lock:
            client = self._client
            self._client = None
            self._ready = False
            if client is not None and hasattr(client, "close"):
                client.close()
            LOGGER.info("Servicio DeepL cerrado")

    def _ensure_ready(self) -> None:
        if not self.is_ready:
            self.initialize()

    def _configure_sdk(self) -> None:
        deepl.http_client.max_network_retries = self.retry_attempts
        deepl.http_client.min_connection_timeout = self.request_timeout_seconds

    def _result(
        self,
        original: str,
        translated: str,
        *,
        elapsed_ms: float,
        from_cache: bool,
        characters_sent: int,
    ) -> TranslationResult:
        return TranslationResult(
            original_text=original,
            translated_text=translated,
            source_language=self.source_language,
            target_language=self.target_language,
            elapsed_ms=elapsed_ms,
            from_cache=from_cache,
            provider=self.PROVIDER,
            characters_sent=characters_sent,
            timestamp=_utc_now(),
        )

    def _make_usage(
        self,
        count: int,
        limit: int | None,
        *,
        confirmed: bool,
        estimated_added: int,
    ) -> UsageResult:
        remaining = max(limit - count, 0) if limit is not None else None
        percent = (
            min(max(count / limit * 100, 0.0), 100.0)
            if limit is not None and limit > 0
            else None
        )
        status = "normal"
        if percent is not None and percent >= self.critical_threshold:
            status = "critical"
        elif percent is not None and percent >= self.warning_threshold:
            status = "warning"
        return UsageResult(
            characters_used=count,
            character_limit=limit,
            characters_remaining=remaining,
            percent_used=percent,
            checked_at=_utc_now(),
            confirmed=confirmed,
            estimated_characters_added=estimated_added,
            status=status,
        )

    @staticmethod
    def _map_sdk_error(error: Exception) -> Exception:
        if isinstance(error, deepl.AuthorizationException):
            return InvalidApiKeyError(
                "La API key de DeepL fue rechazada; reemplázala en Credenciales"
            )
        if isinstance(error, deepl.QuotaExceededException):
            return QuotaExceededError("La cuota de caracteres de DeepL está agotada")
        if isinstance(error, deepl.TooManyRequestsException):
            return RateLimitError(
                "DeepL limitó temporalmente las solicitudes; inténtalo más tarde"
            )
        if isinstance(error, deepl.ConnectionException):
            lowered = str(error).casefold()
            if "timed out" in lowered or "timeout" in lowered:
                return TranslationTimeoutError(
                    "La solicitud a DeepL superó el tiempo de espera"
                )
            if (
                "name resolution" in lowered
                or "getaddrinfo" in lowered
                or "dns" in lowered
            ):
                return TranslationDnsError("No se pudo resolver el servidor de DeepL")
            return TranslationNetworkError(
                "No se pudo conectar con DeepL; comprueba Internet"
            )
        if isinstance(error, deepl.DeepLException):
            return ProviderInternalError("DeepL devolvió un error interno o inesperado")
        if isinstance(error, (TypeError, ValueError)):
            return TranslationConfigurationError(
                "La configuración de traducción no es compatible con DeepL"
            )
        return UnknownProviderError("Ocurrió un error desconocido al usar DeepL")


def _utc_now() -> datetime:
    return datetime.now(UTC)

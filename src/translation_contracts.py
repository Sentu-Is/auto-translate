from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol, runtime_checkable


class TranslationError(Exception):
    """Base error with a message safe to show to the user."""


class MissingApiKeyError(TranslationError):
    pass


class InvalidApiKeyError(TranslationError):
    pass


class QuotaExceededError(TranslationError):
    pass


class RateLimitError(TranslationError):
    pass


class TranslationTimeoutError(TranslationError):
    pass


class TranslationNetworkError(TranslationError):
    pass


class TranslationDnsError(TranslationNetworkError):
    pass


class ProviderInternalError(TranslationError):
    pass


class EmptyTranslationError(TranslationError):
    pass


class TranslationConfigurationError(TranslationError):
    pass


class UnknownProviderError(TranslationError):
    pass


@dataclass(frozen=True)
class TranslationResult:
    original_text: str
    translated_text: str
    source_language: str
    target_language: str
    elapsed_ms: float
    from_cache: bool
    provider: str
    characters_sent: int
    timestamp: datetime

    @property
    def text(self) -> str:
        return self.translated_text


@dataclass(frozen=True)
class ConnectionTestResult:
    success: bool
    latency_ms: float
    checked_at: datetime
    plan_hint: str
    message: str


@dataclass(frozen=True)
class UsageResult:
    characters_used: int
    character_limit: int | None
    characters_remaining: int | None
    percent_used: float | None
    checked_at: datetime
    confirmed: bool
    estimated_characters_added: int
    status: str


@runtime_checkable
class TranslationServiceProtocol(Protocol):
    @property
    def is_ready(self) -> bool: ...

    def initialize(self) -> None: ...

    def translate(self, text: str) -> TranslationResult: ...

    def test_connection(self) -> ConnectionTestResult: ...

    def get_usage(self) -> UsageResult: ...

    def close(self) -> None: ...

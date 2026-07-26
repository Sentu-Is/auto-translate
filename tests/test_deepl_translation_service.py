from __future__ import annotations

from dataclasses import dataclass

import deepl
import pytest

from src.cache_manager import CacheManager
from src.credential_manager import CredentialManager
from src.deepl_translation_service import DeepLTranslationService
from src.translation_contracts import (
    EmptyTranslationError,
    InvalidApiKeyError,
    MissingApiKeyError,
    QuotaExceededError,
    RateLimitError,
    TranslationDnsError,
    TranslationNetworkError,
    TranslationTimeoutError,
)


class FakeKeyring:
    def __init__(self, value=None):
        self.value = value

    def get_password(self, _service, _username):
        return self.value


@dataclass
class FakeTextResult:
    text: str
    detected_source_lang: str = "ES"


@dataclass
class FakeUsageDetail:
    count: int = 125
    limit: int = 500
    valid: bool = True
    limit_reached: bool = False


@dataclass
class FakeUsage:
    character: FakeUsageDetail


class FakeClient:
    def __init__(self, *, translated="Hello", error=None, usage=None):
        self.translated = translated
        self.error = error
        self.usage = usage or FakeUsage(FakeUsageDetail())
        self.translate_calls = 0
        self.closed = False
        self.kwargs = {}

    def set_app_info(self, _name, _version):
        return self

    def translate_text(self, _text, **kwargs):
        self.translate_calls += 1
        self.kwargs = kwargs
        if self.error:
            raise self.error
        return FakeTextResult(self.translated)

    def get_usage(self):
        if self.error:
            raise self.error
        return self.usage

    def close(self):
        self.closed = True


def deepl_config():
    return {
        "translation": {
            "provider": "deepl",
            "source_language": "ES",
            "target_language": "EN-US",
            "formality": "default",
            "preserve_formatting": True,
            "use_cache": True,
            "request_timeout_seconds": 10,
            "retry_attempts": 2,
        },
        "deepl": {
            "warning_threshold_percent": 80,
            "critical_threshold_percent": 95,
            "glossary_id": None,
        },
    }


def make_service(client, *, key="fake-key:fx", cache=None):
    credentials = CredentialManager(
        environment={"DEEPL_API_KEY": key} if key else {},
        keyring_module=FakeKeyring(),
    )
    return DeepLTranslationService(
        deepl_config(),
        credentials,
        cache=cache,
        client_factory=lambda _key: client,
    )


def test_api_key_is_required():
    service = make_service(FakeClient(), key="")
    with pytest.raises(MissingApiKeyError):
        service.initialize()


def test_simulated_translation_and_parameters():
    client = FakeClient(translated="Hello")
    service = make_service(client, cache=CacheManager())
    service.initialize()
    result = service.translate("Hola")
    assert result.text == "Hello"
    assert result.provider == "deepl"
    assert result.characters_sent == 4
    assert result.from_cache is False
    assert client.kwargs == {
        "source_lang": "ES",
        "target_lang": "EN-US",
        "preserve_formatting": True,
        "formality": "default",
        "glossary": None,
    }


def test_cache_avoids_second_api_call():
    client = FakeClient()
    service = make_service(client, cache=CacheManager())
    first = service.translate("Hola")
    second = service.translate("Hola")
    assert first.from_cache is False
    assert second.from_cache is True
    assert second.characters_sent == 0
    assert client.translate_calls == 1


def test_empty_response():
    service = make_service(FakeClient(translated=""))
    with pytest.raises(EmptyTranslationError):
        service.translate("Hola")


@pytest.mark.parametrize(
    ("sdk_error", "expected"),
    [
        (deepl.AuthorizationException("invalid"), InvalidApiKeyError),
        (deepl.QuotaExceededException("quota"), QuotaExceededError),
        (deepl.TooManyRequestsException("rate"), RateLimitError),
        (deepl.ConnectionException("network"), TranslationNetworkError),
    ],
)
def test_sdk_errors_are_mapped(sdk_error, expected):
    service = make_service(FakeClient(error=sdk_error))
    with pytest.raises(expected):
        service.translate("Hola")


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("request timed out", TranslationTimeoutError),
        ("DNS getaddrinfo failed", TranslationDnsError),
    ],
)
def test_connection_error_categories(message, expected):
    service = make_service(FakeClient(error=deepl.ConnectionException(message)))
    with pytest.raises(expected):
        service.translate("Hola")


def test_sdk_retry_and_timeout_configuration():
    service = make_service(FakeClient())
    service.initialize()
    assert deepl.http_client.max_network_retries == 2
    assert deepl.http_client.min_connection_timeout == 10


def test_permanent_auth_error_has_no_application_retry():
    client = FakeClient(error=deepl.AuthorizationException("invalid"))
    service = make_service(client)
    with pytest.raises(InvalidApiKeyError):
        service.translate("Hola")
    assert client.translate_calls == 1
    assert service.is_ready is False


def test_cached_translation_works_after_connection_failure():
    client = FakeClient(translated="Hello")
    service = make_service(client, cache=CacheManager())
    service.translate("Hola")
    client.error = deepl.ConnectionException("network")
    result = service.translate("Hola")
    assert result.from_cache is True
    assert client.translate_calls == 1


def test_usage_and_estimation():
    client = FakeClient(usage=FakeUsage(FakeUsageDetail(count=400, limit=500)))
    service = make_service(client)
    confirmed = service.get_usage()
    assert confirmed.percent_used == 80
    assert confirmed.status == "warning"
    service.translate("Hola")
    estimated = service.estimated_usage()
    assert estimated is not None
    assert estimated.characters_used == 404
    assert estimated.confirmed is False
    assert estimated.estimated_characters_added == 4


def test_connection_test_and_close():
    client = FakeClient()
    service = make_service(client)
    result = service.test_connection()
    assert result.success is True
    assert result.plan_hint == "Free"
    service.close()
    assert client.closed is True
    assert service.is_ready is False


def test_quota_blocks_api_but_not_cached_result():
    client = FakeClient(
        usage=FakeUsage(FakeUsageDetail(count=500, limit=500, limit_reached=True))
    )
    cache = CacheManager()
    service = make_service(client, cache=cache)
    service.translate("cached")
    service.get_usage()
    assert service.translate("cached").from_cache is True
    with pytest.raises(QuotaExceededError):
        service.translate("new text")

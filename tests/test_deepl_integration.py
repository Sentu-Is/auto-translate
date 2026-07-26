from __future__ import annotations

import os

import pytest

from src.config_manager import ConfigManager
from src.credential_manager import CredentialManager
from src.deepl_translation_service import DeepLTranslationService


@pytest.mark.integration
def test_real_short_translation_consumes_quota():
    if not os.environ.get("DEEPL_API_KEY"):
        pytest.skip("DEEPL_API_KEY no está definida")
    service = DeepLTranslationService(
        ConfigManager.defaults(),
        CredentialManager(),
    )
    try:
        result = service.translate("Hola")
    finally:
        service.close()
    assert result.text.strip()
    assert result.provider == "deepl"

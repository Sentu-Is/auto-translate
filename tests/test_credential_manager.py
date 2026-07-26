from __future__ import annotations

from src.credential_manager import (
    CredentialManager,
    infer_plan_hint,
    mask_api_key,
)


class FakeKeyring:
    def __init__(self, value: str | None = None) -> None:
        self.value = value

    def get_password(self, _service, _username):
        return self.value

    def set_password(self, _service, _username, value):
        self.value = value

    def delete_password(self, _service, _username):
        self.value = None


def test_missing_api_key():
    manager = CredentialManager(environment={}, keyring_module=FakeKeyring())
    assert manager.get_api_key() is None
    assert manager.get_info().available is False


def test_reads_keyring():
    manager = CredentialManager(
        environment={}, keyring_module=FakeKeyring("stored-secret")
    )
    assert manager.get_api_key() == "stored-secret"
    assert manager.get_info().source == "keyring"


def test_environment_has_priority():
    manager = CredentialManager(
        environment={"DEEPL_API_KEY": "environment-secret"},
        keyring_module=FakeKeyring("stored-secret"),
    )
    assert manager.get_api_key() == "environment-secret"
    assert manager.get_info().source == "environment"


def test_save_mask_and_delete():
    keyring = FakeKeyring()
    manager = CredentialManager(environment={}, keyring_module=keyring)
    info = manager.save_api_key("secret-value:fx")
    assert keyring.value == "secret-value:fx"
    assert info.masked_key == "****e:fx"
    assert info.plan_hint == "Free"
    manager.delete_stored_api_key()
    assert manager.get_api_key() is None


def test_mask_and_plan_helpers():
    assert mask_api_key("abcdefgh") == "****efgh"
    assert infer_plan_hint("anything:fx") == "Free"
    assert infer_plan_hint("anything") == "Pro"

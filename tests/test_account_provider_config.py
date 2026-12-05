"""Tests for encrypted per-account provider configuration."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from elara.providers.account_config import AccountProviderConfigStore
from elara.security.keyring import KeyringManager
from elara.security.vault import CredentialVault


def _store(tmp_path: Path) -> AccountProviderConfigStore:
    def factory(path: Path) -> CredentialVault:
        return CredentialVault(
            vault_path=path,
            keyring_manager=KeyringManager(
                config_dir=tmp_path / "keyring",
                prefer_fallback=True,
            ),
        )
    return AccountProviderConfigStore(tmp_path / "data", vault_factory=factory)


def test_provider_config_is_encrypted_and_isolated_by_account(tmp_path):
    store = _store(tmp_path)
    secret = "AIza-super-secret-account-a"
    store.set_provider("a@example.com", "gemini", {
        "api_key": secret,
        "model": "gemini-2.5-flash",
    })
    store.set_provider("b@example.com", "gemini", {
        "api_key": "different-secret",
        "model": "gemini-2.5-flash",
    })

    assert store.get_provider("a@example.com", "gemini")["api_key"] == secret
    assert store.get_provider("b@example.com", "gemini")["api_key"] == "different-secret"
    assert store.list_providers("a@example.com") == ["gemini"]

    vault_files = list((tmp_path / "data" / "users").glob("*/providers.vault"))
    assert len(vault_files) == 2
    assert all(secret.encode() not in path.read_bytes() for path in vault_files)
    assert all(b"different-secret" not in path.read_bytes() for path in vault_files)


def test_provider_config_survives_store_recreation(tmp_path):
    first = _store(tmp_path)
    first.set_provider("a@example.com", "freellm", {
        "base_url": "https://api.example.test/v1",
        "model": "example-model",
        "api_key": "secret-token",
    })

    second = _store(tmp_path)
    assert second.get_provider("a@example.com", "freellm") == {
        "base_url": "https://api.example.test/v1",
        "model": "example-model",
        "api_key": "secret-token",
    }


def test_provider_config_rejects_invalid_identity_and_provider(tmp_path):
    store = _store(tmp_path)
    with pytest.raises(ValueError):
        store.set_provider("", "gemini", {"api_key": "secret"})
    with pytest.raises(ValueError):
        store.set_provider("a@example.com", "unknown", {"api_key": "secret"})
    with pytest.raises(ValueError):
        store.set_provider("a@example.com", "gemini", {})


def test_provider_config_delete_is_account_scoped(tmp_path):
    store = _store(tmp_path)
    store.set_provider("a@example.com", "gemini", {"api_key": "secret-a"})
    store.set_provider("b@example.com", "gemini", {"api_key": "secret-b"})

    assert store.delete_provider("a@example.com", "gemini") is True
    assert store.get_provider("a@example.com", "gemini") is None
    assert store.get_provider("b@example.com", "gemini")["api_key"] == "secret-b"


def test_account_settings_clear_environment_secrets_and_isolate_memory(tmp_path):
    from elara.config import ElaraSettings

    store = _store(tmp_path)
    store.set_provider("a@example.com", "gemini", {
        "api_key": "account-a-key",
        "model": "gemini-2.5-flash",
    })
    base = ElaraSettings(
        gemini_api_key="GLOBAL-ENV-SECRET",
        freellm_api_key="GLOBAL-FREELLM-SECRET",
    )

    account_a = store.build_account_settings("a@example.com", base)
    account_b_check = None
    with pytest.raises(ValueError, match="No AI provider"):
        account_b_check = store.build_account_settings("b@example.com", base)

    assert account_a.gemini_api_key == "account-a-key"
    assert account_a.freellm_api_key == ""
    assert account_a.memory_path != base.memory_path
    assert account_a.whatsapp.enabled is False
    assert account_a.whatsapp.allowed_jids == []
    assert account_b_check is None


def test_create_account_core_uses_account_settings_and_distinct_factory(tmp_path):
    from elara.config import ElaraSettings

    store = _store(tmp_path)
    store.set_provider("a@example.com", "gemini", {"api_key": "account-a-key"})
    captured = {}
    expected_core = object()

    def fake_core_factory(**kwargs):
        captured.update(kwargs)
        return expected_core

    result = store.create_account_core(
        "a@example.com",
        ElaraSettings(gemini_api_key="GLOBAL-SECRET"),
        core_factory=fake_core_factory,
    )

    assert result is expected_core
    assert captured["settings"].gemini_api_key == "account-a-key"
    assert captured["settings"].memory_path.endswith("memories.json")
    assert captured["provider_router"].default_provider == "gemini"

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


def test_magnitude_provider_requires_url_and_model(tmp_path):
    store = _store(tmp_path)

    with pytest.raises(ValueError, match="Magnitude URL and model are required"):
        store.set_provider("member@example.com", "magnitude", {"url": "http://127.0.0.1:9000"})

    with pytest.raises(ValueError, match="Magnitude URL and model are required"):
        store.set_provider("member@example.com", "magnitude", {"model": "test-model"})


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


def test_central_provider_config_is_shared_but_user_memory_isolated(tmp_path):
    from elara.config import ElaraSettings
    from elara.providers.account_config import CentralProviderConfigStore

    base_store = _store(tmp_path)
    central = CentralProviderConfigStore(store=base_store)
    central.set_provider("gemini", {
        "api_key": "central-secret",
        "model": "gemini-2.5-flash",
    })

    first = central.build_user_settings(
        "member-a@example.com",
        ElaraSettings(gemini_api_key="GLOBAL-SECRET"),
    )
    second = central.build_user_settings(
        "member-b@example.com",
        ElaraSettings(gemini_api_key="GLOBAL-SECRET"),
    )

    assert first.gemini_api_key == second.gemini_api_key == "central-secret"
    assert first.memory_path != second.memory_path
    assert first.whatsapp.enabled is False
    assert first.freellm_api_key == ""
    assert central.list_providers() == ["gemini"]


def test_central_provider_core_factory_creates_user_scoped_cores(tmp_path):
    from elara.config import ElaraSettings
    from elara.providers.account_config import CentralProviderConfigStore

    central = CentralProviderConfigStore(store=_store(tmp_path))
    central.set_provider("freellm", {
        "base_url": "https://llm.example.test/v1",
        "model": "family-model",
        "api_key": "shared-secret",
    })
    captured = []

    def factory(**kwargs):
        captured.append(kwargs)
        return object()

    central.create_user_core(
        "one@example.com",
        ElaraSettings(),
        core_factory=factory,
    )
    central.create_user_core(
        "two@example.com",
        ElaraSettings(),
        core_factory=factory,
    )

    assert len(captured) == 2
    assert captured[0]["settings"].freellm_api_key == "shared-secret"
    assert captured[1]["settings"].freellm_api_key == "shared-secret"
    assert captured[0]["settings"].memory_path != captured[1]["settings"].memory_path


def test_central_magnitude_provider_model_is_applied_to_user_settings(tmp_path):
    from elara.config import ElaraSettings
    from elara.providers.account_config import CentralProviderConfigStore

    central = CentralProviderConfigStore(store=_store(tmp_path))
    central.set_provider("magnitude", {
        "url": "http://127.0.0.1:9000",
        "model": "magnitude-test-model",
    })

    settings = central.build_user_settings("member@example.com", ElaraSettings())

    assert settings.magnitude_url == "http://127.0.0.1:9000"
    assert settings.default_model == "magnitude-test-model"


def test_central_provider_store_rejects_blank_user_identity(tmp_path):
    from elara.providers.account_config import CentralProviderConfigStore

    central = CentralProviderConfigStore(store=_store(tmp_path))
    central.set_provider("ollama", {"url": "http://127.0.0.1:11434", "model": "llama3.2"})
    with pytest.raises(ValueError, match="Authenticated user ID"):
        central.build_user_settings("")


def test_provider_store_defaults_to_platform_data_directory(tmp_path, monkeypatch):
    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path / "elara-data"))
    store = AccountProviderConfigStore(vault_factory=lambda path: None)
    assert store._root == tmp_path / "elara-data" / "users"


def test_corrupt_provider_vault_fails_closed_without_overwriting_original(tmp_path):
    store = _store(tmp_path)
    owner = "member@example.com"
    account_key = store._account_key(owner)
    vault_path = tmp_path / "data" / "users" / account_key / "providers.vault"
    vault_path.parent.mkdir(parents=True, exist_ok=True)
    original = b'{"version":999,"entries":[{"encrypted_password":"preserve-me"}]}'
    vault_path.write_bytes(original)

    with pytest.raises(ValueError, match="original file preserved"):
        store.get_provider(owner, "gemini")

    assert vault_path.read_bytes() == original


def test_portable_provider_export_import_reencrypts_for_destination_key(tmp_path):
    def make_store(root: Path, keyring_dir: Path) -> AccountProviderConfigStore:
        def factory(path: Path) -> CredentialVault:
            return CredentialVault(
                vault_path=path,
                keyring_manager=KeyringManager(
                    config_dir=keyring_dir,
                    prefer_fallback=True,
                ),
            )
        return AccountProviderConfigStore(root, vault_factory=factory)

    source = make_store(tmp_path / "source", tmp_path / "source-keyring")
    target = make_store(tmp_path / "target", tmp_path / "target-keyring")
    owner = "alice@example.com"
    config = {
        "api_key": "portable-secret",
        "model": "gemini-2.5-flash",
    }
    source.set_provider(owner, "gemini", config)
    source_key = source._vault_for(owner).keyring_manager.ensure_master_key()
    portable = source.export_backup_config(owner)

    assert portable == {"gemini": config}
    assert "portable-secret" not in str(source._vault_for(owner).vault_path.read_bytes())

    imported = target.import_backup_config(owner, portable)
    target_key = target._vault_for(owner).keyring_manager.ensure_master_key()

    assert imported == ["gemini"]
    assert source_key != target_key
    assert target.get_provider(owner, "gemini") == config
    assert "portable-secret" not in str(target._vault_for(owner).vault_path.read_bytes())


def test_portable_provider_import_never_overwrites_existing_vault(tmp_path):
    store = _store(tmp_path)
    owner = "alice@example.com"
    store.set_provider(owner, "gemini", {"api_key": "existing-secret"})
    original = (store._root / store._account_key(owner) / "providers.vault").read_bytes()

    with pytest.raises(ValueError, match="will not overwrite"):
        store.import_backup_config(owner, {
            "gemini": {"api_key": "backup-secret"},
        })

    assert store.get_provider(owner, "gemini")["api_key"] == "existing-secret"
    assert (store._root / store._account_key(owner) / "providers.vault").read_bytes() == original


def test_portable_provider_export_aborts_when_any_config_is_unreadable(tmp_path, monkeypatch):
    store = _store(tmp_path)
    owner = "alice@example.com"
    store.set_provider(owner, "gemini", {"api_key": "secret"})
    monkeypatch.setattr(
        store, "get_provider",
        lambda owner_id, provider: (_ for _ in ()).throw(ValueError("decrypt failed")),
    )

    with pytest.raises(ValueError, match="decrypt failed"):
        store.export_backup_config(owner)


def test_ollama_provider_requires_model_and_accepts_valid_config(tmp_path):
    store = _store(tmp_path)

    with pytest.raises(ValueError, match="Ollama model is required"):
        store.set_provider("member@example.com", "ollama", {
            "url": "http://127.0.0.1:11434",
        })

    store.set_provider("member@example.com", "ollama", {
        "url": "http://127.0.0.1:11434",
        "model": "llama3.2",
    })
    assert store.get_provider("member@example.com", "ollama") == {
        "url": "http://127.0.0.1:11434",
        "model": "llama3.2",
    }


@pytest.mark.parametrize(
    ("provider", "config"),
    [
        ("freellm", {"base_url": "file:///etc", "model": "model"}),
        ("freellm", {"base_url": "http://user:pass@host/v1", "model": "model"}),
        ("magnitude", {"url": "ftp://host", "model": "model"}),
        ("magnitude", {"url": "http://host:99999", "model": "model"}),
        ("ollama", {"url": "file:///tmp", "model": "model"}),
        ("ollama", {"url": "http://host/path#fragment", "model": "model"}),
    ],
)
def test_provider_store_rejects_invalid_endpoint_urls_before_persisting(
    tmp_path, provider: str, config: dict[str, str]
):
    store = _store(tmp_path)
    with pytest.raises(ValueError, match="Provider endpoint URL is invalid"):
        store.set_provider("member@example.com", provider, config)
    assert store.list_providers("member@example.com") == []

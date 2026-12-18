"""Integration check: admin-shared provider configuration reaches browser chat."""

from types import SimpleNamespace

from starlette.requests import Request

from elara.api import chat_routes, server
from elara.chat.repository import ConversationStore
from elara.config import ElaraSettings
from elara.providers.account_config import (
    AccountProviderConfigStore,
    CentralProviderConfigStore,
)
from elara.security.keyring import KeyringManager
from elara.security.vault import CredentialVault


def _request() -> Request:
    return Request({
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/chat",
        "raw_path": b"/chat",
        "query_string": b"",
        "headers": [],
        "client": ("127.0.0.1", 50000),
        "server": ("127.0.0.1", 8000),
    })


def test_admin_shared_provider_is_used_by_authenticated_chat(tmp_path, monkeypatch):
    """Exercise the real central vault -> per-user Core -> /chat configuration path."""
    data_root = tmp_path / "data"

    def vault_factory(path):
        return CredentialVault(
            vault_path=path,
            keyring_manager=KeyringManager(
                config_dir=tmp_path / "keyring",
                prefer_fallback=True,
            ),
        )

    account_store = AccountProviderConfigStore(
        data_root,
        vault_factory=vault_factory,
    )
    central_store = CentralProviderConfigStore(store=account_store)
    central_store.set_provider("gemini", {
        "api_key": "central-test-provider-key",
        "model": "gemini-2.5-flash",
        "_elara_connection_verified": True,
    })

    class FakeCore:
        def __init__(self, *, settings, provider_router, memory_path, event_bus=None):
            self.settings = settings
            self.provider_router = provider_router
            self.memory_path = memory_path

        def process(self, message, **kwargs):
            assert message == "Use the configured family provider"
            assert self.settings.gemini_api_key == "central-test-provider-key"
            assert self.provider_router.default_provider == "gemini"
            return SimpleNamespace(
                content="Configured provider reached chat",
                provider="gemini",
            )

    import elara.core

    monkeypatch.setattr(elara.core, "ElaraCore", FakeCore)
    monkeypatch.setattr(server, "_central_provider_store", central_store)
    monkeypatch.setattr(
        server.ElaraSettings,
        "from_environment",
        classmethod(lambda cls: ElaraSettings()),
    )
    monkeypatch.setattr(
        server,
        "get_current_user",
        lambda _request: {"sub": "family-member@example.com", "role": "reader"},
    )
    monkeypatch.setattr(
        chat_routes,
        "_store",
        ConversationStore(tmp_path / "conversations.db"),
    )
    server.get_user_core.cache_clear()

    try:
        response = server.chat(
            server.ChatRequest(message="Use the configured family provider"),
            _request(),
        )
        assert response.content == "Configured provider reached chat"
        assert response.provider == "gemini"
        assert response.conversation_id
        core = server.get_user_core("family-member@example.com")
        assert core.settings.memory_path.endswith("memories.json")
        assert "family-member@example.com" not in core.memory_path
    finally:
        server.get_user_core.cache_clear()


def test_authenticated_chat_runs_real_core_and_configured_provider(
    tmp_path, monkeypatch
):
    """Exercise ElaraCore.process and the real router without a network call."""
    from elara.brain import BrainResponse
    from elara.providers.gemini import GeminiProvider
    import elara.providers.account_config as account_config

    data_root = tmp_path / "data"

    def vault_factory(path):
        return CredentialVault(
            vault_path=path,
            keyring_manager=KeyringManager(
                config_dir=tmp_path / "keyring",
                prefer_fallback=True,
            ),
        )

    account_store = AccountProviderConfigStore(
        data_root,
        vault_factory=vault_factory,
    )
    central_store = CentralProviderConfigStore(store=account_store)
    central_store.set_provider("gemini", {
        "api_key": "central-test-provider-key",
        "model": "gemini-2.5-flash",
        "_elara_connection_verified": True,
    })

    monkeypatch.setattr(account_config, "get_data_dir", lambda: data_root)
    monkeypatch.setattr(server, "_central_provider_store", central_store)
    monkeypatch.setattr(
        server.ElaraSettings,
        "from_environment",
        classmethod(lambda cls: ElaraSettings()),
    )
    monkeypatch.setattr(
        server,
        "get_current_user",
        lambda _request: {"sub": "real-core-member@example.com", "role": "reader"},
    )
    monkeypatch.setattr(
        chat_routes,
        "_store",
        ConversationStore(tmp_path / "real-core-conversations.db"),
    )

    calls = []

    def fake_generate(provider, brain_request):
        calls.append((provider, brain_request))
        assert provider.settings.gemini_api_key == "central-test-provider-key"
        return BrainResponse(
            content="Real ELARA Core processed the chat",
            provider="gemini",
        )

    monkeypatch.setattr(GeminiProvider, "generate", fake_generate)
    server.get_user_core.cache_clear()

    try:
        response = server.chat(
            server.ChatRequest(message="Please explain how ELARA handles a normal chat"),
            _request(),
        )

        assert response.content == "Real ELARA Core processed the chat"
        assert response.provider == "gemini"
        assert response.conversation_id
        assert len(calls) == 1
        provider, brain_request = calls[0]
        assert provider.__class__ is GeminiProvider
        assert brain_request.authenticated_user_id == "real-core-member@example.com"
        assert brain_request.authenticated_session_id == response.conversation_id
        assert brain_request.message == "Please explain how ELARA handles a normal chat"
        core = server.get_user_core("real-core-member@example.com")
        assert core.__class__.__name__ == "ElaraCore"
        assert core.provider_router.default_provider == "gemini"
        assert core.settings.memory_path.endswith("memories.json")
        assert "real-core-member@example.com" not in core.settings.memory_path
    finally:
        server.get_user_core.cache_clear()



def test_chat_is_locked_until_provider_connection_is_verified(tmp_path, monkeypatch):
    from fastapi import HTTPException
    import pytest

    def vault_factory(path):
        return CredentialVault(
            vault_path=path,
            keyring_manager=KeyringManager(
                config_dir=tmp_path / "keyring",
                prefer_fallback=True,
            ),
        )

    store = AccountProviderConfigStore(
        tmp_path / "data",
        vault_factory=vault_factory,
    )
    central_store = CentralProviderConfigStore(store=store)
    central_store.set_provider("gemini", {
        "api_key": "configured-but-not-tested",
        "model": "gemini-2.5-flash",
    })
    monkeypatch.setattr(server, "_central_provider_store", central_store)
    monkeypatch.setattr(
        server,
        "get_current_user",
        lambda _request: {"sub": "locked-member@example.com", "role": "admin"},
    )
    monkeypatch.setattr(
        chat_routes,
        "_store",
        ConversationStore(tmp_path / "locked-conversations.db"),
    )

    with pytest.raises(HTTPException) as exc:
        server.chat(
            server.ChatRequest(message="Should not reach the model"),
            _request(),
        )
    assert exc.value.status_code == 423
    assert "setup is incomplete" in exc.value.detail.lower()



def test_legacy_admin_provider_endpoint_cannot_forge_connection_verification(
    tmp_path, monkeypatch
):
    store = CentralProviderConfigStore(
        store=AccountProviderConfigStore(
            tmp_path / "data",
            vault_factory=lambda path: CredentialVault(
                vault_path=path,
                keyring_manager=KeyringManager(
                    config_dir=tmp_path / "keyring",
                    prefer_fallback=True,
                ),
            ),
        )
    )
    monkeypatch.setattr(server, "_central_provider_store", store)
    monkeypatch.setattr(
        server,
        "get_current_user",
        lambda _request: {"sub": "owner@example.com", "role": "admin"},
    )

    response = server.set_central_provider(
        server._request(),
        server.CentralProviderRequest(
            provider="gemini",
            config={
                "api_key": "unverified-secret",
                "_elara_connection_verified": True,
            },
        ),
    )

    assert response == {"message": "Central provider configuration saved"}
    saved = store.get_provider("gemini")
    assert saved["api_key"] == "unverified-secret"
    assert saved.get("_elara_connection_verified") is not True

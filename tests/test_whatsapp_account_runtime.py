"""Tests for isolated WhatsApp account runtime state."""
from types import SimpleNamespace

import pytest

from elara.channels.whatsapp.account_runtime import WhatsAppAccountRuntimeRegistry


class _Core:
    def __init__(self):
        self.approval_manager = object()


def _settings(token):
    return SimpleNamespace(verify_token=token, session_ttl_hours=24)


def test_registry_resolves_only_matching_account_token():
    registry = WhatsAppAccountRuntimeRegistry()
    first = registry.register("account-a", _Core(), _settings("secret-a"))
    second = registry.register("account-b", _Core(), _settings("secret-b"))

    assert registry.resolve_verify_token("secret-a") is first
    assert registry.resolve_verify_token("secret-b") is second
    assert registry.resolve_verify_token("wrong") is None
    assert registry.resolve_verify_token("") is None
    assert first.owner_key != second.owner_key


def test_each_account_has_independent_sessions_and_history():
    registry = WhatsAppAccountRuntimeRegistry()
    first = registry.register("account-a", _Core(), _settings("secret-a"))
    second = registry.register("account-b", _Core(), _settings("secret-b"))

    first.sessions.get_or_create("chat-a", "sender-a")
    second.sessions.get_or_create("chat-b", "sender-b")
    first.add_history("chat-a", "user", "private A")
    second.add_history("chat-b", "user", "private B")

    assert first.sessions.get_session("chat-a") is not None
    assert first.sessions.get_session("chat-b") is None
    assert second.sessions.get_session("chat-b") is not None
    assert second.sessions.get_session("chat-a") is None
    assert first.get_history("chat-a") == [("user", "private A")]
    assert second.get_history("chat-b") == [("user", "private B")]
    assert first.get_history("chat-b") == []
    assert second.get_history("chat-a") == []


def test_history_is_bounded_and_role_validated():
    registry = WhatsAppAccountRuntimeRegistry()
    runtime = registry.register("account-a", _Core(), _settings("secret-a"))
    for index in range(4):
        runtime.add_history("chat", "user", str(index), max_messages=2)

    assert runtime.get_history("chat") == [("user", "2"), ("user", "3")]
    with pytest.raises(ValueError):
        runtime.add_history("chat", "owner", "invalid")


def test_registry_rejects_shared_core_and_duplicate_token():
    registry = WhatsAppAccountRuntimeRegistry()
    shared_core = _Core()
    registry.register("account-a", shared_core, _settings("secret-a"))

    with pytest.raises(ValueError, match="cannot be shared"):
        registry.register("account-b", shared_core, _settings("secret-b"))
    with pytest.raises(ValueError, match="unique"):
        registry.register("account-c", _Core(), _settings("secret-a"))


def test_registry_requires_owner_core_and_token():
    registry = WhatsAppAccountRuntimeRegistry()
    with pytest.raises(ValueError, match="owner_id"):
        registry.register("", _Core(), _settings("secret-a"))
    with pytest.raises(ValueError, match="verify_token"):
        registry.register("account-a", _Core(), _settings(""))
    with pytest.raises(ValueError, match="core"):
        registry.register("account-a", object(), _settings("secret-a"))


def test_unregister_revokes_token_lookup():
    registry = WhatsAppAccountRuntimeRegistry()
    runtime = registry.register("account-a", _Core(), _settings("secret-a"))

    assert registry.unregister("account-a") is True
    assert registry.resolve_verify_token("secret-a") is None
    assert registry.get_for_owner("account-a") is None
    assert registry.account_count == 0
    assert runtime.owner_key

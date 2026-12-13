"""Security regression: webhook payloads cannot select another ELARA account."""
from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

from elara.channels.whatsapp.account_runtime import WhatsAppAccountRuntimeRegistry
from elara.channels.whatsapp.webhook import create_account_webhook_handler


class _Core:
    def __init__(self, answer: str):
        self.approval_manager = object()
        self.answer = answer
        self.calls = []

    def process(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(content=self.answer)

    def auto_remember(self, *_args):
        return None


def _settings(token: str):
    return SimpleNamespace(
        verify_token=token,
        session_ttl_hours=24,
        allowed_jids=[],
        reply_prefix="ELARA: ",
        max_message_length=4096,
        chunk_delay_ms=0,
        voice_enabled=False,
    )


def test_webhook_payload_cannot_override_token_selected_account():
    registry = WhatsAppAccountRuntimeRegistry()
    core_a = _Core("private response A")
    core_b = _Core("private response B")
    runtime_a = registry.register("account-a", core_a, _settings("secret-a"))
    registry.register("account-b", core_b, _settings("secret-b"))
    handler = create_account_webhook_handler(registry)

    class _Request:
        headers = {"X-Verify-Token": "secret-a"}

        async def json(self):
            return {
                "chatId": "chat-a",
                "senderId": "sender-a",
                "text": "hello",
                # Untrusted fields must never influence account selection.
                "owner_id": "account-b",
                "user_id": "account-b",
                "account_id": "account-b",
                "tenant_id": "account-b",
            }

    response = asyncio.run(handler(_Request()))
    payload = json.loads(response.body)

    assert response.status_code == 200
    assert payload["response"] == "ELARA: private response A"
    assert len(core_a.calls) == 1
    assert core_a.calls[0]["message"] == "hello"
    assert core_b.calls == []
    assert runtime_a.get_history("chat-a")[-1] == ("assistant", "private response A")

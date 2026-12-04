"""
Tests for ELARA WhatsApp channel (Phase 1).

Covers:
- WhatsAppSettings (env var mapping, validation)
- SessionMap (create, stability, reverse lookup, TTL)
- ApprovalBridge (Urdu/Hindi yes/no classification, pending flow)
- Webhook message chunking
"""
from __future__ import annotations

import os
import time
from datetime import datetime, timedelta, timezone

import pytest


# ---------------------------------------------------------------------------
# WhatsAppSettings
# ---------------------------------------------------------------------------

class TestWhatsAppSettings:
    def test_defaults_disabled(self, monkeypatch):
        from elara.channels.whatsapp.config import WhatsAppSettings
        monkeypatch.delenv("ELARA_WHATSAPP_ENABLED", raising=False)
        s = WhatsAppSettings.from_environment()
        assert s.enabled is False
        assert s.worker_port == 8081

    def test_enabled_from_env(self, monkeypatch):
        from elara.channels.whatsapp.config import WhatsAppSettings
        monkeypatch.setenv("ELARA_WHATSAPP_ENABLED", "true")
        s = WhatsAppSettings.from_environment()
        assert s.enabled is True

    def test_token_validation(self, monkeypatch):
        from elara.channels.whatsapp.config import WhatsAppSettings
        monkeypatch.setenv("ELARA_WHATSAPP_ENABLED", "true")
        monkeypatch.setenv("ELARA_WHATSAPP_VERIFY_TOKEN", "x" * 32)
        monkeypatch.setenv("ELARA_WHATSAPP_ACCESS_TOKEN", "y" * 32)
        s = WhatsAppSettings.from_environment()
        assert s.validate() == []

    def test_short_token_fails_validation(self, monkeypatch):
        from elara.channels.whatsapp.config import WhatsAppSettings
        monkeypatch.setenv("ELARA_WHATSAPP_ENABLED", "true")
        monkeypatch.setenv("ELARA_WHATSAPP_VERIFY_TOKEN", "short")
        s = WhatsAppSettings.from_environment()
        errors = s.validate()
        assert any("VERIFY_TOKEN" in e for e in errors)

    def test_elara_settings_integration(self, monkeypatch):
        from elara.config.settings import ElaraSettings
        monkeypatch.delenv("ELARA_WHATSAPP_ENABLED", raising=False)
        s = ElaraSettings.from_environment()
        assert hasattr(s, "whatsapp")
        assert s.whatsapp.enabled in (True, False)


# ---------------------------------------------------------------------------
# SessionMap
# ---------------------------------------------------------------------------

class TestSessionMap:
    def test_get_or_create_new(self):
        from elara.channels.whatsapp.session_map import SessionMap
        sm = SessionMap(ttl_hours=24)
        sid, uid = sm.get_or_create("923030437055@s.whatsapp.net", "923030437055@s.whatsapp.net")
        assert sid.startswith("whatsapp_")
        assert uid == "923030437055"

    def test_session_stability(self):
        from elara.channels.whatsapp.session_map import SessionMap
        sm = SessionMap(ttl_hours=24)
        jid = "923030437055@s.whatsapp.net"
        sid1, _ = sm.get_or_create(jid, jid)
        sid2, _ = sm.get_or_create(jid, jid)
        assert sid1 == sid2
        assert sm.stats()["total_sessions"] == 1

    def test_reverse_lookup(self):
        from elara.channels.whatsapp.session_map import SessionMap
        sm = SessionMap(ttl_hours=24)
        jid = "923030437055@s.whatsapp.net"
        sid, _ = sm.get_or_create(jid, jid)
        info = sm.get_by_session_id(sid)
        assert info is not None
        assert info.chat_id == jid

    def test_different_chats_different_sessions(self):
        from elara.channels.whatsapp.session_map import SessionMap
        sm = SessionMap(ttl_hours=24)
        sid1, _ = sm.get_or_create("111@s.whatsapp.net", "111@s.whatsapp.net")
        sid2, _ = sm.get_or_create("222@s.whatsapp.net", "222@s.whatsapp.net")
        assert sid1 != sid2
        assert sm.stats()["total_sessions"] == 2

    def test_ttl_expiry(self):
        from elara.channels.whatsapp.session_map import SessionMap
        sm = SessionMap(ttl_hours=1)
        jid = "111@s.whatsapp.net"
        sm.get_or_create(jid, jid)
        # Force expiry
        info = sm.get_session(jid)
        info.last_activity = datetime.now(timezone.utc) - timedelta(hours=2)
        removed = sm.cleanup_expired()
        assert removed == 1
        assert sm.get_session(jid) is None

    def test_remove(self):
        from elara.channels.whatsapp.session_map import SessionMap
        sm = SessionMap(ttl_hours=24)
        jid = "111@s.whatsapp.net"
        sm.get_or_create(jid, jid)
        assert sm.remove(jid) is True
        assert sm.stats()["total_sessions"] == 0


# ---------------------------------------------------------------------------
# classify_response
# ---------------------------------------------------------------------------

class TestClassifyResponse:
    def test_english_affirmative(self):
        from elara.channels.whatsapp.approval_bridge import classify_response
        for word in ("yes", "yep", "OK", "sure", "approve", "go ahead", "Yes"):
            assert classify_response(word) is True, word

    def test_english_negative(self):
        from elara.channels.whatsapp.approval_bridge import classify_response
        for word in ("no", "nope", "reject", "cancel", "stop"):
            assert classify_response(word) is False, word

    def test_urdu_affirmative(self):
        from elara.channels.whatsapp.approval_bridge import classify_response
        for word in ("haan", "theek", "jii", "kardo", "shuru karo", "haan ji"):
            assert classify_response(word) is True, word

    def test_urdu_negative(self):
        from elara.channels.whatsapp.approval_bridge import classify_response
        for word in ("nahi", "nahin", "mat", "bas", "band"):
            assert classify_response(word) is False, word

    def test_ambiguous_returns_none(self):
        from elara.channels.whatsapp.approval_bridge import classify_response
        for word in ("hello", "maybe", "kya haal hai", "what about the files"):
            assert classify_response(word) is None, word


# ---------------------------------------------------------------------------
# ApprovalBridge
# ---------------------------------------------------------------------------

class TestApprovalBridge:
    def _make_manager_stub(self):
        """Minimal ApprovalManager stand-in for bridge tests."""
        from elara.channels.whatsapp.approval_bridge import ApprovalBridgeResult  # noqa: F401

        class StubApprovalManager:
            def __init__(self):
                self.calls = []

            def check_approval(self, request_id, user_response):
                from elara.tools.approval_manager import ApprovalDecision
                self.calls.append((request_id, user_response))
                return ApprovalDecision(
                    request_id=request_id,
                    action="terminal.run",
                    target="echo test",
                    user_response=user_response,
                    extracted_token=user_response,
                    token_is_explicit_approval=user_response == "yes",
                    token_is_conditional=False,
                    token_is_uncertain=False,
                    token_is_ambiguous=False,
                    policy_result="APPROVED" if user_response == "yes" else "REJECTED",
                    timestamp=datetime.now(timezone.utc).isoformat(),
                    expiry_status="active",
                    consumed_status="consumed",
                    execution_decision=user_response == "yes",
                    reason="test",
                )
        return StubApprovalManager()

    def test_register_and_check_yes(self):
        from elara.channels.whatsapp.approval_bridge import ApprovalBridge
        mgr = self._make_manager_stub()
        bridge = ApprovalBridge(mgr)
        bridge.register_pending(
            session_id="whatsapp_ab12",
            user_id="923030437055",
            request_id="req_1",
            tool_name="terminal",
            arguments={"command": "echo test"},
        )
        result = bridge.check_reply("yes", "whatsapp_ab12", "923030437055")
        assert result.matched is True
        assert result.decision is not None
        assert result.decision.execution_decision is True
        # Pending consumed after decision
        assert bridge.get_pending("whatsapp_ab12", "923030437055") is None

    def test_check_no_blocks(self):
        from elara.channels.whatsapp.approval_bridge import ApprovalBridge
        mgr = self._make_manager_stub()
        bridge = ApprovalBridge(mgr)
        bridge.register_pending(
            session_id="whatsapp_ab12",
            user_id="923030437055",
            request_id="req_2",
            tool_name="terminal",
            arguments={"command": "rm -rf /"},
        )
        result = bridge.check_reply("nahi", "whatsapp_ab12", "923030437055")
        assert result.matched is True
        assert result.decision.execution_decision is False

    def test_user_mismatch_rejected(self):
        from elara.channels.whatsapp.approval_bridge import ApprovalBridge
        mgr = self._make_manager_stub()
        bridge = ApprovalBridge(mgr)
        bridge.register_pending(
            session_id="whatsapp_ab12",
            user_id="923030437055",
            request_id="req_3",
            tool_name="terminal",
            arguments={},
        )
        result = bridge.check_reply("yes", "whatsapp_ab12", "999999999999")
        assert result.matched is False
        assert "mismatch" in result.reason.lower()

    def test_ambiguous_keeps_pending(self):
        from elara.channels.whatsapp.approval_bridge import ApprovalBridge
        mgr = self._make_manager_stub()
        bridge = ApprovalBridge(mgr)
        bridge.register_pending(
            session_id="whatsapp_ab12",
            user_id="923030437055",
            request_id="req_4",
            tool_name="terminal",
            arguments={},
        )
        result = bridge.check_reply("kya haal hai", "whatsapp_ab12", "923030437055")
        assert result.matched is True
        assert result.decision is None
        # Pending must still exist for follow-up
        assert bridge.get_pending("whatsapp_ab12", "923030437055") is not None

    def test_no_pending_returns_unmatched(self):
        from elara.channels.whatsapp.approval_bridge import ApprovalBridge
        mgr = self._make_manager_stub()
        bridge = ApprovalBridge(mgr)
        result = bridge.check_reply("yes", "whatsapp_nothing", "923030437055")
        assert result.matched is False

    def test_format_approval_request(self):
        from elara.channels.whatsapp.approval_bridge import ApprovalBridge, PendingApproval
        bridge = ApprovalBridge(self._make_manager_stub())
        pending = PendingApproval(
            request_id="r1",
            session_id="s1",
            user_id="u1",
            tool_name="terminal",
            arguments={"command": "ls"},
            description="List files",
        )
        msg = bridge.format_approval_request(pending)
        assert "terminal" in msg
        assert "yes" in msg.lower()
        assert "no" in msg.lower()


class TestWebhookVerifyToken:
    def test_verify_token_uses_configured_secret(self):
        from types import SimpleNamespace
        from elara.channels.whatsapp import webhook

        previous = webhook._settings
        try:
            webhook._settings = SimpleNamespace(verify_token="secret-token")
            request = SimpleNamespace(headers={"X-Verify-Token": "secret-token"})
            assert webhook.require_verify_token(request) is True
        finally:
            webhook._settings = previous

    def test_verify_token_rejects_missing_or_wrong_secret(self):
        from types import SimpleNamespace
        from elara.channels.whatsapp import webhook

        previous = webhook._settings
        try:
            webhook._settings = SimpleNamespace(verify_token="secret-token")
            assert webhook.require_verify_token(SimpleNamespace(headers={})) is False
            assert webhook.require_verify_token(
                SimpleNamespace(headers={"X-Verify-Token": "wrong-token"})
            ) is False
        finally:
            webhook._settings = previous

    def test_verify_token_fails_closed_without_settings(self):
        from types import SimpleNamespace
        from elara.channels.whatsapp import webhook

        previous = webhook._settings
        try:
            webhook._settings = None
            assert webhook.require_verify_token(
                SimpleNamespace(headers={"X-Verify-Token": "secret-token"})
            ) is False
        finally:
            webhook._settings = previous

class TestWebhookSenderAllowlist:
    def test_empty_allowlist_preserves_open_mode(self):
        from elara.channels.whatsapp.webhook import is_sender_allowed
        assert is_sender_allowed("123@s.whatsapp.net", []) is True

    def test_configured_allowlist_requires_exact_sender_match(self):
        from elara.channels.whatsapp.webhook import is_sender_allowed
        allowed = ["123@s.whatsapp.net"]
        assert is_sender_allowed("123@s.whatsapp.net", allowed) is True
        assert is_sender_allowed("456@s.whatsapp.net", allowed) is False
        assert is_sender_allowed(None, allowed) is False
        assert is_sender_allowed("", allowed) is False


# ---------------------------------------------------------------------------
# Webhook chunking
# ---------------------------------------------------------------------------

class TestWebhookChunking:
    def test_short_message_single_chunk(self):
        from elara.channels.whatsapp.webhook import chunk_message
        assert chunk_message("hello", 4096) == ["hello"]

    def test_long_message_split_at_word_boundary(self):
        from elara.channels.whatsapp.webhook import chunk_message
        text = "word " * 2000  # 10000 chars
        chunks = chunk_message(text, 1000)
        assert all(len(c) <= 1000 for c in chunks)
        assert "".join(c for c in chunks).count("word") >= 2000

    def test_no_chunk_splits_a_word_midway_at_arbitrary_pos_ok(self):
        from elara.channels.whatsapp.webhook import chunk_message
        # No spaces at all -> hard split
        text = "a" * 5000
        chunks = chunk_message(text, 1000)
        assert len(chunks) == 5
        assert all(len(c) == 1000 for c in chunks)


# ---------------------------------------------------------------------------
# Worker (unit-level, no subprocess spawn)
# ---------------------------------------------------------------------------

class TestWorker:
    def test_worker_config_urls(self):
        from elara.channels.whatsapp.worker import WorkerConfig, WorkerProcess
        cfg = WorkerConfig(host="127.0.0.1", port=8081)
        w = WorkerProcess(cfg)
        assert w.base_url == "http://127.0.0.1:8081"
        assert w.health_url == "http://127.0.0.1:8081/health"
        assert not w.is_running

    def test_supervisor_status_shape(self):
        from elara.channels.whatsapp.config import WhatsAppSettings
        from elara.channels.whatsapp.worker import WorkerSupervisor
        ws = WorkerSupervisor(WhatsAppSettings())
        status = ws.status
        assert "running" in status
        assert "worker" in status
        assert status["worker"]["running"] is False
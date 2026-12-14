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


class _ProcessingCore(_Core):
    def __init__(self, response):
        super().__init__()
        self.response = response
        self.calls = []

    def process(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(content=self.response)

    def auto_remember(self, user_text, response_text):
        return None


def _processing_settings(token, allowed_jids=None):
    return SimpleNamespace(
        verify_token=token,
        session_ttl_hours=24,
        allowed_jids=allowed_jids or [],
        reply_prefix="ELARA: ",
        max_message_length=4096,
        chunk_delay_ms=300,
    )


def test_account_message_processing_uses_only_selected_runtime():
    import asyncio
    from elara.channels.whatsapp.webhook import process_account_message

    registry = WhatsAppAccountRuntimeRegistry()
    core_a = _ProcessingCore("private response A")
    core_b = _ProcessingCore("private response B")
    runtime_a = registry.register("account-a", core_a, _processing_settings("secret-a"))
    runtime_b = registry.register("account-b", core_b, _processing_settings("secret-b"))

    payload_a = {"chatId": "chat-a", "senderId": "sender-a", "text": "hello A"}
    payload_b = {"chatId": "chat-b", "senderId": "sender-b", "text": "hello B"}
    result_a = asyncio.run(process_account_message(runtime_a, payload_a))
    result_b = asyncio.run(process_account_message(runtime_b, payload_b))

    assert result_a["response"] == "ELARA: private response A"
    assert result_b["response"] == "ELARA: private response B"
    assert core_a.calls[0]["message"] == "hello A"
    assert core_b.calls[0]["message"] == "hello B"
    assert core_a.calls[0]["conversation_history"] == []
    assert core_b.calls[0]["conversation_history"] == []
    assert runtime_a.get_history("chat-a") == [
        ("user", "hello A"),
        ("assistant", "private response A"),
    ]
    assert runtime_b.get_history("chat-b") == [
        ("user", "hello B"),
        ("assistant", "private response B"),
    ]
    assert runtime_a.get_history("chat-b") == []
    assert runtime_b.get_history("chat-a") == []


def test_account_message_processing_enforces_account_allowlist():
    import asyncio
    from elara.channels.whatsapp.webhook import process_account_message

    registry = WhatsAppAccountRuntimeRegistry()
    core = _ProcessingCore("should not run")
    runtime = registry.register(
        "account-a",
        core,
        _processing_settings("secret-a", ["allowed@s.whatsapp.net"]),
    )

    result = asyncio.run(process_account_message(
        runtime,
        {
            "chatId": "chat-a",
            "senderId": "blocked@s.whatsapp.net",
            "text": "hello",
        },
    ))

    assert result == {"error": "sender_not_allowed"}
    assert core.calls == []
    assert runtime.sessions.get_session("chat-a") is None


def test_token_routed_account_webhook_rejects_unknown_token():
    import asyncio
    from elara.channels.whatsapp.webhook import create_account_webhook_handler

    registry = WhatsAppAccountRuntimeRegistry()
    handler = create_account_webhook_handler(registry)

    class _Request:
        headers = {"X-Verify-Token": "unknown"}

        async def json(self):
            return {"chatId": "chat", "senderId": "sender", "text": "hello"}

    response = asyncio.run(handler(_Request()))
    assert response.status_code == 401


def test_token_routed_account_webhook_uses_matching_account():
    import asyncio
    import json
    from elara.channels.whatsapp.webhook import create_account_webhook_handler

    registry = WhatsAppAccountRuntimeRegistry()
    core = _ProcessingCore("isolated reply")
    runtime = registry.register("account-a", core, _processing_settings("account-secret"))
    handler = create_account_webhook_handler(registry)

    class _Request:
        headers = {"X-Verify-Token": "account-secret"}

        async def json(self):
            return {
                "chatId": "account-chat",
                "senderId": "sender-a",
                "text": "account message",
            }

    response = asyncio.run(handler(_Request()))
    payload = json.loads(response.body)
    assert response.status_code == 200
    assert payload["status"] == "processed"
    assert payload["response"] == "ELARA: isolated reply"
    assert core.calls[0]["message"] == "account message"
    assert runtime.get_history("account-chat")[-1] == ("assistant", "isolated reply")

def test_voice_note_is_transcribed_and_gets_synthesized_voice_reply(tmp_path):
    import asyncio
    import base64
    from elara.channels.whatsapp.webhook import process_account_message

    class _FakeSTT:
        def transcribe_file(self, path, language=None):
            assert path == str(tmp_path / "incoming.ogg")
            assert language is None
            return "Assalam o alaikum, kya haal hai?"

    class _FakeVoiceEngine:
        stt = _FakeSTT()

        def synthesize_speech(self, text, output_path=None, language=None):
            assert text == "Wa alaikum assalam, main theek hoon."
            assert language == "ur"
            return b"fake-mp3-audio"

    core = _ProcessingCore("Wa alaikum assalam, main theek hoon.")
    runtime = WhatsAppAccountRuntimeRegistry().register(
        "voice-account",
        core,
        SimpleNamespace(
            verify_token="voice-secret",
            session_ttl_hours=24,
            allowed_jids=[],
            reply_prefix="ELARA: ",
            max_message_length=4096,
            chunk_delay_ms=300,
            voice_enabled=True,
        ),
    )
    runtime.voice_engine = _FakeVoiceEngine()

    result = asyncio.run(process_account_message(runtime, {
        "chatId": "voice-chat",
        "senderId": "voice-sender",
        "type": "audio",
        "text": "",
        "mediaPath": str(tmp_path / "incoming.ogg"),
    }))

    assert result["status"] == "processed"
    assert result["voice_reply"] is True
    assert base64.b64decode(result["response_audio"]) == b"fake-mp3-audio"
    assert core.calls[0]["message"] == "Assalam o alaikum, kya haal hai?"


def test_voice_note_transcription_failure_does_not_send_placeholder_to_ai(tmp_path):
    import asyncio
    from elara.channels.whatsapp.webhook import process_account_message

    class _BrokenSTT:
        def transcribe_file(self, path, language=None):
            raise RuntimeError("model unavailable")

    class _FakeVoiceEngine:
        stt = _BrokenSTT()

    core = _ProcessingCore("should not run")
    runtime = WhatsAppAccountRuntimeRegistry().register(
        "voice-account-fail",
        core,
        SimpleNamespace(
            verify_token="voice-secret-fail",
            session_ttl_hours=24,
            allowed_jids=[],
            reply_prefix="ELARA: ",
            max_message_length=4096,
            chunk_delay_ms=300,
            voice_enabled=True,
        ),
    )
    runtime.voice_engine = _FakeVoiceEngine()

    result = asyncio.run(process_account_message(runtime, {
        "chatId": "voice-chat",
        "senderId": "voice-sender",
        "type": "audio",
        "text": "",
        "mediaPath": str(tmp_path / "incoming.ogg"),
    }))

    assert result["error"] == "voice_transcription_failed"
    assert core.calls == []


class _FakeWorkerManager:
    def __init__(self):
        from pathlib import Path
        from types import SimpleNamespace
        self.workers = {}
        self.started = set()
        self.stopped = set()

    def get_or_create(self, owner_id):
        from pathlib import Path
        from types import SimpleNamespace
        if owner_id not in self.workers:
            key = str(len(self.workers) + 1) * 64
            config = SimpleNamespace(
                host="127.0.0.1",
                port=19000 + len(self.workers),
                verify_token=f"verify-{owner_id}",
                access_token=f"access-{owner_id}",
                session_db=Path("/tmp") / key / "session.db",
                media_dir=Path("/tmp") / key / "media",
            )
            self.workers[owner_id] = SimpleNamespace(worker=SimpleNamespace(config=config))
        return self.workers[owner_id]

    async def start_for_user(self, owner_id):
        self.started.add(owner_id)
        return True

    async def stop_for_user(self, owner_id):
        self.stopped.add(owner_id)
        self.workers.pop(owner_id, None)
        return True

    def status_for_user(self, owner_id):
        return {"running": owner_id in self.started}

    async def stop_all(self):
        self.workers.clear()
        self.started.clear()


@pytest.mark.asyncio
async def test_account_service_provisions_isolated_worker_and_runtime(tmp_path):
    from elara.channels.whatsapp.account_runtime import WhatsAppAccountService
    from elara.channels.whatsapp.config import WhatsAppSettings

    manager = _FakeWorkerManager()
    cores = {}

    def make_core(owner_id):
        cores[owner_id] = _Core()
        return cores[owner_id]

    service = WhatsAppAccountService(
        WhatsAppSettings(session_db=tmp_path / "shared" / "session.db",
                         media_dir=tmp_path / "shared" / "media"),
        make_core,
        worker_manager=manager,
        opt_in_store=__import__("elara.channels.whatsapp.account_runtime", fromlist=["WhatsAppAccountOptInStore"]).WhatsAppAccountOptInStore(tmp_path),
    )

    assert await service.start_for_user("member-a") is True
    assert await service.start_for_user("member-b") is True
    runtime_a = service.runtime_for_user("member-a")
    runtime_b = service.runtime_for_user("member-b")

    assert runtime_a is not None and runtime_b is not None
    assert runtime_a.core is not runtime_b.core
    assert runtime_a.settings.session_db != runtime_b.settings.session_db
    assert runtime_a.settings.verify_token != runtime_b.settings.verify_token
    assert runtime_a.settings.worker_port != runtime_b.settings.worker_port
    assert service.registry.resolve_verify_token(runtime_a.settings.verify_token) is runtime_a
    assert service.registry.resolve_verify_token(runtime_b.settings.verify_token) is runtime_b
    assert manager.started == {"member-a", "member-b"}


@pytest.mark.asyncio
async def test_account_service_stop_revokes_webhook_route_before_worker(tmp_path):
    from elara.channels.whatsapp.account_runtime import WhatsAppAccountService
    from elara.channels.whatsapp.config import WhatsAppSettings

    manager = _FakeWorkerManager()
    service = WhatsAppAccountService(
        WhatsAppSettings(session_db=tmp_path / "session.db"),
        lambda _owner: _Core(),
        worker_manager=manager,
        opt_in_store=__import__("elara.channels.whatsapp.account_runtime", fromlist=["WhatsAppAccountOptInStore"]).WhatsAppAccountOptInStore(tmp_path),
    )
    await service.start_for_user("member-a")
    token = service.runtime_for_user("member-a").settings.verify_token

    assert await service.stop_for_user("member-a") is True
    assert service.runtime_for_user("member-a") is None
    assert service.registry.resolve_verify_token(token) is None
    assert "member-a" in manager.stopped


@pytest.mark.asyncio
async def test_account_service_rolls_back_worker_if_core_creation_fails(tmp_path):
    from elara.channels.whatsapp.account_runtime import WhatsAppAccountService
    from elara.channels.whatsapp.config import WhatsAppSettings

    manager = _FakeWorkerManager()

    def fail_core(_owner):
        raise RuntimeError("provider unavailable")

    service = WhatsAppAccountService(
        WhatsAppSettings(session_db=tmp_path / "session.db"),
        fail_core,
        worker_manager=manager,
        opt_in_store=__import__("elara.channels.whatsapp.account_runtime", fromlist=["WhatsAppAccountOptInStore"]).WhatsAppAccountOptInStore(tmp_path),
    )
    with pytest.raises(RuntimeError, match="provider unavailable"):
        await service.start_for_user("member-a")
    assert service.runtime_for_user("member-a") is None
    assert "member-a" in manager.stopped
    assert service.registry.account_count == 0



@pytest.mark.parametrize(
    ("provider", "configured_language", "expected_language"),
    [
        ("faster-whisper", "", None),
        ("faster-whisper", "ur", "ur"),
        ("vosk", "", "en"),
    ],
)
def test_account_voice_engine_uses_multilingual_auto_detection(
    monkeypatch, provider, configured_language, expected_language
):
    import threading
    from types import SimpleNamespace
    import elara.voice.engine as voice_engine_module
    from elara.channels.whatsapp.webhook import _account_voice_engine

    captured = {}

    class _FakeVoiceEngine:
        def __init__(self, config):
            captured["config"] = config

    monkeypatch.setenv("ELARA_WHATSAPP_STT_PROVIDER", provider)
    monkeypatch.setenv("ELARA_WHATSAPP_STT_LANGUAGE", configured_language)
    monkeypatch.setattr(
        voice_engine_module, "VoiceConfig",
        lambda **kwargs: SimpleNamespace(**kwargs),
    )
    monkeypatch.setattr(voice_engine_module, "VoiceEngine", _FakeVoiceEngine)

    runtime = SimpleNamespace(voice_engine=None, _voice_lock=threading.RLock())
    engine = _account_voice_engine(runtime)

    assert engine is runtime.voice_engine
    assert captured["config"].stt_provider == provider
    assert captured["config"].stt_language == expected_language



def test_voice_note_without_downloaded_media_never_reaches_ai():
    import asyncio
    from types import SimpleNamespace
    from elara.channels.whatsapp.webhook import process_account_message

    core = _ProcessingCore("must not be called")
    runtime = WhatsAppAccountRuntimeRegistry().register(
        "voice-media-missing",
        core,
        SimpleNamespace(
            verify_token="voice-media-secret",
            session_ttl_hours=24,
            allowed_jids=[],
            reply_prefix="ELARA: ",
            max_message_length=4096,
            chunk_delay_ms=300,
            voice_enabled=True,
        ),
    )

    result = asyncio.run(process_account_message(runtime, {
        "chatId": "voice-chat",
        "senderId": "voice-sender",
        "type": "audio",
        "isVoiceNote": True,
        "mediaDownloadError": True,
        "text": "",
    }))

    assert result["error"] == "voice_media_download_failed"
    assert core.calls == []


def test_ordinary_audio_attachment_is_not_transcribed_or_replied_to_with_voice(tmp_path):
    import asyncio
    from types import SimpleNamespace
    from elara.channels.whatsapp.webhook import process_account_message

    class _UnexpectedSTT:
        def transcribe_file(self, *_args, **_kwargs):
            raise AssertionError("ordinary audio attachment must not enter voice-note STT")

    class _VoiceEngine:
        stt = _UnexpectedSTT()

        def synthesize_speech(self, *_args, **_kwargs):
            raise AssertionError("ordinary audio attachment must not trigger voice TTS")

    core = _ProcessingCore("I received an audio attachment.")
    runtime = WhatsAppAccountRuntimeRegistry().register(
        "ordinary-audio-account",
        core,
        SimpleNamespace(
            verify_token="ordinary-audio-secret",
            session_ttl_hours=24,
            allowed_jids=[],
            reply_prefix="ELARA: ",
            max_message_length=4096,
            chunk_delay_ms=300,
            voice_enabled=True,
        ),
    )
    runtime.voice_engine = _VoiceEngine()

    result = asyncio.run(process_account_message(runtime, {
        "chatId": "audio-chat",
        "senderId": "audio-sender",
        "type": "audio",
        "isVoiceNote": False,
        "text": "",
        "mediaPath": str(tmp_path / "music.mp3"),
    }))

    assert result["status"] == "processed"
    assert result.get("voice_reply") is None
    assert core.calls[0]["message"] == f"[Audio: {tmp_path / 'music.mp3'}] "


def test_voice_note_transcript_is_used_for_approval_and_memory(tmp_path):
    import asyncio
    from types import SimpleNamespace
    from elara.channels.whatsapp.webhook import process_account_message

    class _STT:
        def transcribe_file(self, _path, language=None):
            assert language is None
            return "please remember this and approve the request"

    class _VoiceEngine:
        stt = _STT()

    class _ApprovalBridge:
        def __init__(self):
            self.checked = []

        def check_reply(self, text, *_args):
            self.checked.append(text)
            return SimpleNamespace(matched=False)

    class _MemoryCore(_ProcessingCore):
        def __init__(self):
            super().__init__("Noted.")
            self.remembered = []

        def auto_remember(self, user_text, response_text):
            self.remembered.append((user_text, response_text))

    core = _MemoryCore()
    runtime = WhatsAppAccountRuntimeRegistry().register(
        "voice-transcript-account",
        core,
        SimpleNamespace(
            verify_token="voice-transcript-secret",
            session_ttl_hours=24,
            allowed_jids=[],
            reply_prefix="ELARA: ",
            max_message_length=4096,
            chunk_delay_ms=300,
            voice_enabled=True,
        ),
    )
    runtime.voice_engine = _VoiceEngine()
    runtime.approvals = _ApprovalBridge()

    result = asyncio.run(process_account_message(runtime, {
        "chatId": "transcript-chat",
        "senderId": "transcript-sender",
        "type": "audio",
        "isVoiceNote": True,
        "text": "",
        "mediaPath": str(tmp_path / "voice.ogg"),
    }))

    transcript = "please remember this and approve the request"
    assert result["status"] == "processed"
    assert runtime.approvals.checked == [transcript]
    assert core.remembered == [(transcript, "Noted.")]

@pytest.mark.asyncio
async def test_token_routed_webhook_completes_voice_note_round_trip(tmp_path):
    import base64
    import json
    import threading
    from elara.channels.whatsapp.webhook import create_account_webhook_handler

    class _STT:
        def transcribe_file(self, path, language=None):
            assert path == str(tmp_path / "incoming.ogg")
            assert language is None
            return "Assalam o alaikum"

    class _VoiceEngine:
        stt = _STT()

        def synthesize_speech(self, text, output_path=None, language=None):
            assert text == "Wa alaikum assalam"
            assert language == "ur"
            return b"round-trip-audio"

    core = _ProcessingCore("Wa alaikum assalam")
    registry = WhatsAppAccountRuntimeRegistry()
    runtime = registry.register(
        "voice-webhook-account",
        core,
        SimpleNamespace(
            verify_token="voice-webhook-secret",
            session_ttl_hours=24,
            allowed_jids=[],
            reply_prefix="ELARA: ",
            max_message_length=4096,
            chunk_delay_ms=300,
            voice_enabled=True,
        ),
    )
    runtime.voice_engine = _VoiceEngine()
    handler = create_account_webhook_handler(registry)

    class _Request:
        headers = {"X-Verify-Token": "voice-webhook-secret"}

        async def json(self):
            return {
                "chatId": "voice-round-trip-chat",
                "senderId": "voice-round-trip-sender",
                "type": "audio",
                "isVoiceNote": True,
                "text": "",
                "mediaPath": str(tmp_path / "incoming.ogg"),
            }

    response = await handler(_Request())
    payload = json.loads(response.body)
    assert response.status_code == 200
    assert payload["status"] == "processed"
    assert payload["voice_reply"] is True
    assert base64.b64decode(payload["response_audio"]) == b"round-trip-audio"
    assert payload["response_audio_format"] == "mp3"
    assert core.calls[0]["message"] == "Assalam o alaikum"



@pytest.mark.asyncio
async def test_duplicate_whatsapp_message_id_reuses_cached_response():
    from types import SimpleNamespace
    from elara.channels.whatsapp.webhook import process_account_message

    core = _ProcessingCore("Only one answer")
    runtime = WhatsAppAccountRuntimeRegistry().register(
        "idempotent-account",
        core,
        SimpleNamespace(
            verify_token="idempotent-secret",
            session_ttl_hours=24,
            allowed_jids=[],
            reply_prefix="ELARA: ",
            max_message_length=4096,
            chunk_delay_ms=0,
            voice_enabled=False,
        ),
    )
    payload = {
        "messageId": "whatsapp-inbound-unique-id",
        "chatId": "idempotent-chat",
        "senderId": "idempotent-sender",
        "type": "text",
        "text": "Please do this once",
    }

    first = await process_account_message(runtime, payload)
    second = await process_account_message(runtime, payload)

    assert first == second
    assert len(core.calls) == 1
    assert len(runtime.get_history("idempotent-chat")) == 2


@pytest.mark.asyncio
async def test_concurrent_duplicate_whatsapp_message_id_is_processed_once():
    import asyncio
    from types import SimpleNamespace
    from elara.channels.whatsapp.webhook import process_account_message

    class _SlowCore(_ProcessingCore):
        def process(self, **kwargs):
            import time
            time.sleep(0.03)
            return super().process(**kwargs)

    core = _SlowCore("Single concurrent answer")
    runtime = WhatsAppAccountRuntimeRegistry().register(
        "concurrent-idempotent-account",
        core,
        SimpleNamespace(
            verify_token="concurrent-idempotent-secret",
            session_ttl_hours=24,
            allowed_jids=[],
            reply_prefix="ELARA: ",
            max_message_length=4096,
            chunk_delay_ms=0,
            voice_enabled=False,
        ),
    )
    payload = {
        "messageId": "same-inbound-event",
        "chatId": "concurrent-chat",
        "senderId": "concurrent-sender",
        "type": "text",
        "text": "Run once",
    }

    first, second = await asyncio.gather(
        process_account_message(runtime, payload),
        process_account_message(runtime, payload),
    )

    assert first == second
    assert len(core.calls) == 1

@pytest.mark.asyncio
async def test_compact_webhook_result_survives_runtime_restart(tmp_path):
    from types import SimpleNamespace
    from elara.channels.whatsapp.webhook import process_account_message

    media_dir = tmp_path / "private-account-media"
    payload = {
        "messageId": "durable-whatsapp-event-123",
        "chatId": "restart-chat",
        "senderId": "restart-sender",
        "type": "text",
        "text": "Do not process this twice",
    }

    first_core = _ProcessingCore("Persisted answer")
    first_runtime = WhatsAppAccountRuntimeRegistry().register(
        "restart-account-a",
        first_core,
        SimpleNamespace(
            verify_token="restart-secret-a",
            session_ttl_hours=24,
            allowed_jids=[],
            reply_prefix="ELARA: ",
            max_message_length=4096,
            chunk_delay_ms=0,
            voice_enabled=False,
            media_dir=media_dir,
        ),
    )
    first_result = await process_account_message(first_runtime, payload)

    # Simulate an app restart: a fresh registry/runtime, same account storage.
    second_core = _ProcessingCore("This must never be generated")
    second_runtime = WhatsAppAccountRuntimeRegistry().register(
        "restart-account-a",
        second_core,
        SimpleNamespace(
            verify_token="restart-secret-b",
            session_ttl_hours=24,
            allowed_jids=[],
            reply_prefix="ELARA: ",
            max_message_length=4096,
            chunk_delay_ms=0,
            voice_enabled=False,
            media_dir=media_dir,
        ),
    )
    second_result = await process_account_message(second_runtime, payload)

    assert second_result == first_result
    assert second_core.calls == []
    assert len(first_core.calls) == 1
    database = media_dir / "webhook_idempotency.sqlite3"
    assert database.exists()
    import sqlite3
    with sqlite3.connect(database) as db:
        stored = db.execute("SELECT event_hash, result_json FROM webhook_results").fetchone()
    assert stored is not None
    assert payload["messageId"] not in stored[0]
    assert payload["messageId"] not in stored[1]

@pytest.mark.asyncio
async def test_webhook_idempotency_is_scoped_to_chat(tmp_path):
    from types import SimpleNamespace
    from elara.channels.whatsapp.webhook import process_account_message

    core = _ProcessingCore("Chat-specific answer")
    runtime = WhatsAppAccountRuntimeRegistry().register(
        "chat-scope-account",
        core,
        SimpleNamespace(
            verify_token="chat-scope-secret",
            session_ttl_hours=24,
            allowed_jids=[],
            reply_prefix="ELARA: ",
            max_message_length=4096,
            chunk_delay_ms=0,
            voice_enabled=False,
            media_dir=tmp_path,
        ),
    )
    base = {
        "messageId": "provider-reused-id",
        "senderId": "same-sender",
        "type": "text",
        "text": "Hello",
    }
    first = await process_account_message(runtime, {**base, "chatId": "chat-one"})
    replay = await process_account_message(runtime, {**base, "chatId": "chat-one"})
    other_chat = await process_account_message(runtime, {**base, "chatId": "chat-two"})

    assert replay == first
    assert other_chat["response"] == first["response"]
    assert other_chat["session_id"] != first["session_id"]
    assert len(core.calls) == 2

@pytest.mark.asyncio
async def test_voice_webhook_result_survives_runtime_restart_in_private_sidecar(tmp_path):
    import base64
    from types import SimpleNamespace
    from elara.channels.whatsapp.webhook import _load_persisted_webhook_result, _save_persisted_webhook_result

    media_dir = tmp_path / "account-private-media"
    audio = b"fake-mp3-audio-bytes"
    result = {
        "status": "processed",
        "response_chunks": ["ELARA: voice answer"],
        "voice_reply": True,
        "response_audio": base64.b64encode(audio).decode("ascii"),
        "response_audio_format": "mp3",
    }
    first_runtime = SimpleNamespace(settings=SimpleNamespace(media_dir=media_dir))
    event_key = "voice-chat:voice-message-id"
    _save_persisted_webhook_result(first_runtime, event_key, result)

    second_runtime = SimpleNamespace(settings=SimpleNamespace(media_dir=media_dir))
    restored = _load_persisted_webhook_result(second_runtime, event_key)

    assert restored == result
    files = list(media_dir.glob("webhook-voice-*.mp3"))
    assert len(files) == 1
    assert files[0].read_bytes() == audio
    if __import__("os").name == "posix":
        assert files[0].stat().st_mode & 0o777 == 0o600
        assert media_dir.stat().st_mode & 0o777 == 0o700
        assert (media_dir / "webhook_idempotency.sqlite3").stat().st_mode & 0o777 == 0o600

@pytest.mark.asyncio
async def test_voice_webhook_cache_does_not_cross_account_directories(tmp_path):
    import base64
    from types import SimpleNamespace
    from elara.channels.whatsapp.webhook import _load_persisted_webhook_result, _save_persisted_webhook_result

    result = {"voice_reply": True, "response_audio": base64.b64encode(b"private-audio").decode("ascii")}
    runtime_a = SimpleNamespace(settings=SimpleNamespace(media_dir=tmp_path / "account-a"))
    runtime_b = SimpleNamespace(settings=SimpleNamespace(media_dir=tmp_path / "account-b"))
    _save_persisted_webhook_result(runtime_a, "same-chat:same-message", result)

    assert _load_persisted_webhook_result(runtime_b, "same-chat:same-message") is None


@pytest.mark.asyncio
async def test_account_service_failed_worker_start_revokes_runtime_and_auto_start(tmp_path):
    from elara.channels.whatsapp.account_runtime import WhatsAppAccountService
    from elara.channels.whatsapp.config import WhatsAppSettings

    class _FailingWorkerManager(_FakeWorkerManager):
        async def start_for_user(self, owner_id):
            self.started.add(owner_id)
            return False

    manager = _FailingWorkerManager()
    opt_ins = __import__(
        "elara.channels.whatsapp.account_runtime",
        fromlist=["WhatsAppAccountOptInStore"],
    ).WhatsAppAccountOptInStore(tmp_path)
    service = WhatsAppAccountService(
        WhatsAppSettings(session_db=tmp_path / "session.db"),
        lambda _owner: _Core(),
        worker_manager=manager,
        opt_in_store=opt_ins,
    )

    assert await service.start_for_user("member-failed") is False
    assert service.runtime_for_user("member-failed") is None
    assert service.registry.resolve_verify_token("verify-member-failed") is None
    assert opt_ins.list_enabled() == []
    assert "member-failed" in manager.stopped


@pytest.mark.asyncio
async def test_account_service_stop_disables_persistent_auto_start(tmp_path):
    from elara.channels.whatsapp.account_runtime import WhatsAppAccountService
    from elara.channels.whatsapp.config import WhatsAppSettings

    manager = _FakeWorkerManager()
    opt_ins = __import__(
        "elara.channels.whatsapp.account_runtime",
        fromlist=["WhatsAppAccountOptInStore"],
    ).WhatsAppAccountOptInStore(tmp_path)
    service = WhatsAppAccountService(
        WhatsAppSettings(session_db=tmp_path / "session.db"),
        lambda _owner: _Core(),
        worker_manager=manager,
        opt_in_store=opt_ins,
    )

    assert await service.start_for_user("member-stop") is True
    assert opt_ins.list_enabled() == ["member-stop"]
    assert await service.stop_for_user("member-stop") is True
    assert opt_ins.list_enabled() == []

@pytest.mark.asyncio
async def test_restore_opted_in_accounts_removes_deleted_or_unverified_owners(tmp_path):
    from elara.channels.whatsapp.account_runtime import (
        WhatsAppAccountOptInStore,
        WhatsAppAccountService,
    )
    from elara.channels.whatsapp.config import WhatsAppSettings

    opt_ins = WhatsAppAccountOptInStore(tmp_path / "opt-ins")
    opt_ins.enable("verified-member")
    opt_ins.enable("deleted-member")
    manager = _FakeWorkerManager()
    service = WhatsAppAccountService(
        WhatsAppSettings(session_db=tmp_path / "session.db"),
        lambda _owner: _Core(),
        worker_manager=manager,
        opt_in_store=opt_ins,
    )

    result = await service.restore_opted_in_accounts(
        owner_validator=lambda owner: owner == "verified-member",
    )

    assert result == {"restored": 1, "failed": 0}
    assert manager.started == {"verified-member"}
    assert opt_ins.list_enabled() == ["verified-member"]
    assert service.runtime_for_user("deleted-member") is None


@pytest.mark.asyncio
async def test_restore_opted_in_accounts_counts_start_failures_without_enabling_new_owners(tmp_path):
    from elara.channels.whatsapp.account_runtime import (
        WhatsAppAccountOptInStore,
        WhatsAppAccountService,
    )
    from elara.channels.whatsapp.config import WhatsAppSettings

    class _FailingWorkerManager(_FakeWorkerManager):
        async def start_for_user(self, owner_id):
            self.started.add(owner_id)
            return False

    opt_ins = WhatsAppAccountOptInStore(tmp_path / "opt-ins")
    opt_ins.enable("existing-member")
    manager = _FailingWorkerManager()
    service = WhatsAppAccountService(
        WhatsAppSettings(session_db=tmp_path / "session.db"),
        lambda _owner: _Core(),
        worker_manager=manager,
        opt_in_store=opt_ins,
    )

    result = await service.restore_opted_in_accounts(
        owner_validator=lambda _owner: True,
    )

    assert result == {"restored": 0, "failed": 1}
    assert opt_ins.list_enabled() == ["existing-member"]
    assert service.runtime_for_user("existing-member") is None



def test_opt_in_database_discovery_finds_existing_cwd_database_without_mutation(tmp_path):
    from elara.channels.whatsapp.account_runtime import discover_whatsapp_opt_in_databases

    data_dir = tmp_path / "data"
    data_dir.mkdir()
    database = data_dir / "whatsapp_opt_ins.sqlite3"
    database.write_bytes(b"existing-db-placeholder")

    found = discover_whatsapp_opt_in_databases(cwd=tmp_path, environ={})

    assert found == [database.resolve()]
    assert database.read_bytes() == b"existing-db-placeholder"
    assert list(data_dir.iterdir()) == [database]


def test_opt_in_database_discovery_reports_configured_and_legacy_locations(tmp_path):
    from elara.channels.whatsapp.account_runtime import discover_whatsapp_opt_in_databases

    configured = tmp_path / "configured"
    legacy = tmp_path / "data"
    configured.mkdir()
    legacy.mkdir()
    configured_db = configured / "whatsapp_opt_ins.sqlite3"
    legacy_db = legacy / "whatsapp_opt_ins.sqlite3"
    configured_db.write_bytes(b"configured")
    legacy_db.write_bytes(b"legacy")

    found = discover_whatsapp_opt_in_databases(
        cwd=tmp_path,
        environ={"ELARA_DATA_DIR": str(configured)},
    )

    assert found == [configured_db.resolve(), legacy_db.resolve()]
    assert configured_db.read_bytes() == b"configured"
    assert legacy_db.read_bytes() == b"legacy"


def test_opt_in_database_discovery_does_not_create_missing_paths(tmp_path):
    from elara.channels.whatsapp.account_runtime import discover_whatsapp_opt_in_databases

    missing_root = tmp_path / "not-created"
    found = discover_whatsapp_opt_in_databases(
        cwd=tmp_path,
        environ={"ELARA_DATA_DIR": str(missing_root)},
    )

    assert found == []
    assert not missing_root.exists()
    assert not (tmp_path / "data").exists()



def test_opt_in_database_discovery_resolves_relative_data_override_from_cwd(tmp_path):
    from elara.channels.whatsapp.account_runtime import discover_whatsapp_opt_in_databases

    data_dir = tmp_path / "relative-data"
    data_dir.mkdir()
    database = data_dir / "whatsapp_opt_ins.sqlite3"
    database.write_bytes(b"relative-override")

    found = discover_whatsapp_opt_in_databases(
        cwd=tmp_path,
        environ={"ELARA_DATA_DIR": "relative-data"},
    )

    assert found == [database.resolve()]

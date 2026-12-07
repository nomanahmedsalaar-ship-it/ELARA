"""Tests for WhatsApp voice-note worker feedback."""

import pytest

from elara.channels.whatsapp.worker_main import _voice_error_message


def test_voice_transcription_failure_has_actionable_roman_urdu_reply():
    message = _voice_error_message("voice_transcription_failed")
    assert message
    assert "dobara" in message.lower()
    assert "text" in message.lower()


def test_empty_voice_transcription_has_clear_retry_guidance():
    message = _voice_error_message("empty_voice_transcription")
    assert message
    assert "wazeh" in message.lower()
    assert "dobara" in message.lower()


def test_unknown_error_does_not_expose_internal_details():
    assert _voice_error_message("provider_secret_or_stack_trace") is None



def test_voice_media_download_failure_has_retry_guidance():
    message = _voice_error_message("voice_media_download_failed")
    assert message
    assert "download" in message.lower()
    assert "dobara" in message.lower()
    assert "text" in message.lower()



def test_voice_note_is_converted_to_opus_ogg_before_sending(monkeypatch):
    import base64
    import os
    from pathlib import Path

    from elara.channels.whatsapp import worker_main

    sent = {}

    class Client:
        def send_audio(self, chat_id, path, ptt=False):
            sent["chat_id"] = chat_id
            sent["ptt"] = ptt
            sent["bytes"] = Path(path).read_bytes()
            sent["path"] = path

    def fake_run(command, **kwargs):
        assert "libopus" in command
        assert "-f" in command and command[command.index("-f") + 1] == "ogg"
        Path(command[-1]).write_bytes(b"valid-ogg-output")

    monkeypatch.setattr(worker_main.shutil, "which", lambda _: "/usr/bin/ffmpeg")
    monkeypatch.setattr(worker_main.subprocess, "run", fake_run)

    result = worker_main._send_voice_note(
        Client(), "chat@example.com", base64.b64encode(b"fake-mp3").decode()
    )

    assert result is True
    assert sent["chat_id"] == "chat@example.com"
    assert sent["ptt"] is True
    assert sent["bytes"] == b"valid-ogg-output"
    assert not os.path.exists(sent["path"])


def test_voice_note_does_not_send_mp3_when_ffmpeg_is_unavailable(monkeypatch):
    import base64
    import sys

    from elara.channels.whatsapp import worker_main

    class Client:
        def send_audio(self, *args, **kwargs):
            raise AssertionError("Unconverted MP3 must not be sent as a PTT note")

    monkeypatch.setattr(worker_main.shutil, "which", lambda _: None)
    monkeypatch.setitem(sys.modules, "imageio_ffmpeg", None)

    assert worker_main._send_voice_note(
        Client(), "chat@example.com", base64.b64encode(b"fake-mp3").decode()
    ) is False


def test_voice_note_rejects_invalid_base64_and_unsupported_format():
    from elara.channels.whatsapp.worker_main import _send_voice_note

    class Client:
        def send_audio(self, *args, **kwargs):
            raise AssertionError("Invalid audio must not be sent")

    assert _send_voice_note(Client(), "chat", "not base64!") is False
    assert _send_voice_note(Client(), "chat", "YWJj", "unknown/format") is False


def test_voice_note_rejects_oversized_audio_before_conversion(monkeypatch):
    import base64

    from elara.channels.whatsapp import worker_main

    class Client:
        def send_audio(self, *args, **kwargs):
            raise AssertionError("Oversized audio must not be sent")

    monkeypatch.setattr(
        worker_main.shutil, "which",
        lambda _: (_ for _ in ()).throw(AssertionError("FFmpeg must not run")),
    )
    oversized = base64.b64encode(
        b"x" * (worker_main.MAX_WHATSAPP_VOICE_REPLY_BYTES + 1)
    ).decode()
    assert worker_main._send_voice_note(Client(), "chat", oversized) is False

def test_inbound_voice_note_detection_supports_neonize_protobuf_field_names():
    from types import SimpleNamespace

    from elara.channels.whatsapp.worker_main import _is_voice_note_message

    assert _is_voice_note_message(SimpleNamespace(audioMessage=SimpleNamespace(ptt=True)))
    assert _is_voice_note_message(SimpleNamespace(AudioMessage=SimpleNamespace(PTT=True)))
    assert not _is_voice_note_message(SimpleNamespace(audioMessage=SimpleNamespace(ptt=False)))
    assert not _is_voice_note_message(SimpleNamespace())


def test_inbound_media_download_uses_neonize_download_any():
    from elara.channels.whatsapp.worker_main import _download_message_media

    message = object()
    calls = []

    class Client:
        def download_any(self, received):
            calls.append(received)
            return bytearray(b"voice-note-bytes")

    assert _download_message_media(Client(), message) == b"voice-note-bytes"
    assert calls == [message]


def test_inbound_voice_media_download_enforces_size_limit():
    import pytest
    from elara.channels.whatsapp.worker_main import (
        MAX_WHATSAPP_INBOUND_VOICE_BYTES,
        _download_message_media,
    )

    class Client:
        def download_any(self, _message):
            return b"x" * (MAX_WHATSAPP_INBOUND_VOICE_BYTES + 1)

    with pytest.raises(ValueError, match="size limit"):
        _download_message_media(
            Client(),
            object(),
            max_bytes=MAX_WHATSAPP_INBOUND_VOICE_BYTES,
        )


def test_inbound_media_download_rejects_missing_or_invalid_media():
    import pytest

    from elara.channels.whatsapp.worker_main import _download_message_media

    class MissingApi:
        pass

    class InvalidMedia:
        def download_any(self, _message):
            return None

    with pytest.raises(RuntimeError, match="download_any"):
        _download_message_media(MissingApi(), object())
    with pytest.raises(ValueError, match="invalid data"):
        _download_message_media(InvalidMedia(), object())

@pytest.mark.asyncio
async def test_on_message_downloads_and_forwards_inbound_ptt_voice_note(monkeypatch, tmp_path):
    from types import SimpleNamespace
    from pathlib import Path

    from elara.channels.whatsapp import worker_main

    message = SimpleNamespace(
        audioMessage=SimpleNamespace(ptt=True),
    )
    event = SimpleNamespace(
        Message=message,
        Info=SimpleNamespace(
            MessageSource=SimpleNamespace(
                Chat=SimpleNamespace(User="self", Server="s.whatsapp.net"),
                Sender=SimpleNamespace(User="self", Server="s.whatsapp.net"),
                IsFromMe=False,
            ),
            ID="incoming-voice-id",
        ),
    )
    forwarded = []

    class Client:
        def download_any(self, received):
            assert received is message
            return b"downloaded-voice-note"

        def send_chat_presence(self, chat_id, state):
            assert chat_id == "self@s.whatsapp.net"
            assert state == "typing"

    async def capture_payload(payload, client):
        forwarded.append((payload, client))

    monkeypatch.setenv("NEONIZE_MEDIA_DIR", str(tmp_path))
    monkeypatch.setattr(worker_main, "get_message_type", lambda _msg: "audio")
    monkeypatch.setattr(worker_main, "extract_text", lambda _msg: "")
    monkeypatch.setattr(worker_main, "forward_to_webhook", capture_payload)

    await worker_main.on_message(Client(), event)

    assert len(forwarded) == 1
    payload, _client = forwarded[0]
    assert payload["type"] == "audio"
    assert payload["isVoiceNote"] is True
    assert payload["chatId"] == "self@s.whatsapp.net"
    assert payload["senderId"] == "self@s.whatsapp.net"
    assert not Path(payload["mediaPath"]).exists()


@pytest.mark.asyncio
async def test_on_message_marks_voice_media_download_failure(monkeypatch, tmp_path):
    from types import SimpleNamespace

    from elara.channels.whatsapp import worker_main

    message = SimpleNamespace(AudioMessage=SimpleNamespace(PTT=True))
    event = SimpleNamespace(
        Message=message,
        Info=SimpleNamespace(
            MessageSource=SimpleNamespace(
                Chat=SimpleNamespace(User="self", Server="s.whatsapp.net"),
                Sender=SimpleNamespace(User="self", Server="s.whatsapp.net"),
                IsFromMe=False,
            ),
            ID="incoming-voice-failed",
        ),
    )
    forwarded = []

    class Client:
        def download_any(self, _message):
            raise RuntimeError("media unavailable")

        def send_chat_presence(self, *_args, **_kwargs):
            pass

    async def capture_payload(payload, _client):
        forwarded.append(payload)

    monkeypatch.setenv("NEONIZE_MEDIA_DIR", str(tmp_path))
    monkeypatch.setattr(worker_main, "get_message_type", lambda _msg: "audio")
    monkeypatch.setattr(worker_main, "extract_text", lambda _msg: "")
    monkeypatch.setattr(worker_main, "forward_to_webhook", capture_payload)

    await worker_main.on_message(Client(), event)

    assert len(forwarded) == 1
    assert forwarded[0]["isVoiceNote"] is True
    assert forwarded[0]["mediaDownloadError"] is True
    assert "mediaPath" not in forwarded[0]



@pytest.mark.asyncio
async def test_forward_to_webhook_sends_voice_reply_without_duplicate_text(monkeypatch):
    import sys
    from types import SimpleNamespace

    from elara.channels.whatsapp import worker_main

    class Response:
        status = 200

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        async def json(self):
            return {
                "status": "processed",
                "voice_reply": True,
                "response_audio": "encoded-audio",
                "response_audio_format": "mp3",
                "response": "Hello there",
                "response_chunks": ["Hello", "there"],
            }

    class Session:
        def __init__(self, **_kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        def post(self, *_args, **_kwargs):
            return Response()

    fake_aiohttp = SimpleNamespace(
        ClientTimeout=lambda **_kwargs: object(),
        ClientSession=Session,
    )
    monkeypatch.setitem(sys.modules, "aiohttp", fake_aiohttp)
    sent_voice = []
    sent_text = []
    monkeypatch.setattr(
        worker_main, "_send_voice_note",
        lambda client, chat, audio, fmt: sent_voice.append((chat, audio, fmt)) or True,
    )

    class Client:
        def send_message(self, chat_id, message):
            sent_text.append((chat_id, message))

    await worker_main.forward_to_webhook({"chatId": "self@s.whatsapp.net"}, Client())

    assert sent_voice == [("self@s.whatsapp.net", "encoded-audio", "mp3")]
    assert sent_text == []


@pytest.mark.asyncio
async def test_forward_to_webhook_falls_back_to_all_text_chunks_when_voice_send_fails(monkeypatch):
    import sys
    from types import SimpleNamespace

    from elara.channels.whatsapp import worker_main

    class Response:
        status = 200

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        async def json(self):
            return {
                "status": "processed",
                "voice_reply": True,
                "response_audio": "encoded-audio",
                "response": "First second",
                "response_chunks": ["First", "second"],
                "chunk_delay_ms": 0,
            }

    class Session:
        def __init__(self, **_kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        def post(self, *_args, **_kwargs):
            return Response()

    fake_aiohttp = SimpleNamespace(
        ClientTimeout=lambda **_kwargs: object(),
        ClientSession=Session,
    )
    monkeypatch.setitem(sys.modules, "aiohttp", fake_aiohttp)
    monkeypatch.setattr(worker_main, "_send_voice_note", lambda *_args: False)
    sent_text = []

    class Client:
        def send_message(self, chat_id, message):
            sent_text.append((chat_id, message))

    await worker_main.forward_to_webhook({"chatId": "self@s.whatsapp.net"}, Client())

    assert sent_text == [
        ("self@s.whatsapp.net", "First"),
        ("self@s.whatsapp.net", "second"),
    ]



@pytest.mark.asyncio
async def test_forward_to_webhook_retry_skips_chunks_already_sent(monkeypatch, tmp_path):
    import sys
    from types import SimpleNamespace
    from elara.channels.whatsapp import worker_main

    class Response:
        status = 200
        async def __aenter__(self):
            return self
        async def __aexit__(self, *_args):
            return False
        async def json(self):
            return {
                "status": "processed",
                "response": "First second third",
                "response_chunks": ["First", "second", "third"],
                "chunk_delay_ms": 0,
            }

    class Session:
        def __init__(self, **_kwargs):
            pass
        async def __aenter__(self):
            return self
        async def __aexit__(self, *_args):
            return False
        def post(self, *_args, **_kwargs):
            return Response()

    monkeypatch.setitem(sys.modules, "aiohttp", SimpleNamespace(
        ClientTimeout=lambda **_kwargs: object(),
        ClientSession=Session,
    ))
    payload = {"chatId": "delivery-chat", "messageId": "delivery-event-001"}
    monkeypatch.setenv("NEONIZE_MEDIA_DIR", str(tmp_path))
    key = worker_main._delivery_key(payload)
    worker_main._delivery_progress.pop(key, None)

    class Client:
        def __init__(self):
            self.sent = []
            self.fail_once = True
        def send_message(self, chat_id, message):
            if message == "second" and self.fail_once:
                self.fail_once = False
                raise RuntimeError("temporary send failure")
            self.sent.append(message)
            return SimpleNamespace(id=f"sent-{len(self.sent)}")

    client = Client()
    await worker_main.forward_to_webhook(payload, client)
    assert client.sent == ["First"]

    await worker_main.forward_to_webhook(payload, client)
    # The failed call has an ambiguous outcome; don't risk a duplicate send.
    # The later unsent chunk can still proceed on retry.
    assert client.sent == ["First", "third"]
    assert worker_main._delivery_indices(key) == {0, 2, -3}
    worker_main._delivery_progress.pop(key, None)



def test_delivery_progress_survives_worker_memory_restart(monkeypatch, tmp_path):
    import sqlite3

    from elara.channels.whatsapp import worker_main

    monkeypatch.setenv("NEONIZE_MEDIA_DIR", str(tmp_path))
    key = "private-chat-jid:private-message-id"
    worker_main._delivery_progress.clear()
    worker_main._mark_delivery_index(key, 0)
    worker_main._mark_delivery_index(key, 2)

    # Simulate a worker restart: all process-local state is lost.
    worker_main._delivery_progress.clear()
    assert worker_main._delivery_indices(key) == {0, 2}

    db_path = tmp_path / "delivery_progress.sqlite3"
    with sqlite3.connect(db_path) as connection:
        stored = connection.execute(
            "SELECT event_hash, delivered_indices FROM whatsapp_delivery_progress"
        ).fetchall()
    assert len(stored) == 1
    assert key not in stored[0][0]
    assert "private-chat-jid" not in stored[0][0]
    assert stored[0][1] == "[0, 2]"


def test_delivery_progress_database_expires_old_records(monkeypatch, tmp_path):
    import sqlite3
    import time

    from elara.channels.whatsapp import worker_main

    monkeypatch.setenv("NEONIZE_MEDIA_DIR", str(tmp_path))
    key = "chat:old-event"
    worker_main._delivery_progress.clear()
    worker_main._mark_delivery_index(key, 1)

    with sqlite3.connect(tmp_path / "delivery_progress.sqlite3") as connection:
        connection.execute(
            "UPDATE whatsapp_delivery_progress SET updated_at = ?",
            (time.time() - worker_main._DELIVERY_PROGRESS_TTL_SECONDS - 1,),
        )

    worker_main._delivery_progress.clear()
    assert worker_main._delivery_indices(key) == set()
    with sqlite3.connect(tmp_path / "delivery_progress.sqlite3") as connection:
        count = connection.execute(
            "SELECT COUNT(*) FROM whatsapp_delivery_progress"
        ).fetchone()[0]
    assert count == 0


def test_delivery_progress_uses_memory_fallback_when_database_unavailable(monkeypatch):
    from elara.channels.whatsapp import worker_main

    worker_main._delivery_progress.clear()

    def unavailable():
        raise OSError("disk unavailable")

    monkeypatch.setattr(worker_main, "_open_delivery_db", unavailable)
    key = "chat:temporary-event"
    worker_main._mark_delivery_index(key, 3)
    assert worker_main._delivery_indices(key) == {3}



@pytest.mark.asyncio
async def test_ambiguous_whatsapp_send_is_not_repeated(monkeypatch, tmp_path):
    import sys
    from types import SimpleNamespace
    from elara.channels.whatsapp import worker_main

    class Response:
        status = 200
        async def __aenter__(self):
            return self
        async def __aexit__(self, *_args):
            return False
        async def json(self):
            return {
                "status": "processed",
                "response": "One reply",
                "response_chunks": ["One reply"],
                "chunk_delay_ms": 0,
            }

    class Session:
        def __init__(self, **_kwargs):
            pass
        async def __aenter__(self):
            return self
        async def __aexit__(self, *_args):
            return False
        def post(self, *_args, **_kwargs):
            return Response()

    monkeypatch.setitem(sys.modules, "aiohttp", SimpleNamespace(
        ClientTimeout=lambda **_kwargs: object(),
        ClientSession=Session,
    ))
    monkeypatch.setenv("NEONIZE_MEDIA_DIR", str(tmp_path))
    payload = {"chatId": "uncertain-chat", "messageId": "uncertain-event"}
    key = worker_main._delivery_key(payload)
    worker_main._delivery_progress.pop(key, None)

    class Client:
        def __init__(self):
            self.accepted = []
        def send_message(self, chat_id, message):
            self.accepted.append(message)  # Simulate WhatsApp accepting it.
            raise RuntimeError("acknowledgement lost after acceptance")

    client = Client()
    await worker_main.forward_to_webhook(payload, client)
    await worker_main.forward_to_webhook(payload, client)

    assert client.accepted == ["One reply"]
    assert worker_main._delivery_indices(key) == {-2}
    worker_main._delivery_progress.pop(key, None)

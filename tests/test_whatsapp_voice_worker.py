"""Tests for WhatsApp voice-note worker feedback."""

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

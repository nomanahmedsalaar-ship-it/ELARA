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

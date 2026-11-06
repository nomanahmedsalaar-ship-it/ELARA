"""Tests for VoiceEngine components."""

from __future__ import annotations

import pytest

from elara.voice.stt import NullSTT, VoskSTT
from elara.voice.tts import NullTTS, EdgeTTS, PiperTTS
from elara.voice.wakeword import NullWakeWord, VoskWakeWord
from elara.voice.session import VoiceSession, SessionState, VoiceTurn
from elara.voice.engine import VoiceEngine, VoiceConfig


class TestNullSTT:
    """Tests for NullSTT provider."""

    def test_listen_returns_empty(self):
        stt = NullSTT()
        result = list(stt.listen("en"))
        assert result == []

    def test_transcribe_file_returns_empty(self):
        stt = NullSTT()
        assert stt.transcribe_file("nonexistent.wav") == ""

    def test_is_available_returns_true(self):
        stt = NullSTT()
        assert stt.is_available() is True


class TestNullTTS:
    """Tests for NullTTS provider."""

    def test_synthesize_returns_empty(self):
        tts = NullTTS()
        assert tts.synthesize("hello") == b""

    def test_synthesize_to_file_creates_empty(self, tmp_path):
        tts = NullTTS()
        output = tmp_path / "test.wav"
        assert tts.synthesize_to_file("hello", output) is True
        assert output.read_bytes() == b""

    def test_is_available_returns_true(self):
        tts = NullTTS()
        assert tts.is_available() is True

    def test_sample_rate_returns_default(self):
        tts = NullTTS()
        assert tts.sample_rate == 16000


class TestNullWakeWord:
    """Tests for NullWakeWord detector."""

    def test_start_returns_false(self):
        ww = NullWakeWord()
        assert ww.start(lambda x: None) is False

    def test_stop_no_error(self):
        ww = NullWakeWord()
        ww.stop()  # Should not raise

    def test_is_listening_returns_false(self):
        ww = NullWakeWord()
        assert ww.is_listening() is False

    def test_is_available_returns_true(self):
        ww = NullWakeWord()
        assert ww.is_available() is True


class TestVoiceSession:
    """Tests for VoiceSession."""

    def test_session_creation(self):
        session = VoiceSession()
        assert session.session_id is not None
        assert session.state == SessionState.IDLE
        assert session.turns == []
        assert session.turn_count == 0

    def test_add_user_turn(self):
        session = VoiceSession()
        turn = session.add_turn("user", "hello")
        assert turn.speaker == "user"
        assert turn.text == "hello"
        assert len(session.turns) == 1

    def test_add_assistant_turn(self):
        session = VoiceSession()
        turn = session.add_turn("assistant", "hi there")
        assert turn.speaker == "assistant"
        assert turn.text == "hi there"
        assert len(session.turns) == 1

    def test_state_change_callback(self):
        session = VoiceSession()
        states = []

        def on_change(old, new):
            states.append((old, new))

        session.on_state_change = on_change
        session.set_state(SessionState.LISTENING)
        assert session.state == SessionState.LISTENING
        assert len(states) == 1
        assert states[0] == (SessionState.IDLE, SessionState.LISTENING)

    def test_get_context(self):
        session = VoiceSession()
        session.add_turn("user", "hello")
        session.add_turn("assistant", "hi")
        session.add_turn("user", "how are you")
        context = session.get_context()
        assert "User: hello" in context
        assert "Assistant: hi" in context
        assert "User: how are you" in context

    def test_max_turns_enforced(self):
        session = VoiceSession(max_turns=3)
        session.add_turn("user", "1")
        session.add_turn("assistant", "a")
        session.add_turn("user", "2")
        session.add_turn("assistant", "b")
        session.add_turn("user", "3")
        assert len(session.turns) == 3

    def test_clear_resets_session(self):
        session = VoiceSession()
        session.add_turn("user", "hello")
        session.set_state(SessionState.LISTENING)
        session.clear()
        assert session.turns == []
        assert session.state == SessionState.IDLE

    def test_end_session(self):
        session = VoiceSession()
        session.end()
        assert session.state == SessionState.ENDED


class TestVoiceEngine:
    """Tests for VoiceEngine."""

    def test_default_config(self):
        config = VoiceConfig()
        engine = VoiceEngine(config)
        assert engine.config.stt_provider == "vosk"
        assert engine.config.tts_provider == "edge"

    def test_starts_with_null_providers(self):
        """With no models installed, defaults to Null providers."""
        config = VoiceConfig(stt_provider="null", tts_provider="null", wakeword_enabled=False)
        engine = VoiceEngine(config)

        assert isinstance(engine.stt, NullSTT)
        assert isinstance(engine.tts, NullTTS)
        assert isinstance(engine.wakeword, NullWakeWord)

    def test_session_management(self):
        config = VoiceConfig(stt_provider="null", tts_provider="null", wakeword_enabled=False)
        engine = VoiceEngine(config)

        session = engine.start_session()
        assert session is engine.current_session
        assert session.state == SessionState.IDLE

        engine.end_session()
        assert engine.current_session is None

    def test_transcribe_audio_with_null(self):
        config = VoiceConfig(stt_provider="null")
        engine = VoiceEngine(config)
        result = engine.transcribe_audio("nonexistent.wav")
        assert result == ""

    def test_synthesize_speech_with_null(self):
        config = VoiceConfig(tts_provider="null")
        engine = VoiceEngine(config)
        audio = engine.synthesize_speech("hello")
        assert audio == b""

    def test_synthesize_to_file_with_null(self, tmp_path):
        config = VoiceConfig(tts_provider="null")
        engine = VoiceEngine(config)
        output = tmp_path / "test.wav"
        result = engine.synthesize_speech("hello", output)
        assert result is True
        assert output.exists()
        assert output.read_bytes() == b""

    def test_availability_checks(self):
        config = VoiceConfig(stt_provider="null", tts_provider="null", wakeword_enabled=False)
        engine = VoiceEngine(config)

        assert engine.is_stt_available() is True  # NullSTT is always available
        assert engine.is_tts_available() is True
        assert engine.is_wakeword_available() is True


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

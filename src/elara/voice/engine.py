"""VoiceEngine — Main orchestration class for voice capabilities.

This module provides the VoiceEngine for ELARA's voice capabilities:
- STT (Speech-to-Text) via Vosk (offline, free)
- TTS (Text-to-Speech) via edge-tts (free, online) or Piper (offline, free)
- Wake-word detection via Vosk-based (offline, free)
- Voice session management for conversational flows

All providers follow the free-first principle: local/offline models preferred,
no paid services without explicit approval.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from elara.voice.session import VoiceSession, SessionState
from elara.voice.stt import STTProvider, VoskSTT, NullSTT, FasterWhisperSTT
from elara.voice.tts import TTSProvider, EdgeTTS, PiperTTS, NullTTS
from elara.voice.wakeword import WakeWordDetector, VoskWakeWord, NullWakeWord

logger = logging.getLogger("elara.voice.engine")


@dataclass
class VoiceConfig:
    """Configuration for VoiceEngine."""

    # STT settings
    stt_provider: str = "vosk"  # "vosk", "faster-whisper", or "null"
    stt_language: str = "en"
    stt_model_dir: str | None = None
    stt_model_size: str = "small"  # "tiny", "base", "small", "medium", "large" for faster-whisper

    # TTS settings
    tts_provider: str = "edge"  # "edge", "piper", "coqui", "openai", or "null"
    tts_voice: str | None = None
    tts_language: str = "en"
    tts_model_dir: str | None = None

    # Wake-word settings
    wakeword_enabled: bool = True
    wakeword_language: str = "en"
    wakeword_model_dir: str | None = None
    wakeword_threshold: float = 0.5

    # Session settings
    session_language: str = "en"
    max_session_turns: int = 50


class VoiceEngine:
    """Main engine for voice capabilities.

    Integrates STT, TTS, wake-word detection, and voice sessions.
    All providers follow the free-first principle.
    """

    def __init__(self, config: VoiceConfig | None = None) -> None:
        """Initialize VoiceEngine.

        Args:
            config: Voice configuration
        """
        self.config = config or VoiceConfig()
        self.stt: STTProvider = self._create_stt()
        self.tts: TTSProvider = self._create_tts()
        self.wakeword: WakeWordDetector = self._create_wakeword()
        self.current_session: Optional[VoiceSession] = None

    def _create_stt(self) -> STTProvider:
        """Create STT provider based on config."""
        if self.config.stt_provider == "vosk":
            return VoskSTT(
                model_dir=self.config.stt_model_dir,
                language=self.config.stt_language,
            )
        elif self.config.stt_provider == "faster-whisper":
            return FasterWhisperSTT(
                model_size=self.config.stt_model_size,
                model_dir=self.config.stt_model_dir,
                language=self.config.stt_language,
            )
        return NullSTT()

    def _create_tts(self) -> TTSProvider:
        """Create TTS provider based on config."""
        if self.config.tts_provider == "edge":
            return EdgeTTS(voice=self.config.tts_voice)
        elif self.config.tts_provider == "piper":
            return PiperTTS(
                voice_name=self.config.tts_voice,
                model_dir=self.config.tts_model_dir,
            )
        return NullTTS()

    def _create_wakeword(self) -> WakeWordDetector:
        """Create wake-word detector based on config."""
        if self.config.wakeword_enabled:
            return VoskWakeWord(
                model_dir=self.config.wakeword_model_dir,
                language=self.config.wakeword_language,
                threshold=self.config.wakeword_threshold,
            )
        return NullWakeWord()

    def start_session(self, session_id: str | None = None) -> VoiceSession:
        """Start a new voice session.

        Args:
            session_id: Optional session ID

        Returns:
            The new VoiceSession
        """
        self.current_session = VoiceSession(
            session_id=session_id or "",
            language=self.config.session_language,
            max_turns=self.config.max_session_turns,
        )
        self.current_session.set_state(SessionState.IDLE)
        logger.info(f"Started voice session: {self.current_session.session_id}")
        return self.current_session

    def end_session(self) -> None:
        """End the current voice session."""
        if self.current_session:
            self.current_session.end()
            logger.info(f"Ended voice session: {self.current_session.session_id}")
            self.current_session = None

    def transcribe_audio(self, audio_path: str | Path, language: str | None = None) -> str:
        """Transcribe an audio file.

        Args:
            audio_path: Path to audio file
            language: Optional language override

        Returns:
            Transcribed text
        """
        lang = language or self.config.stt_language
        return self.stt.transcribe_file(audio_path, lang)

    def synthesize_speech(
        self,
        text: str,
        output_path: str | Path | None = None,
        language: str | None = None,
    ) -> bytes | bool:
        """Synthesize text to speech.

        Args:
            text: Text to synthesize
            output_path: Optional path to save audio file
            language: Optional language override

        Returns:
            Audio bytes if output_path is None, else True/False
        """
        lang = language or self.config.tts_language

        if output_path:
            return self.tts.synthesize_to_file(text, output_path, lang)
        return self.tts.synthesize(text, lang)

    def start_wakeword_detection(self, callback: Callable[[str], None]) -> bool:
        """Start wake-word detection.

        Args:
            callback: Function called when wake word is detected

        Returns:
            True if started successfully
        """
        return self.wakeword.start(callback)

    def stop_wakeword_detection(self) -> None:
        """Stop wake-word detection."""
        self.wakeword.stop()

    def push_audio_for_wakeword(self, audio_data: bytes) -> Optional[str]:
        """Push audio data for wake-word detection.

        Args:
            audio_data: Raw 16-bit PCM audio

        Returns:
            Detected wake word if triggered
        """
        if hasattr(self.wakeword, "push_audio"):
            return self.wakeword.push_audio(audio_data)
        return None

    def push_audio_for_stt(self, audio_data: bytes) -> Optional[str]:
        """Push audio data for streaming STT.

        Args:
            audio_data: Raw 16-bit PCM audio

        Returns:
            Partial transcription if available
        """
        if hasattr(self.stt, "push_audio"):
            return self.stt.push_audio(audio_data)
        return None

    def is_stt_available(self) -> bool:
        """Check if STT is available."""
        return self.stt.is_available()

    def is_tts_available(self) -> bool:
        """Check if TTS is available."""
        return self.tts.is_available()

    def is_wakeword_available(self) -> bool:
        """Check if wake-word detection is available."""
        return self.wakeword.is_available()

    def get_session_context(self) -> str:
        """Get current session conversation context."""
        if self.current_session:
            return self.current_session.get_context()
        return ""

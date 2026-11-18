"""VoiceEngine — Free-first STT/TTS, wake-word, voice sessions.

This module provides the VoiceEngine for ELARA's voice capabilities:
- STT (Speech-to-Text) via Vosk (offline, free)
- TTS (Text-to-Speech) via edge-tts (free, online) or Piper (offline, free)
- Wake-word detection via Porcupine (free tier) or custom Vosk-based
- Voice session management for conversational flows

All providers follow the free-first principle: local/offline models preferred,
no paid services without explicit approval.
"""

from __future__ import annotations

from elara.voice.engine import VoiceEngine
from elara.voice.session import VoiceSession
from elara.voice.stt import STTProvider, VoskSTT, NullSTT, FasterWhisperSTT
from elara.voice.tts import TTSProvider, EdgeTTS, PiperTTS, NullTTS
from elara.voice.wakeword import WakeWordDetector, VoskWakeWord, NullWakeWord

__all__ = [
    "VoiceEngine",
    "VoiceSession",
    "STTProvider",
    "VoskSTT",
    "NullSTT",
    "TTSProvider",
    "EdgeTTS",
    "PiperTTS",
    "NullTTS",
    "WakeWordDetector",
    "VoskWakeWord",
    "NullWakeWord",
]
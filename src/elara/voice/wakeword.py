"""Wake-word detection for VoiceEngine.

Free-first implementations:
- VoskWakeWord: Uses Vosk for wake-word detection (offline, free)
- NullWakeWord: Zero-network sink for testing/fallback
"""

from __future__ import annotations

import logging
import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

logger = logging.getLogger("elara.voice.wakeword")


# ---------------------------------------------------------------------------
# Provider interface
# ---------------------------------------------------------------------------


class WakeWordDetector(ABC):
    """Abstract base class for wake-word detectors."""

    @abstractmethod
    def start(self, callback: Callable[[str], None]) -> bool:
        """Start listening for wake word.

        Args:
            callback: Function called with detected wake word when triggered

        Returns:
            True if started successfully, False otherwise.
        """
        raise NotImplementedError

    @abstractmethod
    def stop(self) -> None:
        """Stop listening for wake word."""
        raise NotImplementedError

    @abstractmethod
    def is_listening(self) -> bool:
        """Check if currently listening."""
        raise NotImplementedError

    @abstractmethod
    def is_available(self) -> bool:
        """Check if the detector is available."""
        raise NotImplementedError


# ---------------------------------------------------------------------------
# NullWakeWord - zero-network fallback
# ---------------------------------------------------------------------------


class NullWakeWord(WakeWordDetector):
    """Free, zero-network wake-word sink used when no real detector is configured."""

    def start(self, callback: Callable[[str], None]) -> bool:
        return False

    def stop(self) -> None:
        pass

    def is_listening(self) -> bool:
        return False

    def is_available(self) -> bool:
        return True


# ---------------------------------------------------------------------------
# VoskWakeWord - offline wake-word using Vosk
# ---------------------------------------------------------------------------


@dataclass
class WakeWordConfig:
    """Configuration for a wake word."""

    word: str
    threshold: float = 0.5
    language: str = "en"


class VoskWakeWord(WakeWordDetector):
    """Wake-word detection using Vosk (offline, free).

    Uses a Vosk model with a grammar/keyword list for efficient wake-word detection.
    More lightweight than full STT since we only listen for specific phrases.
    """

    DEFAULT_MODEL_DIR = Path.home() / ".elara" / "models" / "vosk"
    DEFAULT_WAKE_WORDS = {
        "en": ["hey elara", "hello elara", "elara"],
        "ur": ["elo elara", "suno elara", "elara"],
    }

    def __init__(
        self,
        model_dir: str | Path | None = None,
        language: str = "en",
        wake_words: list[str] | None = None,
        threshold: float = 0.5,
        sample_rate: int = 16000,
    ) -> None:
        """Initialize Vosk wake-word detector.

        Args:
            model_dir: Directory containing Vosk model.
            language: Language code.
            wake_words: List of wake words/phrases to detect.
            threshold: Detection confidence threshold (0-1).
            sample_rate: Audio sample rate.
        """
        self.model_dir = Path(model_dir) if model_dir else self.DEFAULT_MODEL_DIR
        self.language = language
        self.wake_words = wake_words or self.DEFAULT_WAKE_WORDS.get(language, ["elara"])
        self.threshold = threshold
        self.sample_rate = sample_rate

        self._model = None
        self._recognizer = None
        self._listening = False
        self._callback: Callable[[str], None] | None = None
        self._audio_thread: threading.Thread | None = None
        self._audio_queue: list[bytes] = []

    def _ensure_model_loaded(self) -> bool:
        """Load the Vosk model if not already loaded."""
        if self._model is not None:
            return True

        try:
            from vosk import Model, KaldiRecognizer
        except ImportError:
            logger.error("vosk not installed. Install with: pip install vosk")
            return False

        # Use small English model for wake-word (faster)
        model_name = "vosk-model-small-en-us-0.15" if self.language == "en" else "vosk-model-ur-0.22"
        model_path = self.model_dir / model_name

        if not model_path.exists():
            logger.error(f"Vosk model not found at {model_path}")
            return False

        try:
            self._model = Model(str(model_path))
            # Create recognizer with grammar for wake words
            grammar = '["' + '", "'.join(self.wake_words) + '", "[unk]"]'
            self._recognizer = KaldiRecognizer(self._model, self.sample_rate, grammar)
            logger.info(f"Loaded Vosk wake-word model: {model_name} with words: {self.wake_words}")
            return True
        except Exception as e:
            logger.error(f"Failed to load Vosk wake-word model: {e}")
            return False

    def start(self, callback: Callable[[str], None]) -> bool:
        """Start listening for wake word."""
        if self._listening:
            return True

        if not self._ensure_model_loaded():
            return False

        self._callback = callback
        self._listening = True
        self._audio_queue = []

        # In a real implementation, this would start a PyAudio stream
        # For now, we just mark as listening - audio would be pushed via push_audio()
        logger.info("Wake-word detection started")
        return True

    def stop(self) -> None:
        """Stop listening for wake word."""
        self._listening = False
        self._callback = None
        self._audio_queue = []
        logger.info("Wake-word detection stopped")

    def is_listening(self) -> bool:
        return self._listening

    def is_available(self) -> bool:
        """Check if Vosk is installed and model exists."""
        try:
            from vosk import Model
        except ImportError:
            return False

        model_name = "vosk-model-small-en-us-0.15" if self.language == "en" else "vosk-model-ur-0.22"
        model_path = self.model_dir / model_name
        return model_path.exists()

    def push_audio(self, audio_data: bytes) -> Optional[str]:
        """Push audio data for wake-word detection.

        Args:
            audio_data: Raw 16-bit PCM audio at sample_rate

        Returns:
            Detected wake word if triggered, None otherwise.
        """
        if not self._listening or not self._recognizer or not self._callback:
            return None

        if self._recognizer.AcceptWaveform(audio_data):
            import json
            result = json.loads(self._recognizer.Result())
            text = result.get("text", "").lower()

            for wake_word in self.wake_words:
                if wake_word in text:
                    logger.info(f"Wake word detected: {wake_word}")
                    if self._callback:
                        self._callback(wake_word)
                    return wake_word

        return None
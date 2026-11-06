"""STT (Speech-to-Text) providers for VoiceEngine.

Free-first implementations:
- VoskSTT: Offline, local STT using Vosk models (preferred)
- NullSTT: Zero-network sink for testing/fallback
"""

from __future__ import annotations

import logging
import os
import queue
import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Generator, Optional

logger = logging.getLogger("elara.voice.stt")


# ---------------------------------------------------------------------------
# Provider interface
# ---------------------------------------------------------------------------


class STTProvider(ABC):
    """Abstract base class for STT providers."""

    @abstractmethod
    def listen(self, language: str = "en") -> Generator[str, None, None]:
        """Stream transcribed text segments.

        Args:
            language: Language code (e.g., 'en', 'ur' for Roman Urdu)

        Yields:
            Transcribed text segments as they become available.
        """
        raise NotImplementedError

    @abstractmethod
    def transcribe_file(self, audio_path: str | Path, language: str = "en") -> str:
        """Transcribe a complete audio file.

        Args:
            audio_path: Path to audio file (WAV, 16kHz mono preferred)
            language: Language code

        Returns:
            Full transcription text.
        """
        raise NotImplementedError

    @abstractmethod
    def is_available(self) -> bool:
        """Check if the provider is available (models loaded, etc.)."""
        raise NotImplementedError


# ---------------------------------------------------------------------------
# NullSTT - zero-network fallback
# ---------------------------------------------------------------------------


class NullSTT(STTProvider):
    """Free, zero-network STT sink used when no real provider is configured.

    Used by tests and by the default installer profile; the UI layer (browser
    Web Speech API) provides actual transcription when no backend STT is
    available.
    """

    def listen(self, language: str = "en") -> Generator[str, None, None]:
        yield from ()

    def transcribe_file(self, audio_path: str | Path, language: str = "en") -> str:
        return ""

    def is_available(self) -> bool:
        return True


# ---------------------------------------------------------------------------
# VoskSTT - offline local STT
# ---------------------------------------------------------------------------


@dataclass
class VoskModelInfo:
    """Information about a loaded Vosk model."""

    path: Path
    language: str
    sample_rate: int = 16000


class VoskSTT(STTProvider):
    """Offline STT using Vosk (https://alphacephei.com/vosk/).

    Supports multiple languages via separate model directories.
    Models must be downloaded separately and placed in the model directory.

    Free, open-source, runs entirely offline on CPU.
    """

    DEFAULT_MODEL_DIR = Path.home() / ".elara" / "models" / "vosk"
    SUPPORTED_LANGUAGES = {
        "en": "vosk-model-en-us-0.22",
        "en-small": "vosk-model-small-en-us-0.15",
        "ur": "vosk-model-ur-0.22",  # Urdu (may need adaptation for Roman Urdu)
        "multi": "vosk-model-multi-0.22",  # Multilingual
    }

    def __init__(
        self,
        model_dir: str | Path | None = None,
        language: str = "en",
        sample_rate: int = 16000,
        chunk_size: int = 4000,
    ) -> None:
        """Initialize Vosk STT.

        Args:
            model_dir: Directory containing Vosk model(s). Defaults to ~/.elara/models/vosk
            language: Language code (must have corresponding model)
            sample_rate: Audio sample rate (Vosk models typically 16000)
            chunk_size: Audio chunk size for streaming
        """
        self.model_dir = Path(model_dir) if model_dir else self.DEFAULT_MODEL_DIR
        self.language = language
        self.sample_rate = sample_rate
        self.chunk_size = chunk_size
        self._model = None
        self._recognizer = None
        self._audio_queue: queue.Queue[bytes] = queue.Queue()
        self._listening = False
        self._listen_thread: threading.Thread | None = None

    def _ensure_model_loaded(self) -> bool:
        """Load the Vosk model if not already loaded."""
        if self._model is not None:
            return True

        try:
            from vosk import Model, KaldiRecognizer
        except ImportError:
            logger.error("vosk not installed. Install with: pip install vosk")
            return False

        model_name = self.SUPPORTED_LANGUAGES.get(self.language)
        if not model_name:
            logger.error(f"No Vosk model configured for language: {self.language}")
            return False

        model_path = self.model_dir / model_name
        if not model_path.exists():
            logger.error(f"Vosk model not found at {model_path}. Download from https://alphacephei.com/vosk/models")
            return False

        try:
            self._model = Model(str(model_path))
            self._recognizer = KaldiRecognizer(self._model, self.sample_rate)
            self._recognizer.SetWords(True)
            logger.info(f"Loaded Vosk model: {model_name} for language: {self.language}")
            return True
        except Exception as e:
            logger.error(f"Failed to load Vosk model: {e}")
            return False

    def listen(self, language: str = "en") -> Generator[str, None, None]:
        """Stream transcribed text from microphone.

        Note: This is a simplified implementation. Real usage would integrate
        with PyAudio or sounddevice for actual microphone input.
        """
        if language != self.language:
            self.language = language
            self._model = None
            self._recognizer = None

        if not self._ensure_model_loaded():
            return

        self._listening = True
        self._audio_queue = queue.Queue()

        # In a real implementation, this would start a PyAudio stream
        # For now, we yield nothing - the UI layer handles microphone input
        # and feeds audio via push_audio()
        yield ""

    def push_audio(self, audio_data: bytes) -> Optional[str]:
        """Push audio data for streaming transcription.

        Args:
            audio_data: Raw 16-bit PCM audio at sample_rate

        Returns:
            Partial transcription if available, None otherwise.
        """
        if not self._ensure_model_loaded() or self._recognizer is None:
            return None

        if self._recognizer.AcceptWaveform(audio_data):
            import json
            result = json.loads(self._recognizer.Result())
            return result.get("text", "")
        else:
            import json
            result = json.loads(self._recognizer.PartialResult())
            return result.get("partial", "")

    def transcribe_file(self, audio_path: str | Path, language: str = "en") -> str:
        """Transcribe a complete audio file."""
        if language != self.language:
            self.language = language
            self._model = None
            self._recognizer = None

        if not self._ensure_model_loaded() or self._recognizer is None:
            return ""

        try:
            import wave
            import json

            audio_path = Path(audio_path)
            with wave.open(str(audio_path), "rb") as wf:
                if wf.getnchannels() != 1 or wf.getsampwidth() != 2:
                    logger.warning(f"Audio file {audio_path} is not 16-bit mono. Vosk expects 16kHz mono WAV.")

                while True:
                    data = wf.readframes(self.chunk_size)
                    if len(data) == 0:
                        break
                    self._recognizer.AcceptWaveform(data)

                result = json.loads(self._recognizer.FinalResult())
                return result.get("text", "")

        except Exception as e:
            logger.error(f"Failed to transcribe file {audio_path}: {e}")
            return ""

    def is_available(self) -> bool:
        """Check if Vosk is installed and model exists."""
        try:
            from vosk import Model
        except ImportError:
            return False

        model_name = self.SUPPORTED_LANGUAGES.get(self.language)
        if not model_name:
            return False

        model_path = self.model_dir / model_name
        return model_path.exists()

    def download_model(self, language: str | None = None) -> bool:
        """Download a Vosk model (placeholder - actual download would use requests)."""
        lang = language or self.language
        model_name = self.SUPPORTED_LANGUAGES.get(lang)
        if not model_name:
            logger.error(f"No model configured for language: {lang}")
            return False

        model_path = self.model_dir / model_name
        if model_path.exists():
            logger.info(f"Model already exists at {model_path}")
            return True

        logger.info(f"Model download not implemented. Please manually download {model_name} from https://alphacephei.com/vosk/models to {model_path}")
        return False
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
# FasterWhisperSTT - offline local STT using faster-whisper
# ---------------------------------------------------------------------------


class FasterWhisperSTT(STTProvider):
    """Offline STT using faster-whisper (Hugging Face Whisper).

    Uses the CTranslate2-based faster-whisper library for fast, accurate
    transcription. Runs entirely locally on CPU/GPU. Supports multiple model
    sizes (tiny, base, small, medium, large) for speed/accuracy tradeoffs.

    Free and open-source; no paid APIs required.
    """

    DEFAULT_MODEL_DIR = Path.home() / ".elara" / "models" / "whisper"

    # Model sizes - smaller = faster, less accurate; larger = slower, more accurate
    # Multilingual models support 99+ languages including Hindi/Urdu.
    # English-only models (e.g., tiny.en, small.en) are faster for English-only use.
    SUPPORTED_SIZES = {
        "tiny": "tiny",  # ~39M params, 100MB, very fast, multilingual
        "tiny-en": "tiny.en",  # English-only, faster for English
        "tiny-int8": "tiny.en",  # int8-quantized tiny.en for even faster CPU
        "base": "base",  # ~74M params, 142MB, multilingual
        "base-en": "base.en",  # English-only
        "small": "small",  # ~244M params, 466MB, multilingual, good balance
        "small-en": "small.en",  # English-only
        "medium": "medium",  # ~769M params, 1.5GB, multilingual
        "medium-en": "medium.en",  # English-only
        "large": "large",  # ~1550M params, 2.9GB, multilingual
    }

    def __init__(
        self,
        model_size: str = "small",
        model_dir: str | Path | None = None,
        device: str = "cpu",
        compute_type: str = "float32",
        language: str = "en",
        task: str = "transcribe",
    ) -> None:
        """Initialize faster-whisper STT.

        Args:
            model_size: Model size key (tiny/base/small/medium/large). Defaults
                to 'small' for a good speed/accuracy balance.
            model_dir: Directory to store/load models. Defaults to
                ~/.elara/models/whisper.
            device: Device to run on ('cpu', 'cuda', 'mps').
            compute_type: Quantization type (float32, float16, int8).
            language: Language code for transcription.
            task: 'transcribe' or 'translate'.
        """
        self.model_dir = Path(model_dir) if model_dir else self.DEFAULT_MODEL_DIR
        self.model_size = model_size
        self.device = device
        self.compute_type = compute_type
        self.language = language
        self.task = task
        self._model = None
        self._model_name = None
        self._model_path = None

    def _load_model(self) -> bool:
        """Load the Whisper model if not already loaded."""
        if self._model is not None:
            return True

        try:
            from faster_whisper import WhisperModel
        except ImportError:
            logger.error("faster-whisper not installed. Install with: pip install faster-whisper")
            return False

        # Resolve model name
        if self.model_size in self.SUPPORTED_SIZES:
            self._model_name = self.SUPPORTED_SIZES[self.model_size]
        else:
            # Assume user passed a full HF model ID
            self._model_name = self.model_size

        self._model_path = self.model_dir / self._model_name

        # Download model if not present locally (faster-whisper auto-downloads)
        try:
            self._model = WhisperModel(
                self._model_name,
                device=self.device,
                compute_type=self.compute_type,
            )
            logger.info(f"Loaded faster-whisper model: {self._model_name} ({self.device}, {self.compute_type})")
            return True
        except Exception as e:
            logger.error(f"Failed to load faster-whisper model: {e}")
            return False

    def listen(self, language: str = "en") -> Generator[str, None, None]:
        """Stream transcribed text from audio (audio must be fed externally).

        Note: faster-whisper is file-based; listen() is a placeholder for
        future streaming integration. For now, use transcribe_file().
        """
        if language != self.language:
            self.language = language
            self._model = None

        if not self._load_model():
            yield from ()
            return

        self._listening = True
        yield ""

    def push_audio(self, audio_data: bytes) -> Optional[str]:
        """Push raw PCM audio for streaming transcription (not implemented for
        faster-whisper due to its file-based API). Returns None."""
        return None

    def transcribe_file(self, audio_path: str | Path, language: str | None = None) -> str:
        """Transcribe a complete audio file using faster-whisper."""
        if language != self.language:
            self.language = language
            self._model = None

        if not self._load_model() or self._model is None:
            logger.error(f"Whisper model not loaded for language: {language}")
            return ""

        try:
            audio_path = Path(audio_path)
            if not audio_path.exists():
                logger.error(f"Audio file not found: {audio_path}")
                return ""

            # Transcribe with detected language or specified language
            segments, info = self._model.transcribe(
                str(audio_path),
                language=language if language else None,
                beam_size=5,
                vad_filter=True,
            )

            transcribed_text = []
            for segment in segments:
                transcribed_text.append(segment.text.strip())

            full_text = " ".join(transcribed_text).strip()
            logger.info(f"Transcribed {audio_path} ({len(full_text)} chars)")
            return full_text

        except Exception as e:
            logger.error(f"Failed to transcribe file {audio_path}: {e}")
            return ""

    def is_available(self) -> bool:
        """Check if faster-whisper is installed and model is accessible."""
        try:
            from faster_whisper import WhisperModel
        except ImportError:
            return False

        if self._model is not None:
            return True

        try:
            self._load_model()
            return self._model is not None
        except Exception:
            return False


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
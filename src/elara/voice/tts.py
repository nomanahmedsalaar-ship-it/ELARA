"""TTS (Text-to-Speech) providers for VoiceEngine.

Free-first implementations:
- EdgeTTS: Free Microsoft Edge TTS (online, high quality)
- PiperTTS: Offline, local TTS using Piper (preferred for offline)
- NullTTS: Zero-network sink for testing/fallback
"""

from __future__ import annotations

import logging
import subprocess
import tempfile
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

logger = logging.getLogger("elara.voice.tts")


# ---------------------------------------------------------------------------
# Provider interface
# ---------------------------------------------------------------------------


class TTSProvider(ABC):
    """Abstract base class for TTS providers."""

    @abstractmethod
    def synthesize(self, text: str, language: str = "en") -> bytes:
        """Synthesize text to audio.

        Args:
            text: Text to synthesize
            language: Language code (e.g., 'en', 'ur' for Roman Urdu)

        Returns:
            Raw audio bytes (WAV format).
        """
        raise NotImplementedError

    @abstractmethod
    def synthesize_to_file(self, text: str, output_path: str | Path, language: str = "en") -> bool:
        """Synthesize text to an audio file.

        Args:
            text: Text to synthesize
            output_path: Path to output audio file
            language: Language code

        Returns:
            True if successful, False otherwise.
        """
        raise NotImplementedError

    @abstractmethod
    def is_available(self) -> bool:
        """Check if the provider is available."""
        raise NotImplementedError

    @property
    @abstractmethod
    def sample_rate(self) -> int:
        """Output sample rate in Hz."""
        raise NotImplementedError


# ---------------------------------------------------------------------------
# NullTTS - zero-network fallback
# ---------------------------------------------------------------------------


class NullTTS(TTSProvider):
    """Free, zero-network TTS sink used when no real provider is configured."""

    def synthesize(self, text: str, language: str = "en") -> bytes:
        return b""

    def synthesize_to_file(self, text: str, output_path: str | Path, language: str = "en") -> bool:
        try:
            Path(output_path).write_bytes(b"")
            return True
        except Exception:
            return False

    def is_available(self) -> bool:
        return True

    @property
    def sample_rate(self) -> int:
        return 16000


# ---------------------------------------------------------------------------
# EdgeTTS - free Microsoft Edge TTS (online)
# ---------------------------------------------------------------------------


@dataclass
class EdgeVoice:
    """Edge TTS voice configuration."""

    name: str
    language: str
    gender: str
    locale: str


class EdgeTTS(TTSProvider):
    """Free TTS using Microsoft Edge's neural voices (requires internet).

    Uses the edge-tts Python package. High quality, many voices/languages.
    """

    # Popular voices - see `edge-tts --list-voices` for full list
    VOICES = {
        "en": [
            EdgeVoice("en-US-AriaNeural", "en", "Female", "en-US"),
            EdgeVoice("en-US-GuyNeural", "en", "Male", "en-US"),
            EdgeVoice("en-GB-SoniaNeural", "en", "Female", "en-GB"),
            EdgeVoice("en-GB-RyanNeural", "en", "Male", "en-GB"),
        ],
        "ur": [
            EdgeVoice("ur-PK-AsadNeural", "ur", "Male", "ur-PK"),
            EdgeVoice("ur-PK-UzmaNeural", "ur", "Female", "ur-PK"),
        ],
        "hi": [
            EdgeVoice("hi-IN-SwaraNeural", "hi", "Female", "hi-IN"),
            EdgeVoice("hi-IN-MadhurNeural", "hi", "Male", "hi-IN"),
        ],
    }

    DEFAULT_VOICES = {
        "en": "en-US-AriaNeural",
        "ur": "ur-PK-UzmaNeural",
        "hi": "hi-IN-SwaraNeural",
    }

    def __init__(
        self,
        voice: str | None = None,
        rate: str = "+0%",
        volume: str = "+0%",
        pitch: str = "+0Hz",
    ) -> None:
        """Initialize Edge TTS.

        Args:
            voice: Voice name (e.g., 'en-US-AriaNeural'). Auto-selected by language if None.
            rate: Speech rate (e.g., '+10%', '-20%')
            volume: Volume (e.g., '+10%', '-20%')
            pitch: Pitch (e.g., '+10Hz', '-10Hz')
        """
        self.voice = voice
        self.rate = rate
        self.volume = volume
        self.pitch = pitch
        self._edge_tts_available = None

    def _check_edge_tts(self) -> bool:
        """Check if edge-tts is installed."""
        if self._edge_tts_available is not None:
            return self._edge_tts_available
        try:
            import edge_tts  # noqa: F401
            self._edge_tts_available = True
        except ImportError:
            self._edge_tts_available = False
        return self._edge_tts_available

    def _select_voice(self, language: str) -> str:
        """Select appropriate voice for language."""
        if self.voice:
            return self.voice
        return self.DEFAULT_VOICES.get(language, self.DEFAULT_VOICES["en"])

    def synthesize(self, text: str, language: str = "en") -> bytes:
        """Synthesize text to audio bytes using edge-tts."""
        if not self._check_edge_tts():
            logger.error("edge-tts not installed. Install with: pip install edge-tts")
            return b""

        if not text.strip():
            return b""

        import asyncio
        import edge_tts

        voice = self._select_voice(language)

        async def _synthesize() -> bytes:
            communicate = edge_tts.Communicate(
                text=text,
                voice=voice,
                rate=self.rate,
                volume=self.volume,
                pitch=self.pitch,
            )
            audio_data = b""
            async for chunk in communicate.stream():
                if chunk["type"] == "audio":
                    audio_data += chunk["data"]
            return audio_data

        try:
            return asyncio.run(_synthesize())
        except Exception as e:
            logger.error(f"Edge TTS synthesis failed: {e}")
            return b""

    def synthesize_to_file(self, text: str, output_path: str | Path, language: str = "en") -> bool:
        """Synthesize text to audio file using edge-tts."""
        if not self._check_edge_tts():
            logger.error("edge-tts not installed. Install with: pip install edge-tts")
            return False

        if not text.strip():
            Path(output_path).write_bytes(b"")
            return True

        import asyncio
        import edge_tts

        voice = self._select_voice(language)
        output_path = Path(output_path)

        async def _synthesize_file() -> None:
            communicate = edge_tts.Communicate(
                text=text,
                voice=voice,
                rate=self.rate,
                volume=self.volume,
                pitch=self.pitch,
            )
            await communicate.save(str(output_path))

        try:
            asyncio.run(_synthesize_file())
            return output_path.exists() and output_path.stat().st_size > 0
        except Exception as e:
            logger.error(f"Edge TTS file synthesis failed: {e}")
            return False

    def is_available(self) -> bool:
        """Check if edge-tts is installed and internet is available."""
        return self._check_edge_tts()

    @property
    def sample_rate(self) -> int:
        return 24000  # Edge TTS output sample rate


# ---------------------------------------------------------------------------
# PiperTTS - offline local TTS
# ---------------------------------------------------------------------------


@dataclass
class PiperVoice:
    """Piper TTS voice configuration."""

    name: str
    language: str
    path: Path
    config_path: Path
    sample_rate: int = 22050


class PiperTTS(TTSProvider):
    """Offline TTS using Piper (https://github.com/rhasspy/piper).

    Runs entirely offline on CPU. Requires voice models (.onnx + .json config).
    """

    DEFAULT_MODEL_DIR = Path.home() / ".elara" / "models" / "piper"

    # Known voices - users download these separately
    VOICES = {
        "en": [
            PiperVoice(
                "en_US-lessac-medium",
                "en",
                DEFAULT_MODEL_DIR / "en_US-lessac-medium.onnx",
                DEFAULT_MODEL_DIR / "en_US-lessac-medium.onnx.json",
                22050,
            ),
            PiperVoice(
                "en_US-amy-low",
                "en",
                DEFAULT_MODEL_DIR / "en_US-amy-low.onnx",
                DEFAULT_MODEL_DIR / "en_US-amy-low.onnx.json",
                22050,
            ),
        ],
        "ur": [
            PiperVoice(
                "ur_PK-gulzar-medium",
                "ur",
                DEFAULT_MODEL_DIR / "ur_PK-gulzar-medium.onnx",
                DEFAULT_MODEL_DIR / "ur_PK-gulzar-medium.onnx.json",
                22050,
            ),
        ],
    }

    def __init__(
        self,
        voice_name: str | None = None,
        model_dir: str | Path | None = None,
        length_scale: float = 1.0,
        noise_scale: float = 0.667,
        noise_w: float = 0.8,
    ) -> None:
        """Initialize Piper TTS.

        Args:
            voice_name: Voice name (e.g., 'en_US-lessac-medium'). Auto-selected by language if None.
            model_dir: Directory containing Piper voice models.
            length_scale: Speech speed (higher = slower)
            noise_scale: Noise scale for generation
            noise_w: Noise width
        """
        self.model_dir = Path(model_dir) if model_dir else self.DEFAULT_MODEL_DIR
        self.voice_name = voice_name
        self.length_scale = length_scale
        self.noise_scale = noise_scale
        self.noise_w = noise_w
        self._piper_available = None
        self._voice: PiperVoice | None = None
        self._piper_binary = None

    def _check_piper(self) -> bool:
        """Check if Piper is available (Python package or binary)."""
        if self._piper_available is not None:
            return self._piper_available

        # Check for piper-phonemize Python package
        try:
            import piper_phonemize  # noqa: F401
            self._piper_available = True
        except ImportError:
            # Check for piper binary
            self._piper_binary = self._find_piper_binary()
            self._piper_available = self._piper_binary is not None

        return self._piper_available

    def _find_piper_binary(self) -> str | None:
        """Find Piper binary in PATH or common locations."""
        import shutil

        for name in ["piper", "piper-tts"]:
            path = shutil.which(name)
            if path:
                return path

        # Check common install locations
        for path in [
            Path.home() / ".local" / "bin" / "piper",
            Path("/usr/local/bin/piper"),
            Path("/opt/piper/piper"),
        ]:
            if path.exists():
                return str(path)

        return None

    def _select_voice(self, language: str) -> PiperVoice | None:
        """Select appropriate voice for language."""
        if self.voice_name:
            for voice in self.VOICES.get(language, []):
                if voice.name == self.voice_name:
                    return voice
            # Custom voice - construct paths
            return PiperVoice(
                self.voice_name,
                language,
                self.model_dir / f"{self.voice_name}.onnx",
                self.model_dir / f"{self.voice_name}.onnx.json",
            )

        voices = self.VOICES.get(language, [])
        return voices[0] if voices else None

    def synthesize(self, text: str, language: str = "en") -> bytes:
        """Synthesize text to audio bytes using Piper."""
        if not self._check_piper():
            logger.error("Piper not available. Install with: pip install piper-tts or download piper binary")
            return b""

        if not text.strip():
            return b""

        voice = self._select_voice(language)
        if not voice or not voice.path.exists():
            logger.error(f"Piper voice model not found: {voice.path if voice else 'none'}")
            return b""

        try:
            # Use Piper Python API if available
            try:
                import piper
                return self._synthesize_python(text, voice)
            except ImportError:
                # Fall back to binary
                return self._synthesize_binary(text, voice)
        except Exception as e:
            logger.error(f"Piper TTS synthesis failed: {e}")
            return b""

    def _synthesize_python(self, text: str, voice: PiperVoice) -> bytes:
        """Synthesize using Piper Python API."""
        import piper
        import wave
        import io

        piper_voice = piper.PiperVoice.load(str(voice.path), config_path=str(voice.config_path))

        audio_buffer = io.BytesIO()
        with wave.open(audio_buffer, "wb") as wav_file:
            wav_file.setnchannels(1)
            wav_file.setsampwidth(2)  # 16-bit
            wav_file.setframerate(voice.sample_rate)

            for audio_chunk in piper_voice.synthesize_stream_raw(
                text,
                length_scale=self.length_scale,
                noise_scale=self.noise_scale,
                noise_w=self.noise_w,
            ):
                wav_file.writeframes(audio_chunk)

        return audio_buffer.getvalue()

    def _synthesize_binary(self, text: str, voice: PiperVoice) -> bytes:
        """Synthesize using Piper binary."""
        if not self._piper_binary:
            return b""

        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            tmp_path = tmp.name

        try:
            cmd = [
                self._piper_binary,
                "--model", str(voice.path),
                "--config", str(voice.config_path),
                "--output_file", tmp_path,
                "--length_scale", str(self.length_scale),
                "--noise_scale", str(self.noise_scale),
                "--noise_w", str(self.noise_w),
            ]

            result = subprocess.run(
                cmd,
                input=text.encode(),
                capture_output=True,
                timeout=30,
            )

            if result.returncode != 0:
                logger.error(f"Piper binary failed: {result.stderr.decode()}")
                return b""

            audio_data = Path(tmp_path).read_bytes()
            return audio_data
        finally:
            try:
                Path(tmp_path).unlink()
            except Exception:
                pass

    def synthesize_to_file(self, text: str, output_path: str | Path, language: str = "en") -> bool:
        """Synthesize text to audio file using Piper."""
        audio_data = self.synthesize(text, language)
        if not audio_data:
            return False

        try:
            Path(output_path).write_bytes(audio_data)
            return True
        except Exception as e:
            logger.error(f"Failed to write audio file: {e}")
            return False

    def is_available(self) -> bool:
        """Check if Piper is available and at least one voice model exists."""
        if not self._check_piper():
            return False

        # Check if any voice model exists
        for voices in self.VOICES.values():
            for voice in voices:
                if voice.path.exists():
                    return True

        # Check for any .onnx files in model dir
        return any(self.model_dir.glob("*.onnx"))

    @property
    def sample_rate(self) -> int:
        voice = self._select_voice("en")
        return voice.sample_rate if voice else 22050
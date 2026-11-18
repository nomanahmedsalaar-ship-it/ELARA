from __future__ import annotations

import logging
import os
import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from urllib.request import urlretrieve

import requests

from elara.tools.base import Tool, ToolResult
from elara.tools.schema import ToolParameter, ToolSchema
from elara.voice.stt import FasterWhisperSTT

logger = logging.getLogger("elara.tools.stt")


def _select_model_size(language: str) -> str:
    """Select appropriate Whisper model size based on language.

    English-only models (small.en) are faster for English.
    Multilingual models (small) support Hindi/Urdu and auto-detection.
    """
    lang = language.strip().lower()
    if lang == "en":
        return "small-en"  # English-only small.en model
    return "small"  # Multilingual small model for hi/auto


class STTTool(Tool):
    """Speech-to-text tool backed by faster-whisper.

    Accepts either a local audio file path or an HTTP(S) URL to audio.
    Supported language parameters: ``auto`` (default, language detection),
    ``en`` (English), and ``hi`` (Hindi / Roman Urdu).

    Returns the transcribed text in the response output field.
    """

    name = "speech_to_text"
    description = (
        "Transcribe a local audio file or an HTTP(S) audio URL to text using "
        "faster-whisper. Pass language='auto' (default) for language "
        "detection, 'en' for English, or 'hi' for Hindi/Roman Urdu. "
        "Returns the transcribed text."
    )

    def __init__(
        self,
        engine: FasterWhisperSTT | None = None,
        output_dir: str | Path | None = None,
        language: str = "auto",
    ) -> None:
        model_size = _select_model_size(language)
        self._engine = engine or FasterWhisperSTT(model_size=model_size)
        self._output_dir = Path(output_dir) if output_dir else None

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters=(
                ToolParameter(
                    name="audio",
                    type="string",
                    description=(
                        "Path to a local audio file (WAV, MP3, M4A, FLAC) or "
                        "an HTTP(S) URL to an audio file."
                    ),
                    required=True,
                ),
                ToolParameter(
                    name="language",
                    type="string",
                    description=(
                        "Language code: 'auto' (default) to detect, 'en' for "
                        "English, or 'hi' for Hindi/Roman Urdu."
                    ),
                    required=False,
                ),
            ),
        )

    def execute(
        self,
        audio: str = "",
        language: str = "",
        **arguments: Any,
    ) -> ToolResult:
        if not audio.strip():
            return ToolResult(
                success=False,
                output="",
                error="audio path/URL is required",
            )

        lang = language.strip().lower() if language else "auto"
        if lang not in {"auto", "en", "hi"}:
            return ToolResult(
                success=False,
                output="",
                error=(
                    f"Unsupported language: {language!r}. Use 'auto', 'en', or 'hi'."
                ),
            )

        audio_path = self._resolve_audio(audio.strip())
        try:
            logger.info(
                "STT: transcribing %s (language=%s)",
                audio_path,
                lang,
            )
            transcript = self._engine.transcribe_file(
                audio_path,
                language=None if lang == "auto" else lang,
            )
        except Exception as exc:  # pragma: no cover - defensive
            logger.exception("STT transcription failed")
            return ToolResult(
                success=False,
                output="",
                error=f"STT transcription failed: {exc}",
            )

        if not transcript.strip():
            return ToolResult(
                success=False,
                output="",
                error=(
                    "Transcription returned empty text. "
                    "Check the audio quality, model size, or language."
                ),
            )

        return ToolResult(
            success=True,
            output=transcript.strip(),
        )

    def _resolve_audio(self, audio: str) -> Path:
        local = Path(audio).expanduser()
        if local.exists() and local.is_file():
            return local

        parsed = urlparse(audio)
        if parsed.scheme in ("http", "https"):
            return self._download_audio(audio, Path(parsed.path).suffix or ".tmp")

        raise FileNotFoundError(f"Audio file not found: {audio}")

    def _download_audio(self, url: str, suffix: str) -> Path:
        fd, tmp_name = tempfile.mkstemp(suffix=suffix, prefix="elara_stt_")
        os.close(fd)
        try:
            with requests.get(url, timeout=120, stream=True) as response:
                response.raise_for_status()
                with open(tmp_name, "wb") as handle:
                    for chunk in response.iter_content(chunk_size=1024 * 1024):
                        if chunk:
                            handle.write(chunk)
            return Path(tmp_name)
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise

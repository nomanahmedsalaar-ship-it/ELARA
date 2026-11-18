"""TTSTool — expose VoiceEngine speech synthesis as a callable tool.

Takes text and synthesizes speech through the VoiceEngine
(edge-tts online by default, Piper offline, or NullTTS fallback),
saving the audio to a file and returning its path plus metadata.
"""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from typing import Any

from elara.tools.base import Tool, ToolResult
from elara.tools.schema import ToolParameter, ToolSchema
from elara.voice.engine import VoiceEngine

logger = logging.getLogger("elara.tools.text_to_speech")


class TTSTool(Tool):
    """Callable wrapper around VoiceEngine.synthesize_speech()."""

    name = "text_to_speech"
    description = (
        "Convert text to spoken audio using ELARA's VoiceEngine (edge-tts "
        "online by default, Piper offline when configured). Returns the "
        "path of the generated audio file."
    )

    def __init__(
        self,
        engine: VoiceEngine | None = None,
        output_dir: str | Path | None = None,
    ) -> None:
        self._engine = engine or VoiceEngine()
        self._output_dir = Path(output_dir) if output_dir else None

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters=(
                ToolParameter(
                    name="text",
                    type="string",
                    description="The text to synthesize into speech.",
                    required=True,
                ),
                ToolParameter(
                    name="language",
                    type="string",
                    description=(
                        "Optional language code (e.g. 'en', 'ur', 'hi'); "
                        "defaults to the VoiceEngine configured language."
                    ),
                    required=False,
                ),
                ToolParameter(
                    name="output_path",
                    type="string",
                    description=(
                        "Optional full path for the audio file. When omitted "
                        "a timestamped .mp3 is created in the default "
                        "output directory."
                    ),
                    required=False,
                ),
            ),
        )

    def execute(
        self,
        text: str = "",
        language: str = "",
        output_path: str = "",
        **arguments: Any,
    ) -> ToolResult:
        if not text.strip():
            return ToolResult(
                success=False,
                output="",
                error="Text to synthesize cannot be empty",
            )

        target = (
            Path(output_path).expanduser()
            if output_path.strip()
            else self._default_output_path()
        )

        try:
            target.parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            return ToolResult(
                success=False,
                output="",
                error=f"Cannot create output directory: {exc}",
            )

        try:
            ok = self._engine.synthesize_speech(
                text=text,
                output_path=target,
                language=language or None,
            )
        except Exception as exc:
            logger.exception("VoiceEngine.synthesize_speech failed")
            return ToolResult(
                success=False,
                output="",
                error=f"Speech synthesis failed: {exc}",
            )

        if not ok:
            return ToolResult(
                success=False,
                output="",
                error=(
                    "Speech synthesis failed; no TTS provider could "
                    "produce audio (check network/edge-tts or install "
                    "Piper models)."
                ),
            )

        if not target.exists() or target.stat().st_size == 0:
            return ToolResult(
                success=False,
                output="",
                error=(
                    f"Synthesis reported success but produced an empty "
                    f"file: {target} (TTS provider unavailable?)"
                ),
            )

        size = target.stat().st_size
        return ToolResult(
            success=True,
            output=(
                f"Audio written to {target} "
                f"({size} bytes, provider={'online' if self._engine.is_tts_available() else 'unavailable'} "
                f"TTS available={self._engine.is_tts_available()})"
            ),
        )

    def _default_output_path(self) -> Path:
        """Timestamped default output path in the configured dir or home."""
        base = self._output_dir or Path.home() / ".elara" / "audio"
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        return base / f"elara_tts_{stamp}.mp3"

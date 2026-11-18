"""VisionTool — expose VisionEngine.analyze_image() as a callable tool.

Takes an image source (http/https URL or local file path), optionally
downloads it into the workspace temp dir, and returns the ImageResult
analysis (dimensions, format, dominant colors, description, OCR text, ...)
as JSON.
"""

from __future__ import annotations

import json
import logging
import tempfile
import urllib.request
import uuid
from dataclasses import asdict
from pathlib import Path
from typing import Any

from elara.tools.base import Tool, ToolResult
from elara.tools.schema import ToolParameter, ToolSchema
from elara.vision.engine import VisionEngine

logger = logging.getLogger("elara.tools.vision")


class VisionTool(Tool):
    """Callable wrapper around VisionEngine.analyze_image()."""

    name = "vision_analyze"
    description = (
        "Analyze an image (URL or local path) using ELARA's VisionEngine: "
        "dimensions, format, dominant colors, and OCR/multimodal description "
        "when available. Returns the analysis as JSON."
    )

    def __init__(
        self,
        engine: VisionEngine | None = None,
        download_dir: str | Path | None = None,
        timeout_s: int = 30,
    ) -> None:
        self._engine = engine or VisionEngine()
        self._download_dir = Path(download_dir) if download_dir else None
        self._timeout_s = timeout_s

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters=(
                ToolParameter(
                    name="image",
                    type="string",
                    description=(
                        "Image source: a local file path or an http/https "
                        "URL pointing to an image file."
                    ),
                    required=True,
                ),
                ToolParameter(
                    name="question",
                    type="string",
                    description=(
                        "Optional question to keep in mind while analyzing "
                        "the image (echoed back in the result)."
                    ),
                    required=False,
                ),
            ),
        )

    def execute(
        self,
        image: str = "",
        question: str = "",
        **arguments: Any,
    ) -> ToolResult:
        if not image.strip():
            return ToolResult(
                success=False,
                output="",
                error="Image source (URL or local path) cannot be empty",
            )

        try:
            local_path = self._resolve_source(image)
        except Exception as exc:
            return ToolResult(
                success=False,
                output="",
                error=f"Unable to fetch image '{image}': {exc}",
            )

        try:
            result = self._engine.analyze_image(local_path)
        except Exception as exc:
            logger.exception("VisionEngine.analyze_image failed")
            return ToolResult(
                success=False,
                output="",
                error=f"Image analysis failed: {exc}",
            )

        payload = asdict(result)
        if question.strip():
            payload["question"] = question.strip()

        return ToolResult(
            success=True,
            output=json.dumps(payload, indent=2, default=str),
        )

    def _resolve_source(self, source: str) -> Path:
        """Return a local path for the source, downloading URLs if needed."""
        source = source.strip()

        if source.startswith(("http://", "https://")):
            return self._download(source)

        path = Path(source).expanduser()
        if not path.exists():
            raise FileNotFoundError(f"Image file not found: {path}")
        return path

    def _download(self, url: str) -> Path:
        """Download a remote image into a temp (or configured) dir."""
        base_dir = self._download_dir or Path(tempfile.gettempdir())
        base_dir.mkdir(parents=True, exist_ok=True)

        suffix = Path(url.split("?", 1)[0]).suffix
        if suffix not in {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tiff"}:
            suffix = ".png"

        target = base_dir / f"elara_vision_{uuid.uuid4().hex[:12]}{suffix}"

        logger.info("Downloading image %s -> %s", url, target)
        with urllib.request.urlopen(url, timeout=self._timeout_s) as resp:
            target.write_bytes(resp.read())

        return target

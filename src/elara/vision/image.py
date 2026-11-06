"""Image understanding for VisionEngine.

Free-first implementations:
- ImageAnalyzer: Uses local multimodal models when available, falls back to
  basic image analysis (dimensions, format, color histogram) when no
  multimodal model is available.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

logger = logging.getLogger("elara.vision.image")


@dataclass
class ImageResult:
    """Result of image analysis."""

    image_path: str
    width: int = 0
    height: int = 0
    format: str = ""
    file_size: int = 0
    dominant_colors: list[str] = field(default_factory=list)
    description: str = ""
    tags: list[str] = field(default_factory=list)
    has_text: bool = False
    text_content: str = ""
    objects: list[dict] = field(default_factory=list)
    metadata: dict = field(default_factory=dict)


class ImageAnalyzer:
    """Image understanding with free-first multimodal support.

    Uses local multimodal models when available (e.g., LLaVA via Ollama),
    falls back to basic image analysis otherwise.
    """

    def __init__(self, multimodal_model: str | None = None) -> None:
        """Initialize ImageAnalyzer.

        Args:
            multimodal_model: Optional multimodal model name (e.g., 'llava')
        """
        self.multimodal_model = multimodal_model
        self._pillow_available = None
        self._ollama_available = None

    def _check_pillow(self) -> bool:
        """Check if Pillow is available."""
        if self._pillow_available is not None:
            return self._pillow_available
        try:
            import PIL
            self._pillow_available = True
        except ImportError:
            self._pillow_available = False
        return self._pillow_available

    def _check_ollama(self) -> bool:
        """Check if Ollama is available for multimodal inference."""
        if self._ollama_available is not None:
            return self._ollama_available
        try:
            import requests
            response = requests.get("http://localhost:11434/api/tags", timeout=2)
            self._ollama_available = response.status_code == 200
        except Exception:
            self._ollama_available = False
        return self._ollama_available

    def analyze(self, image_path: str | Path) -> ImageResult:
        """Analyze an image file.

        Args:
            image_path: Path to image file

        Returns:
            Image analysis result
        """
        image_path = Path(image_path)
        result = ImageResult(
            image_path=str(image_path),
            file_size=image_path.stat().st_size if image_path.exists() else 0,
        )

        if not image_path.exists():
            logger.error(f"Image file not found: {image_path}")
            return result

        # Basic analysis with Pillow
        if self._check_pillow():
            result = self._analyze_with_pillow(image_path, result)

        # Try multimodal description
        if self.multimodal_model and self._check_ollama():
            result = self._describe_multimodal(image_path, result)

        return result

    def _analyze_with_pillow(self, image_path: Path, result: ImageResult) -> ImageResult:
        """Analyze image using Pillow for basic properties."""
        try:
            from PIL import Image

            with Image.open(image_path) as img:
                result.width = img.width
                result.height = img.height
                result.format = img.format or ""

                # Get dominant colors
                try:
                    # Resize for faster color analysis
                    small_img = img.copy()
                    small_img.thumbnail((100, 100))
                    colors = small_img.getcolors(maxcolors=1000)
                    if colors:
                        # Sort by frequency
                        colors.sort(reverse=True)
                        result.dominant_colors = [
                            f"#{r:02x}{g:02x}{b:02x}"
                            for count, (r, g, b) in colors[:5]
                            if isinstance(r, int)  # palette index mode
                        ]
                except Exception:
                    pass

                # Generate tags based on basic properties
                result.tags = []
                if result.width > 1000:
                    result.tags.append("high-resolution")
                if result.height > 1000:
                    result.tags.append("tall")
                if result.format:
                    result.tags.append(result.format.lower())

        except Exception as e:
            logger.error(f"Pillow analysis failed: {e}")

        return result

    def _describe_multimodal(self, image_path: Path, result: ImageResult) -> ImageResult:
        """Describe image using a multimodal model via Ollama."""
        try:
            import base64
            import json
            import requests

            with open(image_path, "rb") as f:
                image_data = base64.b64encode(f.read()).decode("utf-8")

            payload = {
                "model": self.multimodal_model,
                "prompt": "Describe this image in one sentence. What do you see?",
                "images": [image_data],
                "stream": False,
            }

            response = requests.post(
                "http://localhost:11434/api/generate",
                json=payload,
                timeout=30,
            )

            if response.status_code == 200:
                data = response.json()
                result.description = data.get("response", "")
                result.tags = result.description.split()[:10]  # crude tag extraction

        except Exception as e:
            logger.error(f"Multimodal description failed: {e}")

        return result

    def is_available(self) -> bool:
        """Check if image analysis is available."""
        return self._check_pillow()

"""VisionEngine — Free-first image understanding, OCR, video analysis, visual grounding.

This module provides the VisionEngine for ELARA's vision capabilities:
- Image understanding via multimodal providers (local preferred)
- OCR integration via Tesseract (offline, free)
- Video analysis via frame extraction + image understanding
- Visual grounding via object detection + spatial analysis

All providers follow the free-first principle: local/offline models preferred,
no paid services without explicit approval.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from elara.vision.image import ImageAnalyzer, ImageResult
from elara.vision.ocr import OCRProvider, TesseractOCR, NullOCR
from elara.vision.video import VideoAnalyzer, VideoResult
from elara.vision.grounding import VisualGrounding, GroundingResult

logger = logging.getLogger("elara.vision.engine")


@dataclass
class VisionConfig:
    """Configuration for VisionEngine."""

    ocr_language: str = "eng"
    image_quality: int = 85  # JPEG quality for frame extraction
    max_video_frames: int = 30
    enable_ocr: bool = True
    enable_grounding: bool = True


class VisionEngine:
    """Main engine for vision capabilities.

    Integrates image understanding, OCR, video analysis, and visual grounding.
    All providers follow the free-first principle.
    """

    def __init__(self, config: VisionConfig | None = None) -> None:
        """Initialize VisionEngine.

        Args:
            config: Vision configuration
        """
        self.config = config or VisionConfig()
        self.ocr: OCRProvider = TesseractOCR(language=self.config.ocr_language)
        self.image_analyzer = ImageAnalyzer()
        self.video_analyzer = VideoAnalyzer(
            max_frames=self.config.max_video_frames,
            image_quality=self.config.image_quality,
        )
        self.grounding = VisualGrounding()

    def analyze_image(self, image_path: str | Path) -> ImageResult:
        """Analyze an image file.

        Args:
            image_path: Path to image file

        Returns:
            Image analysis result
        """
        return self.image_analyzer.analyze(image_path)

    def analyze_video(self, video_path: str | Path) -> VideoResult:
        """Analyze a video file.

        Args:
            video_path: Path to video file

        Returns:
            Video analysis result
        """
        return self.video_analyzer.analyze(video_path)

    def ocr_image(self, image_path: str | Path) -> str:
        """Extract text from an image using OCR.

        Args:
            image_path: Path to image file

        Returns:
            Extracted text
        """
        return self.ocr.recognize(image_path)

    def ground_image(self, image_path: str | Path) -> GroundingResult:
        """Perform visual grounding on an image.

        Args:
            image_path: Path to image file

        Returns:
            Grounding result
        """
        return self.grounding.ground(image_path)

    def is_ocr_available(self) -> bool:
        """Check if OCR is available."""
        return self.ocr.is_available()

    def is_video_available(self) -> bool:
        """Check if video analysis is available."""
        return self.video_analyzer.is_available()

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

from elara.vision.engine import VisionEngine
from elara.vision.image import ImageAnalyzer, ImageResult
from elara.vision.ocr import OCRProvider, TesseractOCR, NullOCR
from elara.vision.video import VideoAnalyzer, VideoResult
from elara.vision.grounding import VisualGrounding, GroundingResult

__all__ = [
    "VisionEngine",
    "ImageAnalyzer",
    "ImageResult",
    "OCRProvider",
    "TesseractOCR",
    "NullOCR",
    "VideoAnalyzer",
    "VideoResult",
    "VisualGrounding",
    "GroundingResult",
]

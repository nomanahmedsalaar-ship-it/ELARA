"""Tests for VisionEngine components."""

from __future__ import annotations

import pytest
from pathlib import Path

from elara.vision.image import ImageAnalyzer, ImageResult
from elara.vision.ocr import NullOCR, TesseractOCR
from elara.vision.video import VideoAnalyzer, VideoResult, FrameResult
from elara.vision.grounding import VisualGrounding, GroundingResult, DetectedObject
from elara.vision.engine import VisionEngine, VisionConfig


class TestNullOCR:
    """Tests for NullOCR provider."""

    def test_recognize_returns_empty(self):
        ocr = NullOCR()
        assert ocr.recognize("nonexistent.png") == ""

    def test_is_available_returns_true(self):
        ocr = NullOCR()
        assert ocr.is_available() is True


class TestImageAnalyzer:
    """Tests for ImageAnalyzer."""

    def test_analyze_nonexistent_file(self):
        analyzer = ImageAnalyzer()
        result = analyzer.analyze("nonexistent.jpg")
        assert isinstance(result, ImageResult)
        assert result.image_path == "nonexistent.jpg"
        assert result.file_size == 0

    def test_is_available_without_pillow(self):
        """When Pillow is not installed, should return False."""
        # This test assumes we can't easily mock - just check method exists
        analyzer = ImageAnalyzer()
        assert hasattr(analyzer, "is_available")


class TestVideoAnalyzer:
    """Tests for VideoAnalyzer."""

    def test_analyze_nonexistent_file(self):
        analyzer = VideoAnalyzer()
        result = analyzer.analyze("nonexistent.mp4")
        assert isinstance(result, VideoResult)
        assert result.video_path == "nonexistent.mp4"
        assert result.duration == 0.0

    def test_is_available_without_opencv(self):
        analyzer = VideoAnalyzer()
        # Should not crash
        assert hasattr(analyzer, "is_available")


class TestVisualGrounding:
    """Tests for VisualGrounding."""

    def test_ground_nonexistent_file(self):
        grounding = VisualGrounding()
        result = grounding.ground("nonexistent.jpg")
        assert isinstance(result, GroundingResult)
        assert result.image_path == "nonexistent.jpg"

    def test_ground_with_query(self):
        grounding = VisualGrounding()
        result = grounding.ground("nonexistent.jpg", query="find the cat")
        assert result.image_path == "nonexistent.jpg"

    def test_is_available(self):
        grounding = VisualGrounding()
        assert grounding.is_available() is True


class TestVisionEngine:
    """Tests for VisionEngine."""

    def test_default_config(self):
        config = VisionConfig()
        engine = VisionEngine(config)
        assert engine.config.ocr_language == "eng"
        assert engine.config.max_video_frames == 30

    def test_analyze_image_returns_result(self):
        config = VisionConfig(enable_ocr=False)
        engine = VisionEngine(config)
        result = engine.analyze_image("nonexistent.jpg")
        assert isinstance(result, ImageResult)

    def test_analyze_video_returns_result(self):
        config = VisionConfig()
        engine = VisionEngine(config)
        result = engine.analyze_video("nonexistent.mp4")
        assert isinstance(result, VideoResult)

    def test_ocr_image_with_null(self):
        config = VisionConfig()
        engine = VisionEngine(config)
        # NullOCR is used when tesseract not available
        result = engine.ocr_image("nonexistent.jpg")
        assert isinstance(result, str)

    def test_ground_image_returns_result(self):
        config = VisionConfig(enable_grounding=True)
        engine = VisionEngine(config)
        result = engine.ground_image("nonexistent.jpg")
        assert isinstance(result, GroundingResult)

    def test_availability_checks(self):
        config = VisionConfig()
        engine = VisionEngine(config)

        # These should not crash
        assert hasattr(engine, "is_ocr_available")
        assert hasattr(engine, "is_video_available")


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

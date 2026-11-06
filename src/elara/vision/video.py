"""Video analysis for VisionEngine.

Free-first implementations:
- VideoAnalyzer: Extracts frames using OpenCV and analyzes them with
  ImageAnalyzer + OCR.
"""

from __future__ import annotations

import logging
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from elara.vision.image import ImageAnalyzer, ImageResult

logger = logging.getLogger("elara.vision.video")


@dataclass
class FrameResult:
    """Result for a single video frame."""

    index: int
    timestamp: float
    image_result: Optional[ImageResult] = None
    ocr_text: str = ""


@dataclass
class VideoResult:
    """Result of video analysis."""

    video_path: str
    duration: float = 0.0
    width: int = 0
    height: int = 0
    fps: float = 0.0
    total_frames: int = 0
    analyzed_frames: list[FrameResult] = field(default_factory=list)
    scenes: list[dict] = field(default_factory=list)
    summary: str = ""
    metadata: dict = field(default_factory=dict)


class VideoAnalyzer:
    """Video analysis with free-first frame extraction.

    Uses OpenCV for frame extraction (free, offline).
    """

    def __init__(
        self,
        max_frames: int = 30,
        image_quality: int = 85,
        frame_interval: float = 1.0,  # seconds between sampled frames
        ocr_provider=None,
    ) -> None:
        """Initialize VideoAnalyzer.

        Args:
            max_frames: Maximum frames to analyze
            image_quality: JPEG quality for frame extraction
            frame_interval: Seconds between sampled frames
            ocr_provider: Optional OCR provider for frame text extraction
        """
        self.max_frames = max_frames
        self.image_quality = image_quality
        self.frame_interval = frame_interval
        self.ocr_provider = ocr_provider
        self.image_analyzer = ImageAnalyzer()
        self._cv2_available = None

    def _check_cv2(self) -> bool:
        """Check if OpenCV is available."""
        if self._cv2_available is not None:
            return self._cv2_available
        try:
            import cv2
            self._cv2_available = True
        except ImportError:
            self._cv2_available = False
        return self._cv2_available

    def is_available(self) -> bool:
        """Check if video analysis is available."""
        return self._check_cv2()

    def analyze(self, video_path: str | Path) -> VideoResult:
        """Analyze a video file.

        Args:
            video_path: Path to video file

        Returns:
            Video analysis result
        """
        video_path = Path(video_path)
        result = VideoResult(video_path=str(video_path))

        if not video_path.exists():
            logger.error(f"Video file not found: {video_path}")
            return result

        if not self._check_cv2():
            logger.error("OpenCV not available. Install with: pip install opencv-python")
            return result

        return self._analyze_with_cv2(video_path, result)

    def _analyze_with_cv2(self, video_path: Path, result: VideoResult) -> VideoResult:
        """Analyze video using OpenCV."""
        import cv2

        try:
            cap = cv2.VideoCapture(str(video_path))
            if not cap.isOpened():
                logger.error(f"Failed to open video: {video_path}")
                return result

            # Get video properties
            result.width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            result.height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            result.fps = cap.get(cv2.CAP_PROP_FPS) or 0.0
            total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            result.duration = total_frames / result.fps if result.fps > 0 else 0.0
            result.total_frames = total_frames

            # Sample frames
            frames_to_analyze = []
            if total_frames > 0 and result.fps > 0:
                interval_frames = int(result.fps * self.frame_interval)
                interval_frames = max(1, interval_frames)

                for i in range(0, total_frames, interval_frames):
                    frames_to_analyze.append(i)

                # Limit to max_frames
                if len(frames_to_analyze) > self.max_frames:
                    step = len(frames_to_analyze) / self.max_frames
                    frames_to_analyze = [
                        frames_to_analyze[int(i * step)]
                        for i in range(self.max_frames)
                    ]

            # Extract and analyze frames
            with tempfile.TemporaryDirectory() as tmp_dir:
                for frame_idx in frames_to_analyze:
                    cap.set(cv2.CAP_PROP_POS_FRAMES, frame_idx)
                    ret, frame = cap.read()
                    if not ret:
                        continue

                    # Save frame to temp file
                    frame_path = Path(tmp_dir) / f"frame_{frame_idx}.jpg"
                    cv2.imwrite(str(frame_path), frame, [
                        cv2.IMWRITE_JPEG_QUALITY, self.image_quality
                    ])

                    # Analyze frame
                    timestamp = frame_idx / result.fps if result.fps > 0 else 0.0
                    frame_result = FrameResult(
                        index=frame_idx,
                        timestamp=timestamp,
                    )

                    if self.image_analyzer.is_available():
                        frame_result.image_result = self.image_analyzer.analyze(frame_path)

                    # OCR if provider available
                    if self.ocr_provider and self.ocr_provider.is_available():
                        frame_result.ocr_text = self.ocr_provider.recognize(frame_path)

                    result.analyzed_frames.append(frame_result)

            cap.release()

            # Generate summary
            result.summary = self._generate_summary(result)

        except Exception as e:
            logger.error(f"Video analysis failed: {e}")

        return result

    def _generate_summary(self, result: VideoResult) -> str:
        """Generate a text summary of the video analysis."""
        parts = []

        if result.duration > 0:
            minutes = int(result.duration // 60)
            seconds = int(result.duration % 60)
            parts.append(f"Video duration: {minutes}m {seconds}s")

        if result.width > 0 and result.height > 0:
            parts.append(f"Resolution: {result.width}x{result.height}")

        if result.fps > 0:
            parts.append(f"Frame rate: {result.fps:.1f} fps")

        # Aggregate OCR text
        ocr_texts = [
            f.ocr_text for f in result.analyzed_frames
            if f.ocr_text
        ]
        if ocr_texts:
            parts.append(f"Text detected in {len(ocr_texts)} frame(s)")

        return ". ".join(parts) if parts else "No analysis available"

    def extract_frames(
        self,
        video_path: str | Path,
        output_dir: str | Path,
        frame_count: int = 10,
    ) -> list[Path]:
        """Extract frames from video to output directory.

        Args:
            video_path: Path to video file
            output_dir: Directory to save frames
            frame_count: Number of frames to extract

        Returns:
            List of extracted frame paths
        """
        if not self._check_cv2():
            return []

        import cv2

        video_path = Path(video_path)
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)

        frames = []

        try:
            cap = cv2.VideoCapture(str(video_path))
            if not cap.isOpened():
                return frames

            total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            if total_frames <= 0:
                cap.release()
                return frames

            step = max(1, total_frames // frame_count)

            for i in range(0, min(frame_count, total_frames)):
                frame_idx = i * step
                cap.set(cv2.CAP_PROP_POS_FRAMES, frame_idx)
                ret, frame = cap.read()
                if ret:
                    frame_path = output_dir / f"frame_{i:04d}.jpg"
                    cv2.imwrite(str(frame_path), frame)
                    frames.append(frame_path)

            cap.release()

        except Exception as e:
            logger.error(f"Frame extraction failed: {e}")

        return frames

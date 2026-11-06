"""Visual grounding for VisionEngine.

Free-first implementations:
- VisualGrounding: Object detection + spatial analysis using local models
  when available, falls back to basic image analysis.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

logger = logging.getLogger("elara.vision.grounding")


@dataclass
class DetectedObject:
    """A detected object in an image."""

    label: str
    confidence: float
    bbox: tuple[int, int, int, int]  # x, y, width, height
    center: tuple[int, int]  # center x, center y
    area: int


@dataclass
class GroundingResult:
    """Result of visual grounding."""

    image_path: str
    objects: list[DetectedObject] = field(default_factory=list)
    spatial_relations: list[dict] = field(default_factory=list)
    focus_object: Optional[DetectedObject] = None
    description: str = ""


class VisualGrounding:
    """Visual grounding with free-first object detection.

    Uses local object detection models when available (e.g., YOLO via Ultralytics),
    falls back to basic image analysis otherwise.
    """

    def __init__(self, model: str | None = None) -> None:
        """Initialize VisualGrounding.

        Args:
            model: Optional object detection model name (e.g., 'yolov8n')
        """
        self.model = model
        self._ultralytics_available = None
        self._model_loaded = None

    def _check_ultralytics(self) -> bool:
        """Check if Ultralytics YOLO is available."""
        if self._ultralytics_available is not None:
            return self._ultralytics_available
        try:
            import ultralytics
            self._ultralytics_available = True
        except ImportError:
            self._ultralytics_available = False
        return self._ultralytics_available

    def _load_model(self):
        """Load the object detection model."""
        if self._model_loaded is not None:
            return self._model_loaded

        if not self._check_ultralytics():
            self._model_loaded = False
            return False

        try:
            from ultralytics import YOLO
            model_name = self.model or "yolov8n.pt"  # nano model - smallest, fastest
            self._yolo = YOLO(model_name)
            self._model_loaded = True
            logger.info(f"Loaded YOLO model: {model_name}")
        except Exception as e:
            logger.error(f"Failed to load YOLO model: {e}")
            self._model_loaded = False

        return self._model_loaded

    def is_available(self) -> bool:
        """Check if visual grounding is available."""
        return self._check_ultralytics() or True  # Always available with fallback

    def ground(self, image_path: str | Path, query: str | None = None) -> GroundingResult:
        """Perform visual grounding on an image.

        Args:
            image_path: Path to image file
            query: Optional natural language query (e.g., "find the red cup")

        Returns:
            Grounding result
        """
        image_path = Path(image_path)
        result = GroundingResult(image_path=str(image_path))

        if not image_path.exists():
            logger.error(f"Image file not found: {image_path}")
            return result

        # Try YOLO detection
        if self._load_model():
            result = self._detect_with_yolo(image_path, result)
        else:
            result = self._basic_grounding(image_path, result)

        # If query provided, try to find matching object
        if query and result.objects:
            result = self._match_query(result, query)

        # Generate description
        result.description = self._generate_description(result)

        return result

    def _detect_with_yolo(self, image_path: Path, result: GroundingResult) -> GroundingResult:
        """Detect objects using YOLO."""
        try:
            detections = self._yolo(str(image_path))

            for det in detections:
                boxes = det.boxes
                for box in boxes:
                    xyxy = box.xyxy[0].tolist()  # x1, y1, x2, y2
                    conf = float(box.conf[0])
                    cls = int(box.cls[0])
                    label = self._yolo.names[cls]

                    x1, y1, x2, y2 = map(int, xyxy)
                    width = x2 - x1
                    height = y2 - y1
                    center_x = x1 + width // 2
                    center_y = y1 + height // 2
                    area = width * height

                    obj = DetectedObject(
                        label=label,
                        confidence=conf,
                        bbox=(x1, y1, width, height),
                        center=(center_x, center_y),
                        area=area,
                    )
                    result.objects.append(obj)

            # Sort by confidence
            result.objects.sort(key=lambda o: o.confidence, reverse=True)

        except Exception as e:
            logger.error(f"YOLO detection failed: {e}")

        return result

    def _basic_grounding(self, image_path: Path, result: GroundingResult) -> GroundingResult:
        """Basic grounding using image properties only."""
        try:
            from PIL import Image

            with Image.open(image_path) as img:
                width, height = img.size
                # Create a single "whole image" object as fallback
                obj = DetectedObject(
                    label="image",
                    confidence=1.0,
                    bbox=(0, 0, width, height),
                    center=(width // 2, height // 2),
                    area=width * height,
                )
                result.objects.append(obj)

        except Exception as e:
            logger.error(f"Basic grounding failed: {e}")

        return result

    def _match_query(self, result: GroundingResult, query: str) -> GroundingResult:
        """Match query to detected objects."""
        query_lower = query.lower()
        query_words = query_lower.split()

        best_match = None
        best_score = 0

        for obj in result.objects:
            score = 0
            label_lower = obj.label.lower()

            # Exact label match
            if label_lower in query_lower:
                score += 10
            # Word overlap
            for word in query_words:
                if word in label_lower or label_lower in word:
                    score += 5

            if score > best_score:
                best_score = score
                best_match = obj

        if best_match:
            result.focus_object = best_match

        return result

    def _generate_description(self, result: GroundingResult) -> str:
        """Generate a description of the grounded scene."""
        if not result.objects:
            return "No objects detected"

        parts = []

        if result.focus_object:
            obj = result.focus_object
            parts.append(f"Focus: {obj.label} (confidence: {obj.confidence:.2f})")
            x, y, w, h = obj.bbox
            parts.append(f"  Position: x={x}, y={y}, size={w}x{h}")

        # List all objects
        obj_labels = [obj.label for obj in result.objects[:5]]
        parts.append(f"Objects: {', '.join(obj_labels)}")

        if len(result.objects) > 5:
            parts.append(f"  ... and {len(result.objects) - 5} more")

        return ". ".join(parts)

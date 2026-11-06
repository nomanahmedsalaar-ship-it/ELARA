"""OCR (Optical Character Recognition) for VisionEngine.

Free-first implementations:
- TesseractOCR: Offline, local OCR using Tesseract (preferred)
- NullOCR: Zero-network sink for testing/fallback
"""

from __future__ import annotations

import logging
import subprocess
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional

logger = logging.getLogger("elara.vision.ocr")


# ---------------------------------------------------------------------------
# Provider interface
# ---------------------------------------------------------------------------


class OCRProvider(ABC):
    """Abstract base class for OCR providers."""

    @abstractmethod
    def recognize(self, image_path: str | Path) -> str:
        """Extract text from an image.

        Args:
            image_path: Path to image file

        Returns:
            Extracted text
        """
        raise NotImplementedError

    @abstractmethod
    def is_available(self) -> bool:
        """Check if the provider is available."""
        raise NotImplementedError


# ---------------------------------------------------------------------------
# NullOCR - zero-network fallback
# ---------------------------------------------------------------------------


class NullOCR(OCRProvider):
    """Free, zero-network OCR sink used when no real provider is configured."""

    def recognize(self, image_path: str | Path) -> str:
        return ""

    def is_available(self) -> bool:
        return True


# ---------------------------------------------------------------------------
# TesseractOCR - offline local OCR
# ---------------------------------------------------------------------------


class TesseractOCR(OCRProvider):
    """Offline OCR using Tesseract (https://github.com/tesseract-ocr/tesseract).

    Requires the tesseract binary and language data files.
    Free, open-source, runs entirely offline on CPU.
    """

    DEFAULT_LANGUAGES = {
        "en": "eng",
        "ur": "urdu",  # Urdu language pack
        "hi": "hin",
        "multi": "eng+urd+hin",
    }

    def __init__(
        self,
        language: str = "eng",
        oem: int = 3,  # OCR Engine Mode: 3 = Default, 0 = Legacy, 1 = LSTM only, 2 = Legacy + LSTM
        psm: int = 3,  # Page Segmentation Mode: 3 = Fully automatic
        config: str | None = None,
    ) -> None:
        """Initialize Tesseract OCR.

        Args:
            language: Language code(s) for OCR (e.g., 'eng', 'eng+spa')
            oem: OCR Engine Mode
            psm: Page Segmentation Mode
            config: Additional tesseract config string
        """
        self.language = language
        self.oem = oem
        self.psm = psm
        self.config = config
        self._tesseract_path = None
        self._tesseract_available = None

    def _find_tesseract(self) -> str | None:
        """Find tesseract binary in PATH or common locations."""
        import shutil

        path = shutil.which("tesseract")
        if path:
            return path

        # Check common install locations
        for path in [
            Path("/usr/bin/tesseract"),
            Path("/usr/local/bin/tesseract"),
            Path("/opt/homebrew/bin/tesseract"),
        ]:
            if path.exists():
                return str(path)

        return None

    def is_available(self) -> bool:
        """Check if tesseract is installed and language data exists."""
        if self._tesseract_available is not None:
            return self._tesseract_available

        tesseract_path = self._find_tesseract()
        if not tesseract_path:
            self._tesseract_available = False
            return False

        self._tesseract_path = tesseract_path

        # Check if language data exists
        try:
            result = subprocess.run(
                [tesseract_path, "--list-langs"],
                capture_output=True,
                timeout=5,
            )
            available_langs = result.stdout.decode("utf-8", errors="ignore")
            for lang in self.language.split("+"):
                if lang.strip() not in available_langs:
                    logger.warning(f"Tesseract language '{lang}' not found. Available: {available_langs}")
                    # Don't fail - tesseract might still work
            self._tesseract_available = True
        except Exception:
            self._tesseract_available = True  # Assume available if binary exists

        return self._tesseract_available

    def recognize(self, image_path: str | Path) -> str:
        """Extract text from an image using Tesseract.

        Args:
            image_path: Path to image file

        Returns:
            Extracted text
        """
        if not self.is_available():
            logger.error("Tesseract not available. Install with: apt install tesseract-ocr")
            return ""

        image_path = Path(image_path)
        if not image_path.exists():
            logger.error(f"Image file not found: {image_path}")
            return ""

        try:
            cmd = [
                self._tesseract_path,
                str(image_path),
                "stdout",
                "-l", self.language,
                "--oem", str(self.oem),
                "--psm", str(self.psm),
            ]

            if self.config:
                cmd.extend(self.config.split())

            result = subprocess.run(
                cmd,
                capture_output=True,
                timeout=30,
            )

            if result.returncode != 0:
                stderr = result.stderr.decode("utf-8", errors="ignore")
                logger.error(f"Tesseract failed: {stderr}")
                return ""

            return result.stdout.decode("utf-8", errors="ignore").strip()

        except subprocess.TimeoutExpired:
            logger.error("Tesseract timed out")
            return ""
        except Exception as e:
            logger.error(f"OCR failed: {e}")
            return ""

    def recognize_with_confidence(self, image_path: str | Path) -> tuple[str, float]:
        """Extract text with confidence score.

        Args:
            image_path: Path to image file

        Returns:
            Tuple of (text, confidence) where confidence is 0-100
        """
        if not self.is_available():
            return "", 0.0

        image_path = Path(image_path)
        if not image_path.exists():
            return "", 0.0

        try:
            # Use TSV output for confidence data
            cmd = [
                self._tesseract_path,
                str(image_path),
                "stdout",
                "-l", self.language,
                "--oem", str(self.oem),
                "--psm", str(self.psm),
                "tsv",
            ]

            result = subprocess.run(
                cmd,
                capture_output=True,
                timeout=30,
            )

            if result.returncode != 0:
                return "", 0.0

            # Parse TSV output
            lines = result.stdout.decode("utf-8", errors="ignore").strip().split("\n")
            if len(lines) < 2:
                return "", 0.0

            # Header is first line, data follows
            text_parts = []
            confidences = []

            for line in lines[1:]:
                if not line.strip():
                    continue
                parts = line.split("\t")
                if len(parts) >= 12:
                    # TSV columns: level, page_num, block_num, par_num, line_num, word_num, left, top, width, height, conf, text
                    conf = parts[10]
                    text = parts[11]
                    if conf != "-1" and text.strip():
                        try:
                            confidences.append(float(conf))
                            text_parts.append(text)
                        except ValueError:
                            text_parts.append(text)

            avg_conf = sum(confidences) / len(confidences) if confidences else 0.0
            return " ".join(text_parts), avg_conf

        except Exception as e:
            logger.error(f"OCR with confidence failed: {e}")
            return "", 0.0

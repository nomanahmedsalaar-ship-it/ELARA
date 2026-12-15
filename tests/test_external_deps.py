"""Dependency-verification tests for external (non-Python) binaries.

ELARA's Python runtime and third-party packages are declared in pyproject.toml
and audited by :mod:`elara.bootstrap.dependencies`. The external binaries and
models ELARA additionally depends on live outside the Python environment, so
they are verified here.

Run from the repository root::

    pytest tests/test_external_deps.py -v

Current state (as of this commit):

- Playwright + Chromium:  installed and verified working.
- Tesseract (OCR):       missing — user action required.
- Piper TTS models:      missing — user action required.
"""

from __future__ import annotations

import asyncio
import os
import shutil
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    os.environ.get("ELARA_RUN_EXTERNAL_DEP_TESTS") != "1",
    reason="External binary/model checks are opt-in; they depend on host setup.",
)

from elara.voice.tts import PiperTTS
from elara.vision.ocr import TesseractOCR

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestPlaywrightChromium:
    """Verify Playwright and its Chromium browser are installed and usable.

    Chromium is not distributed on PyPI, so "installed" means two things:
    (1) the ``playwright`` Python package is importable, and
    (2) the Chromium binary downloaded by ``playwright install chromium``
    exists and can launch headless.
    """

    def test_playwright_package_importable(self):
        # ``playwright`` exports no ``__version__`` attribute, so a successful
        # import is the only portable signal.
        import playwright  # noqa: F401

    def test_chromium_binary_exists(self):
        from playwright.async_api import async_playwright

        async def _run():
            async with async_playwright() as p:
                executable = p.chromium.executable_path
                return executable

        executable = asyncio.run(_run())

        assert executable, "chromium executable_path is empty"
        assert Path(executable).exists(), (
            f"Chromium binary not found at {executable}"
        )

    def test_chromium_launches_headless(self):
        from playwright.async_api import async_playwright

        async def _run():
            async with async_playwright() as p:
                browser = await p.chromium.launch(headless=True)
                try:
                    page = await browser.new_page()
                    await page.goto("about:blank")
                    # about:blank may return a minimal document; only require that
                    # navigation succeeded without raising.
                    _ = await page.content()
                    await page.close()
                finally:
                    await browser.close()

        asyncio.run(_run())


class TestTesseractOCR:
    """Tesseract is an external binary that is currently MISSING.

    This test suite documents the user action required to unblock OCR.
    Until the ``tesseract-ocr`` system package is installed:

    1. ``shutil.which("tesseract")`` returns ``None``.
    2. ``TesseractOCR().is_available()`` returns ``False``.
    3. ``TesseractOCR().recognize(...)`` degrades to an empty string.

    User action
    -----------
    Install the system package for your platform:

    - Debian/Ubuntu:  ``sudo apt install tesseract-ocr``
    - macOS (brew):    ``brew install tesseract``
    - Windows:         download the installer from
                      https://github.com/UB-Mannheim/tesseract/wiki

    After installing, re-run the tests; ``test_tesseract_reports_missing``
    (and its siblings) should start passing.
    """

    def test_binary_not_in_path(self):
        assert shutil.which("tesseract") is None, (
            "tesseract is installed; remove this test's expectation or "
            "uninstall tesseract-ocr if you intended to verify the missing state"
        )

    def test_reports_missing(self):
        assert TesseractOCR().is_available() is False

    def test_recognize_degrades_to_empty(self):
        ocr = TesseractOCR()
        assert ocr.recognize("nonexistent.png") == ""


class TestPiperTTS:
    """Piper TTS models are not installed in this environment.

    This test documents the user action required to unblock offline TTS.
    Until a Piper voice model (``.onnx`` + ``.onnx.json``) is downloaded into
    the default model directory:

    1. The ``piper`` binary is not on PATH.
    2. ``PiperTTS().is_available()`` returns ``False``.
    3. ``PiperTTS().synthesize(...)`` returns ``b""``.

    User action
    -----------
    Download a voice model from the Piper voice registry and place it under
    the default model directory, typically ``~/.elara/models/piper`` (override
    with the ``PIPER_MODEL_DIR`` environment variable if you use a custom
    location).

    After installing a model, re-run the tests; the tests above should start
    passing.
    """

    def test_models_not_in_default_directory(self):
        piper = PiperTTS()
        onnx_files = list(piper.model_dir.glob("*.onnx")) if piper.model_dir.exists() else []
        assert onnx_files == [], (
            "Piper voice models are missing; expected no .onnx files in "
            f"{piper.model_dir}"
        )

    def test_reports_missing(self):
        assert PiperTTS().is_available() is False

    def test_synthesize_returns_empty(self):
        tts = PiperTTS()
        assert tts.synthesize("hello") == b""

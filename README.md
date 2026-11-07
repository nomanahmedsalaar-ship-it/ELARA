# ELARA

ELARA is a persistent, personal, autonomous AI operating layer.

## Status

Phase 1 — Fresh Foundation

## Architecture

- Core
- Identity
- Personality
- Brain
- Memory
- Agents
- Tools
- Devices
- Events
- API
- Security

## Development

ELARA is being built from a clean foundation.
No legacy project code is reused.

## External Dependencies

Runtime and third-party Python packages are declared in `pyproject.toml`
and auto-verified by `tests/test_external_deps.py` (plus the bootstrap
dependency auditor). The following external tools are not managed by
`pip` and require manual setup:

| Dependency | Purpose | Status | How to install |
|------------|---------|--------|----------------|
| `playwright` + Chromium | Browser automation tools | ✅ Installed & verified | `playwright install chromium` (in the venv) |
| `tesseract-ocr` | Offline OCR (VisionEngine) | ❌ Missing | `sudo apt install tesseract-ocr` (Debian/Ubuntu) |
| Piper voice models | Offline TTS (VoiceEngine) | ❌ Missing | Download a model into `~/.elara/models/piper` |
| `edge-tts` (pip) | Online TTS fallback | ✅ Installed | `pip install edge-tts` |

> OS-specific packages: macOS `brew install tesseract`; Windows the
> [UB-Mannheim installer](https://github.com/UB-Mannheim/tesseract/wiki).

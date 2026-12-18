# ELARA

ELARA is an independent, persistent personal AI assistant platform. Its long-term goal is to provide a model-driven assistant with memory, agents, tools, secure execution, and multiple interfaces without requiring Hermes at runtime.

## Quick start

**Linux / macOS**

```bash
curl -fsSL https://raw.githubusercontent.com/nomanahmedsalaar-ship-it/ELARA/main/install.sh | bash
```

**Windows PowerShell**

```powershell
$installer = Join-Path $env:TEMP "elara-install.ps1"; Invoke-WebRequest "https://raw.githubusercontent.com/nomanahmedsalaar-ship-it/ELARA/main/install.ps1" -OutFile $installer; & $installer -Yes
```

The current release requires Python 3.14.x and Git. See [the installation guide](docs/installation.md) for optional voice/vision setup, configuration, current upgrade limitations, and uninstall details.

For hosted deployments and first-run Google OAuth/admin/provider setup, see the [deployment guide](docs/deployment.md).

## Current status

ELARA is in the foundation and installer-hardening phase. Installer support is being verified on Linux, macOS, and Windows. Core assistant and agent capabilities are under active development; do not treat every listed architecture area as release-ready.

## Architecture areas

- Core runtime and lifecycle
- Identity and personality
- Model providers and brain
- Persistent memory and context
- Agents and task execution
- Tools and approval controls
- Device and messaging interfaces
- API and events
- Security guardian and audit logging

## Optional components

- **Voice:** `--with-voice` installs the Piper TTS runtime (pinned to the compatible 1.x API) and downloads the default English voice model.
- **Vision/OCR:** `--with-vision` installs the Python OCR integration and provisions or detects the Tesseract executable according to platform support.
- **WhatsApp:** available as an optional Python dependency; pairing and runtime setup are separate from the core installer.
- **Browser automation:** browser dependencies are not installed by the core installer and require separate setup.

## Development

Python runtime dependencies are declared in `pyproject.toml`. Installer and platform checks are maintained under `.github/workflows/`.

See [ROADMAP.md](ROADMAP.md) for milestone goals and acceptance gates. See [docs/installation.md](docs/installation.md) for supported install commands and current platform behavior.

# ELARA Installation Guide

## One-Line Installers (Recommended)

### Linux / macOS
```bash
# Standard install
curl -fsSL https://raw.githubusercontent.com/skullbrands/Elara/main/install.sh | bash

# Non-interactive with voice + vision
curl -fsSL https://raw.githubusercontent.com/skullbrands/Elara/main/install.sh | bash -s -- --yes --with-voice --with-vision

# Custom install directory
curl -fsSL https://raw.githubusercontent.com/skullbrands/Elara/main/install.sh | bash -s -- --install-dir ~/elara --bin-dir ~/bin
```

### Windows (PowerShell)
```powershell
# Standard install
irm https://raw.githubusercontent.com/skullbrands/Elara/main/install.ps1 | iex

# Non-interactive with voice + vision
irm https://raw.githubusercontent.com/skullbrands/Elara/main/install.ps1 | iex -Yes -WithVoice -WithVision

# Custom install directory
irm https://raw.githubusercontent.com/skullbrands/Elara/main/install.ps1 | iex -InstallDir "C:\elara" -BinDir "C:\bin"
```

### Windows (Command Prompt)
```cmd
powershell -c "irm https://raw.githubusercontent.com/skullbrands/Elara/main/install.ps1 | iex"
```

---

## What Gets Installed

| Component | Location |
|-----------|----------|
| ELARA application | `~/.local/share/elara` (Linux/macOS) / `%LOCALAPPDATA%\elara` (Windows) |
| Binary wrapper | `~/.local/bin/elara` (Linux/macOS) / `%USERPROFILE%\.local\bin\elara.bat` (Windows) |
| Virtual environment | `<install-dir>/.venv` |
| Data / Logs / Models | `~/.local/share/elara/` / `%LOCALAPPDATA%\elara\` |
| Shell integration | `~/.bashrc`, `~/.zshrc`, or PowerShell profile |

---

## Options

| Flag | Description |
|------|-------------|
| `--yes` / `-Yes` | Non-interactive mode (assume yes) |
| `--with-voice` / `-WithVoice` | Download Piper TTS voice models (~50MB) |
| `--with-vision` / `-WithVision` | Install Tesseract OCR support |
| `--skip-system-deps` / `-SkipSystemDeps` | Skip system package installation |
| `--skip-shell-rc` / `-SkipShellRc` | Don't modify shell RC files |
| `--uninstall` / `-Uninstall` | Completely remove ELARA |
| `--install-dir` / `-InstallDir` | Custom installation directory |
| `--bin-dir` / `-BinDir` | Custom binary directory |
| `--branch` / `-Branch` | Git branch to install (default: main) |

---

## Post-Installation

### Linux / macOS
```bash
# Restart shell or source RC file
source ~/.bashrc   # or ~/.zshrc, ~/.config/fish/config.fish

# Start ELARA
elara start

# Check status
elara status

# Stop server
elara stop
```

### Windows
```powershell
# Restart PowerShell or reload profile
. $PROFILE

# Start ELARA
elara start

# Or double-click: %LOCALAPPDATA%\elara\start_elara.bat
```

---

## Optional Components

### Voice (Piper TTS)
- Downloads English voice model (~50MB)
- Enable with `--with-voice` / `-WithVoice`
- Models stored in `~/.local/share/elara/models/piper/`

### Vision (Tesseract OCR)
- Requires system package: `tesseract-ocr` (Linux), `tesseract` (macOS/Windows)
- Enable with `--with-vision` / `-WithVision`
- Python package: `pytesseract`

---

## Updating

```bash
# Re-run installer (idempotent, preserves data)
curl -fsSL https://raw.githubusercontent.com/skullbrands/Elara/main/install.sh | bash

# Or use built-in command (after installation)
elara self-update
```

---

## Uninstalling

```bash
# Linux/macOS
curl -fsSL https://raw.githubusercontent.com/skullbrands/Elara/main/install.sh | bash -s -- --uninstall

# Windows
irm https://raw.githubusercontent.com/skullbrands/Elara/main/install.ps1 | iex -Uninstall
```

This removes:
- Installation directory
- Binary wrappers
- Data directory (`~/.local/share/elara` / `%LOCALAPPDATA%\elara`)
- PATH entries from shell RC files

---

## Alternative Installation Methods

### pipx (isolated environment)
```bash
pipx install git+https://github.com/skullbrands/Elara.git
```

### uv (fast, modern)
```bash
uv tool install git+https://github.com/skullbrands/Elara.git
```

### Docker
```bash
docker run -d --name elara \
  -v ~/.local/share/elara:/data \
  -p 8001:8001 \
  ghcr.io/salaar/elara:latest
```

### From Source (Development)
```bash
git clone https://github.com/skullbrands/Elara.git
cd ELARA
python -m venv .venv
source .venv/bin/activate
pip install -e .
```

---

## Troubleshooting

### "Python 3.11+ not found"
Install Python 3.11 or later:
- Ubuntu/Debian: `sudo apt install python3.11 python3.11-venv`
- Fedora: `sudo dnf install python3.11`
- macOS: `brew install python@3.11`
- Windows: `choco install python@3.11` or download from python.org

### "Command 'elara' not found"
Add the bin directory to your PATH:
```bash
# Linux/macOS
export PATH="$HOME/.local/bin:$PATH"
# Add to ~/.bashrc or ~/.zshrc permanently

# Windows PowerShell
$env:Path += ";$env:USERPROFILE\.local\bin"
# Add to PowerShell profile permanently
```

### "Tesseract not found"
```bash
# Ubuntu/Debian
sudo apt install tesseract-ocr

# Fedora
sudo dnf install tesseract

# macOS
brew install tesseract

# Windows
choco install tesseract
```

### Permission Errors (Windows)
Run PowerShell as Administrator for Chocolatey installations.

### ELARA Server Won't Start
Check logs: `~/.local/share/elara/logs/` or `%LOCALAPPDATA%\elara\logs\`

Common issues:
- Port 8001 already in use → `elara stop` then `elara start`
- Database locked → remove `~/.local/share/elara/data/elara.db`
- Missing dependencies → re-run installer with `--with-voice --with-vision`

---

## Security

The installer scripts are served from GitHub's raw.githubusercontent.com CDN over HTTPS. Each commit has an immutable SHA. For additional verification:

```bash
# Download and inspect before running
curl -fsSL https://raw.githubusercontent.com/skullbrands/Elara/main/install.sh -o install.sh
cat install.sh  # Review
bash install.sh
```

---

## Support

- Issues: https://github.com/skullbrands/Elara/issues
- Discussions: https://github.com/skullbrands/Elara/discussions
- Documentation: https://github.com/skullbrands/Elara/tree/main/docs
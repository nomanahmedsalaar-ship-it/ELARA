# ELARA installation guide

ELARA supports installation on Linux, macOS, and Windows. The current installer requires **Python 3.14.x** and **Git**.

## Requirements

- Linux: a supported package manager (APT, DNF, Pacman, Zypper, or APK), Python 3.14.x, and Git.
- macOS: Python 3.14.x and Git. Homebrew is used by the installer when system dependencies are requested.
- Windows 10/11: Python 3.14.x and Git. The PowerShell installer can use WinGet to install missing dependencies when available.

Check the versions before installing:

```bash
python3.14 --version
git --version
```

On Windows PowerShell:

```powershell
python --version
git --version
```

## Install

### Linux

```bash
curl -fsSL https://raw.githubusercontent.com/nomanahmedsalaar-ship-it/ELARA/main/install.sh | bash
```

Non-interactive install:

```bash
curl -fsSL https://raw.githubusercontent.com/nomanahmedsalaar-ship-it/ELARA/main/install.sh | bash -s -- --yes
```

### macOS

```bash
curl -fsSL https://raw.githubusercontent.com/nomanahmedsalaar-ship-it/ELARA/main/install.sh | bash
```

If dependencies are already installed, add `--skip-system-deps`. The installer supports `--skip-shell-rc` to avoid editing shell startup files.

### Windows PowerShell

```powershell
$installer = Join-Path $env:TEMP "elara-install.ps1"
Invoke-WebRequest "https://raw.githubusercontent.com/nomanahmedsalaar-ship-it/ELARA/main/install.ps1" -OutFile $installer
& $installer -Yes
```

If Git and Python 3.14 are already installed, add `-SkipSystemDeps`.

## Verify

Open a new terminal after installation if the installer updated PATH, then run:

```text
elara --help
elara status
```

A new installation is not started or initialized yet. In that state, `elara status` may return exit code `2`; this is the expected fresh-install state, not an installer failure. The installer also verifies that the Python package can be imported.

On Windows, use the `elara.cmd` launcher in the installer's bin directory, or open a new PowerShell window after PATH is updated.

## Optional components

- `--with-voice` installs the optional voice dependencies and Piper TTS runtime/model on Linux and macOS.
- `--with-vision` installs the Python OCR integration. A Tesseract executable is also required for OCR; install it using your operating system's package manager if it is not already present.
- WhatsApp pairing and browser automation have additional runtime/setup requirements and are not configured by the base installer.

Linux/macOS example:

```bash
bash install.sh --yes --with-voice --with-vision
```

Windows example:

```powershell
.\install.ps1 -Yes -WithVoice -WithVision
```

## Upgrade

Re-run the installer using the same install directory and branch. If the existing installation is a clean Git checkout, the installer fetches the selected branch and performs a fast-forward-only update before refreshing the Python environment and package.

Linux/macOS:

```bash
bash install.sh --yes
```

Windows PowerShell:

```powershell
.\install.ps1 -Yes
```

If the install directory contains local Git changes, the installer stops rather than overwriting them. Back up or commit those changes before retrying. Keep a separate backup of important user data before upgrading.

## Uninstall

Linux/macOS:

```bash
bash install.sh --yes --uninstall
```

Windows PowerShell:

```powershell
.\install.ps1 -Yes -Uninstall
```

Uninstall removes the application checkout and launcher. The Windows installer explicitly preserves user data outside the install directory. The Unix installer also removes `$HOME/.local/share/elara`; review and back up that directory before uninstalling, especially when using a custom install directory.

## Custom locations and troubleshooting

The Unix installer accepts `--install-dir DIR` and `--bin-dir DIR`. It also accepts `--branch BRANCH`, `--verbose`, and `--help`. Set `ELARA_PYTHON` to select a specific Python executable.

The Windows installer accepts `-InstallDir`, `-BinDir`, `-Branch`, `-SkipSystemDeps`, and `-Help`.

If Python is missing or the wrong version is selected, install Python 3.14.x and ensure it is available on PATH. On Windows, open a new PowerShell window after installing Git or Python. For Unix installer diagnostics, rerun with `--verbose`. Do not delete an existing install directory to work around an update error: first preserve local changes and user data.

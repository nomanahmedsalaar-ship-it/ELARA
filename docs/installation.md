# ELARA installation guide

ELARA supports installation on Linux, macOS, and Windows. The application requires **Python 3.14.x** and **Git**; on Windows, the installer can install both automatically through WinGet.

## Requirements

- Linux: a supported package manager (APT, DNF, Pacman, Zypper, or APK), Python 3.14.x, and Git.
- macOS: Python 3.14.x and Git. Homebrew is used by the installer when system dependencies are requested.
- Windows 10/11: WinGet is recommended for automatic installation of Git and Python 3.14.x. If both are already installed, the installer reuses them.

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

Fresh Windows 10/11 par PowerShell mein sirf yeh command chalayein:

```powershell
irm https://raw.githubusercontent.com/nomanahmedsalaar-ship-it/ELARA/main/install.ps1 | iex
```

Installer missing Git aur Python 3.14.x ko WinGet se install karne ki koshish karega, current PowerShell session ka PATH refresh karega, phir ELARA aur uski Python dependencies install aur verify karega. Aap se installation ki confirmation li jayegi. Agar Git aur Python pehle se installed hain to installer unhein reuse karega.

Agar WinGet Windows ke Lite/custom edition mein maujood nahi hai, installer required dependency aur uski wajah clearly batayega; aise system ke liye standalone bootstrap fallback abhi supported nahi hai.

## Verify

After installation, run the following in PowerShell (open a new terminal only if Windows does not pick up the updated PATH):

```text
elara --help
elara status
```

A new installation is not started or initialized yet. In that state, `elara status` may return exit code `2`; this is the expected fresh-install state, not an installer failure. The installer also verifies that the Python package can be imported.

On Windows, use the `elara.cmd` launcher in the installer's bin directory. The installer also updates PATH in the current PowerShell session when possible.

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

## Application and data locations

The application checkout is kept separate from persistent user data so that uninstalling or replacing application files cannot erase databases, configuration, WhatsApp sessions, or logs by deleting the install directory.

- Linux/macOS application: `~/.local/opt/elara` by default.
- Linux data: `~/.local/share/elara` by default (or `$XDG_DATA_HOME/elara`).
- macOS data: `~/Library/Application Support/ELARA` by default.
- Windows application: `%LOCALAPPDATA%\\Programs\\ELARA\\app` by default.
- Windows data: `%LOCALAPPDATA%\\ELARA` by default.

Older Unix installations may have used `~/.local/share/elara` for both application and data. The installer now refuses to uninstall overlapping paths rather than risk deleting user data. Back up and migrate legacy installations before removing that directory.

## Upgrade

Automatic in-place upgrades are currently disabled on both Windows and Linux. The installer deliberately refuses to run when the application install directory already exists; this prevents overwriting an existing installation without a verified backup and rollback process.

For now, do not rerun the installer over an existing installation and do not delete the application or data directories as a workaround. A safe upgrade/migration procedure will be documented when transactional backup, verification, and rollback are implemented. Back up important ELARA data before any manual migration.

## Fresh reinstall

A separate fresh installation requires a new, empty application install directory. Keep the persistent data directory untouched. If you need to replace an existing installation, first make a verified backup of both the application configuration and persistent data, then follow a separately documented migration procedure; do not assume the installer migrates old data automatically.

## Uninstall

Linux/macOS:

```bash
bash install.sh --yes --uninstall
```

Windows PowerShell:

```powershell
.\install.ps1 -Yes -Uninstall
```

Uninstall removes only the application checkout and launcher. Persistent user data is preserved. If the install directory overlaps the data directory, the Unix installer refuses to proceed and reports that a backup/migration is required. Never manually delete the legacy `~/.local/share/elara` directory until its user data has been migrated and verified.

## Custom locations and troubleshooting

The Unix installer accepts `--install-dir DIR` and `--bin-dir DIR`. It also accepts `--branch BRANCH`, `--verbose`, and `--help`. Set `ELARA_PYTHON` to select a specific Python executable.

The Windows installer accepts `-InstallDir`, `-BinDir`, `-Branch`, `-SkipSystemDeps`, and `-Help`.

If Python is missing or the wrong version is selected, install Python 3.14.x and ensure it is available on PATH. On Windows, open a new PowerShell window after installing Git or Python. For Unix installer diagnostics, rerun with `--verbose`. Do not delete an existing install directory to work around an update error: first preserve local changes and user data.

# ELARA Installation Guide

ELARA is an independent Python-based assistant platform. The installer sets up the application and its isolated virtual environment. An AI provider must be configured separately before ELARA can generate model responses.

## Requirements

- Python **3.14.x** (required by the current package metadata).
- Git.
- Internet access during installation.
- Linux: a supported package manager (apt, dnf, pacman, zypper, or apk) is used for system dependencies when available.
- macOS: Homebrew is recommended for system dependencies.
- Windows: install Python 3.14 and Git, and ensure both are available on PATH.

## Linux

Run the installer:

\`\`\`bash
curl -fsSL https://raw.githubusercontent.com/nomanahmedsalaar-ship-it/ELARA/security/p0-milestone/install.sh | bash
\`\`\`

Optional components:

\`\`\`bash
curl -fsSL https://raw.githubusercontent.com/nomanahmedsalaar-ship-it/ELARA/security/p0-milestone/install.sh | bash -s -- --yes --with-voice --with-vision
\`\`\`

The voice option installs the speech dependencies used by WhatsApp voice notes (Faster-Whisper for transcription, Edge TTS for speech synthesis, and a bundled FFmpeg runtime) and also installs the Piper runtime and downloads its configured offline voice model. The first Faster-Whisper use downloads its selected model, so allow time and disk space for that initial setup. The vision option installs the Python OCR integration and requires the Tesseract system executable.

For WhatsApp voice-note replies, install ELARA with `--with-voice`. Incoming voice notes are transcribed, sent through the member's isolated ELARA Core, and answered as WhatsApp push-to-talk voice notes when TTS is available. Ordinary text messages continue to receive text replies. Incoming WhatsApp voice-note media is limited to 15 MiB per message; oversized or unavailable voice notes are rejected with a retry/text fallback message, and temporary voice-note files are removed after processing.

WhatsApp reply delivery progress is stored in a small SQLite database under the worker media directory (`delivery_progress.sqlite3`), retaining hashed event identifiers and chunk indexes only. If a send call fails after WhatsApp may already have accepted it, ELARA marks that chunk as outcome-uncertain and skips it on automatic retry to avoid a duplicate. This is an at-most-once safety trade-off: that individual reply chunk may need manual follow-up if WhatsApp did not actually deliver it. Records expire after one hour and are capped at 512 events. This does not provide a WhatsApp-side exactly-once guarantee.\n\nCompact WhatsApp webhook responses are also cached per account in `webhook_idempotency.sqlite3` under that account's media directory. The cache stores a SHA-256 event identifier derived from the chat ID plus message ID, and response JSON (not the raw chat or message identifiers). This prevents a reused provider message ID in another chat from colliding. The cache is limited to 128 events and five minutes, and allows a retry after an ELARA process restart to reuse the previous compact response without invoking the model again. Voice replies are stored separately as account-private MP3 sidecar files (maximum 15 MiB each, restrictive file permissions) while the database stores only the hashed event key and sidecar filename. Sidecars are pruned to the same five-minute/128-event window. Invalid, missing, or oversized audio is not restored; delivery progress still provides the separate at-most-once send protection.

WhatsApp account auto-start is opt-in: starting a member's worker records that choice in `whatsapp_opt_ins.sqlite3` under `ELARA_DATA_DIR`; pressing Stop removes the opt-in. On ELARA server startup, opted-in accounts are provisioned again with fresh worker access/verification tokens while reusing their account-specific Neonize session database and media directory. The opt-in database stores account identifiers only (no worker tokens) and uses private directory/file permissions. If a member's central AI provider is not configured or a worker cannot start, ELARA continues starting and records a recovery warning; that account can be started again from the dashboard.

Default paths:
- Application and virtual environment: ~/.local/share/elara
- Launcher: ~/.local/bin/elara
- Runtime data: ~/.local/share/elara (data subdirectories are created by the application)

If the installer cannot add the launcher directory to your shell PATH, add this line to your shell profile:

\`\`\`bash
export PATH="$HOME/.local/bin:$PATH"
\`\`\`

## macOS

Install Homebrew first, then run the same Bash installer:

\`\`\`bash
curl -fsSL https://raw.githubusercontent.com/nomanahmedsalaar-ship-it/ELARA/security/p0-milestone/install.sh | bash
\`\`\`

The installer uses Homebrew when it needs to install supported system dependencies.

## Windows

Install Python 3.14 and Git, then open PowerShell:

\`\`\`powershell
$installer = Join-Path $env:TEMP "elara-install.ps1"; Invoke-WebRequest "https://raw.githubusercontent.com/nomanahmedsalaar-ship-it/ELARA/security/p0-milestone/install.ps1" -OutFile $installer; & $installer -Yes -WithVoice -WithVision
\`\`\`

Default paths:
- Application and virtual environment: %LOCALAPPDATA%\ELARA
- Launcher: %LOCALAPPDATA%\Programs\ELARA\bin\elara.cmd

Add the launcher's bin directory to your user PATH if it is not already available. Optional voice and vision provisioning is available with the -WithVoice and -WithVision switches. The vision feature also requires the native Tesseract executable to be installed; the installer checks PATH and the standard Program Files installation location.

## First run

After installation, open a new terminal (or activate the virtual environment directly) and run:

\`\`\`bash
elara --help
elara doctor
elara onboard
elara start
elara status
\`\`\`

On Windows, use elara.cmd from the installer's bin directory, or add that directory to PATH.

A newly installed ELARA instance is expected to report the server as stopped until it is started and initialized. In that fresh state, elara status returns exit code 2 to indicate that the service is not healthy/running yet; this is not an installer failure.

## Configuration

Use the onboarding flow to configure a supported AI provider. Keep provider credentials in the supported secure configuration/keyring path; do not commit secrets to the repository or place them in shared logs.

## Update and uninstall

Linux/macOS:

\`\`\`bash
# Update by re-running the installer
curl -fsSL https://raw.githubusercontent.com/nomanahmedsalaar-ship-it/ELARA/security/p0-milestone/install.sh | bash

# Remove the application installation
curl -fsSL https://raw.githubusercontent.com/nomanahmedsalaar-ship-it/ELARA/security/p0-milestone/install.sh | bash -s -- --yes --uninstall
\`\`\`

Windows:

\`\`\`powershell
& $installer -Yes -Uninstall
\`\`\`

On Linux/macOS, the current Bash uninstaller removes the application and runtime data under ~/.local/share/elara; back up anything important there before uninstalling. Downloaded Piper models under ~/.elara/models/piper are outside that directory and are not removed. The Windows uninstaller preserves user data outside the application directory.

## Troubleshooting

- **Python version rejected:** verify python --version (Windows) or python3 --version (Linux/macOS) reports 3.14.x.
- **Git not found:** install Git and ensure it is on PATH, then rerun the installer.
- **elara command not found:** add the installer's bin directory to PATH and open a new terminal.
- **Status reports stopped:** run elara start, then elara status again.
- **Provider unavailable:** complete onboarding and verify the configured provider endpoint and credentials.


## Personal account backup and restore

Each signed-in member can create an encrypted backup of their own account data through the authenticated API:

- `GET /v1/account/backup/inventory` returns file count and byte count only; it never returns file contents.
- `POST /v1/account/backup` with JSON `{"passphrase":"your-long-backup-passphrase"}` downloads an encrypted `.elarabk` archive.
- `POST /v1/account/backup/restore` accepts the encrypted archive as the raw request body and the same passphrase in the `X-Backup-Passphrase` header.

Use a unique passphrase of at least 12 characters and keep it somewhere safe; ELARA cannot recover it. Restore is restricted to the currently authenticated account, rejects backups encrypted for another account, and never overwrites an existing account data directory. Restore into a fresh account workspace or after an administrator has safely prepared an empty one. The current backup scope is the account's hashed `ELARA_DATA_DIR/users/<account-hash>` directory. It intentionally excludes the central provider vault, account database, global WhatsApp opt-in registry, and shared system data. This is local encrypted archive groundwork; Google Drive upload/sync is not implemented yet.

## Safe account deletion preparation

Administrators can inspect a metadata-only deletion preview with `GET /v1/admin/users/deletion-preview?email=member@example.com`. It reports the account status, personal-data file count/size, and whether its WhatsApp runtime or auto-start opt-in is active; it does not expose chat or file contents.

To block an account before any irreversible action, use `POST /v1/admin/users/prepare-deletion` with `{"email":"member@example.com"}`. This marks the account `deletion_pending`, revokes existing sessions, and attempts to stop its WhatsApp worker and disable auto-start. The personal data is deliberately preserved. A cleanup failure leaves the account blocked and reports that WhatsApp cleanup needs retry. **This is preparation only: no account files or database records are purged by this endpoint.** Irreversible deletion requires a separate explicit confirmation workflow and is not yet available.

## Home Wi-Fi / LAN access

The ELARA server binds to all network interfaces by default so other devices on the same trusted home network can open the dashboard. Find the server computer's private IPv4 address (for example, with `ip -4 addr` on Linux), then open `http://SERVER-LAN-IP:8000/ui/` from a phone, tablet, or computer connected to the same Wi-Fi. On startup, ELARA also attempts to detect the primary private IPv4 address and prints the dashboard URL in the server log; if the computer has multiple network adapters, confirm that the printed address belongs to the intended Wi-Fi network.

- Keep Google OAuth and SMTP configured before inviting family members. Google OAuth redirect URIs must match the configured callback exactly; for non-localhost browser origins, use a trusted HTTPS hostname/certificate or a supported secure reverse proxy. A plain private-IP HTTP origin may be rejected by Google.
- Do not configure router port forwarding for port 8000. ELARA is intended to be reachable only on a trusted LAN unless you deliberately deploy a properly secured HTTPS gateway.
- To restrict ELARA to the server computer only, set `ELARA_HOST=127.0.0.1` before starting the service.
- All dashboard/API access remains subject to Google sign-in, email OTP, and account approval. LAN access does not bypass authentication. Administrators can manage members from Settings → Manage accounts. Disabling an account increments its token version, so existing tokens are rejected on subsequent HTTP requests and new WebSocket connections. Active WebSocket sessions recheck authorization at least every 15 seconds and close after revocation. After re-enabling, the member must sign in again.

## Development and project plan

See [ROADMAP.md](../ROADMAP.md) for the milestone plan and acceptance gates. See [README.md](../README.md) for the current project overview.

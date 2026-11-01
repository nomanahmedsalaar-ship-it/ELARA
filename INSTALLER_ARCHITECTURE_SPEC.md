# ELARA One-Command Installer Architecture Specification

**Version:** 0.1.0  
**Date:** 2026-10-30  
**Status:** Design only — not implemented

---

## Table of Contents

1. [Overview](#1-overview)
2. [Windows Install Workflow (install.ps1)](#2-windows-install-workflow-installps1)
3. [Install Profiles](#3-install-profiles)
4. [Update Workflow](#4-update-workflow)
5. [Repair Workflow](#5-repair-workflow)
6. [Rollback Workflow](#6-rollback-workflow)
7. [Uninstall Workflow](#7-uninstall-workflow)
8. [Linux Strategy (install.sh)](#8-linux-strategy-installsh)
9. [macOS Strategy (install.sh)](#9-macos-strategy-installsh)
10. [CLI Command Reference](#10-cli-command-reference)
11. [Distribution](#11-distribution)
12. [Directory Layout](#12-directory-layout)
13. [Security Considerations](#13-security-considerations)

---

## 1. Overview

ELARA is a Python-based personal AI operating layer (PyInstaller-packaged, Python 3.14, FastAPI backend, Bio-Cell architecture). The installer targets a one-command experience:

```
# Windows
iwr -useb https://github.com/elara-ai/elara/releases/latest/download/install.ps1 | iex

# Linux / macOS
curl -fsSL https://github.com/elara-ai/elara/releases/latest/download/install.sh | bash
```

The installer is a thin bootstrap script that:
- Downloads a signed, versioned archive from GitHub Releases
- Performs system checks, dependency resolution, and installation
- Registers the `elara` CLI, optionally installs a background service
- Supports update, repair, rollback, and uninstall operations

---

## 2. Windows Install Workflow (install.ps1)

### 2.1 Flow Diagram

```
┌──────────────────────────────────────────────────────────┐
│                 install.ps1 entry                         │
├──────────────────────────────────────────────────────────┤
│                                                          │
│  1. SYSTEM CHECK                                        │
│     ├─ OS version >= Windows 10 (1809+) / Server 2019   │
│     ├─ PowerShell >= 5.1                                │
│     ├─ Disk space >= 2 GB (Basic) / 4 GB (Full)         │
│     └─ Admin elevation check (Service install requires) │
│                                                          │
│  ▼                                                      │
│  2. DOWNLOAD ARTIFACT                                   │
│     ├─ Fetch latest release JSON from GitHub API         │
│     ├─ Download elara-{version}-windows-amd64.zip        │
│     ├─ Verify SHA-256 against release asset              │
│     └─ Extract to temp staging dir                       │
│                                                          │
│  ▼                                                      │
│  3. DEPENDENCY CHECK                                    │
│     ├─ Python 3.14 detection (registry + PATH)           │
│     ├─ .NET 8 runtime (for optional Windows Service)     │
│     └─ Node.js 18+ (Full profile: browser tools)         │
│     └─ [auto-install missing deps if --auto-deps]        │
│                                                          │
│  ▼                                                      │
│  4. CORE INSTALL                                        │
│     ├─ Copy binaries to install dir                      │
│     │  (C:\ProgramData\ELARA\v{version}\)               │
│     ├─ Create Python venv inside install dir             │
│     │  (.venv\, pip install pyproject.toml deps)         │
│     └─ Symlink elara.exe → current version               │
│                                                          │
│  ▼                                                      │
│  5. DATABASE INIT                                       │
│     ├─ Create SQLite schema at:                          │
│     │  %LOCALAPPDATA%\ELARA\data\elara.db               │
│     ├─ Run migrations (if upgrading from prior version)  │
│     └─ Seed identity table with device fingerprint       │
│                                                          │
│  ▼                                                      │
│  6. TOOL REGISTRATION                                   │
│     ├─ Register built-in tools (file, terminal, browser) │
│     └─ Detect optional tools (Ollama, YouTube API)       │
│                                                          │
│  ▼                                                      │
│  7. PROVIDER CONFIG                                     │
│     ├─ Prompt for API keys (Google Gemini, Ollama URL)   │
│     ├─ Write to encrypted config:                        │
│     │  %LOCALAPPDATA%\ELARA\config\providers.json        │
│     └─ [skip with --headless, defer to `elara config`]   │
│                                                          │
│  ▼                                                      │
│  8. CREDENTIAL SETUP                                    │
│     ├─ Store API keys in Windows Credential Manager      │
│     │  (keychain: ELARA_GEMINI_API_KEY, etc.)            │
│     └─ Fallback: encrypted file (DPAPI) if no cred mgr  │
│                                                          │
│  ▼                                                      │
│  9. BACKGROUND SERVICE                                  │
│     ├─ Option A: Windows Service (requires admin)        │
│     │  - nssm / sc.exe register elara-server.exe         │
│     │  - Auto-start, restart on failure                  │
│     ├─ Option B: Scheduled Task (no admin)               │
│     │  - schtasks /create ELARA_Server                   │
│     │  - Run at logon, hidden                            │
│     └─ Skip with --no-service                            │
│                                                          │
│  ▼                                                      │
│  10. CLI INSTALL (PATH REGISTRATION)                     │
│      ├─ Create elara.cmd shim at:                        │
│      │  %LOCALAPPDATA%\Microsoft\WindowsApps\elara.cmd  │
│      │  (or user-writable dir on PATH)                   │
│      └─ Verify: elara --version                          │
│                                                          │
│  ▼                                                      │
│  11. HEALTH CHECKS                                      │
│      ├─ `elara status` — service reachable?              │
│      ├─ `elara doctor` — all dependencies green?         │
│      ├─ Database migration status                        │
│      └─ Print summary: OK / WARNING / ERROR              │
│                                                          │
│  ▼                                                      │
│  12. CLEANUP                                            │
│      └─ Remove staging directory, temp files             │
│                                                          │
└──────────────────────────────────────────────────────────┘
```

### 2.2 install.ps1 Entry Script (thin bootstrap)

The `install.ps1` hosted at the release URL is ~200 lines:

```powershell
# install.ps1 — ELARA Windows Bootstrap
# Usage: iwr -useb <url>/install.ps1 | iex
#
# Parameters:
#   -Profile {basic|full|developer}     default: full
#   -InstallDir <path>                  default: C:\ProgramData\ELARA
#   -AutoDeps                           auto-install Python, .NET, Node
#   -NoService                          skip background service
#   -Headless                           skip interactive prompts
#   -Channel {stable|beta}             default: stable

param(
    [ValidateSet("basic","full","developer")]
    [string]$Profile = "full",
    [string]$InstallDir = "$env:PROGRAMDATA\ELARA",
    [switch]$AutoDeps,
    [switch]$NoService,
    [switch]$Headless,
    [ValidateSet("stable","beta")]
    [string]$Channel = "stable"
)

# 1. System check
# 2. Download + verify artifact
# 3. Invoke the bundled install.ps1 from the release archive
#    (the hosted script delegates to the versioned one)
```

The actual logic lives in `scripts/install/install_windows.ps1` inside the release archive — the hosted `install.ps1` only fetches and delegates.

---

## 3. Install Profiles

| Feature | Basic | Full | Developer |
|---------|-------|------|-----------|
| Core engine (ELARA binary) | ✅ | ✅ | ✅ |
| CLI (`elara`) | ✅ | ✅ | ✅ |
| SQLite database + migrations | ✅ | ✅ | ✅ |
| Provider config wizard | ✅ | ✅ | ✅ |
| Background service | ✅ | ✅ | ✅ |
| Python venv with runtime deps | ✅ | ✅ | ✅ |
| Browser tool (Chromium) | ❌ | ✅ | ✅ |
| YouTube API tools | ❌ | ✅ | ✅ |
| Ollama/Magnitude detection | ❌ | ✅ | ✅ |
| Source code | ❌ | ❌ | ✅ |
| SDK / API reference docs | ❌ | ❌ | ✅ |
| Test suite | ❌ | ❌ | ✅ |
| Build toolchain (PyInstaller) | ❌ | ❌ | ✅ |
| Pre-commit hooks | ❌ | ❌ | ✅ |
| Disk estimate | ~500 MB | ~1.5 GB | ~3 GB |

Profile selection flows into every downstream operation (update preserves the profile, repair respects it, uninstall removes only what the profile installed).

---

## 4. Update Workflow

```
┌──────────────────────────────────────────────────────────┐
│                   Update Workflow                         │
├──────────────────────────────────────────────────────────┤
│                                                          │
│  elara update  (or `install.ps1 -Update`)                │
│                                                          │
│  1. CHECK AVAILABLE                                     │
│     ├─ GET https://api.github.com/repos/elara-ai/       │
│     │          elara/releases/latest                     │
│     ├─ Compare tag (semver) against local version        │
│     └─ If current: print "Already up to date"            │
│                                                          │
│  2. DOWNLOAD                                            │
│     ├─ Fetch elara-{new}-windows-amd64.zip               │
│     ├─ Verify SHA-256                                   │
│     └─ Extract to staging dir                           │
│                                                          │
│  3. STOP SERVICES                                       │
│     ├─ `sc stop ELARA_Server` (if service)              │
│     └─ Kill elara processes gracefully (SIGTERM, 10s)    │
│                                                          │
│  4. BACKUP                                              │
│     ├─ Copy current version dir to:                     │
│     │  %ProgramData%\ELARA\v{old}\ → v{old}.bak         │
│     └─ Record backup path in elara-update-state.json    │
│                                                          │
│  5. INSTALL NEW VERSION                                 │
│     ├─ Copy new binaries to v{new}\                     │
│     ├─ Recreate venv with updated dependencies           │
│     ├─ Run database migrations                          │
│     ├─ Update CLI shim to point at v{new}               │
│     └─ Preserve user data:                              │
│        └─ %LOCALAPPDATA%\ELARA\data\ (untouched)        │
│        └─ %LOCALAPPDATA%\ELARA\config\ (merged)         │
│                                                          │
│  6. VERIFY                                              │
│     ├─ `elara --version` returns expected version        │
│     ├─ `elara status` reports healthy                    │
│     └─ Database query: SELECT 1 succeeds                 │
│                                                          │
│  7. ROLLBACK ON FAILURE                                 │
│     ├─ If any verify step fails:                        │
│     │  ├─ Restore v{old}.bak → v{old}\                  │
│     │  ├─ Re-link CLI shim to v{old}                    │
│     │  ├─ Restart service at v{old}                     │
│     │  └─ Remove v{new}\                                │
│     └─ Print rollback confirmation                       │
│                                                          │
│  8. CLEANUP                                             │
│     ├─ Remove old .bak (keep last 2 for safety)          │
│     └─ Remove staging dir                               │
│                                                          │
└──────────────────────────────────────────────────────────┘
```

### 4.1 Update Channels

| Channel | Tag Convention | Auto-update |
|---------|---------------|-------------|
| `stable` | `v0.x.0`, `v0.x.y` (y=0) | Weekly check |
| `beta`   | `v0.x.y` (y>0)             | Opt-in, manual |

Channel is stored in `%LOCALAPPDATA%\ELARA\config\settings.json` under `"update_channel"`.

---

## 5. Repair Workflow

```
┌──────────────────────────────────────────────────────────┐
│                   Repair Workflow                         │
├──────────────────────────────────────────────────────────┤
│                                                          │
│  elara repair                                            │
│                                                          │
│  1. DIAGNOSE                                            │
│     ├─ Run `elara doctor` — collect failure points       │
│     ├─ Categorize:                                      │
│     │  ├─ Binary corruption     → reinstall core         │
│     │  ├─ Missing venv/pkgs     → recreate venv          │
│     │  ├─ DB migration error    → re-run migrations      │
│     │  ├─ Service not running   → restart service         │
│     │  ├─ CLI shim broken       → recreate shim          │
│     │  └─ Config corruption     → restore from backup    │
│     └─ Present repair plan to user                       │
│                                                          │
│  2. PRESERVE DATA                                       │
│     ├─ Snapshot %LOCALAPPDATA%\ELARA\data\               │
│     ├─ Snapshot %LOCALAPPDATA%\ELARA\config\             │
│     └─ Store snapshot in repair-backup-{timestamp}\      │
│                                                          │
│  3. REINSTALL CORE                                      │
│     ├─ Copy binaries from current version dir            │
│     │  (if corrupted, download fresh from release)       │
│     ├─ Recreate venv:                                   │
│     │  ├─ Remove .venv\                                 │
│     │  └─ python -m venv .venv && pip install -e .      │
│     ├─ Re-register tools                                │
│     └─ Re-link CLI shim                                 │
│                                                          │
│  4. DATABASE REPAIR                                     │
│     ├─ Verify SQLite integrity: PRAGMA integrity_check   │
│     ├─ If corrupt: restore from latest WAL checkpoint    │
│     └─ Run any pending migrations                        │
│                                                          │
│  5. SERVICE REPAIR                                      │
│     ├─ If Windows Service missing: re-register           │
│     └─ If Scheduled Task missing: re-create              │
│                                                          │
│  6. VERIFY                                              │
│     └─ `elara doctor` — all green?                       │
│                                                          │
└──────────────────────────────────────────────────────────┘
```

---

## 6. Rollback Workflow

```
┌──────────────────────────────────────────────────────────┐
│                   Rollback Workflow                       │
├──────────────────────────────────────────────────────────┤
│                                                          │
│  elara rollback  [--to <version>]                        │
│                                                          │
│  1. IDENTIFY TARGET                                     │
│     ├─ If --to specified: use that version               │
│     ├─ Otherwise: use last known good (update-state)     │
│     └─ List available backups if ambiguous               │
│                                                          │
│  2. STOP SERVICES                                       │
│     └─ Same as update workflow step 3                    │
│                                                          │
│  3. RESTORE                                             │
│     ├─ v{current}\ → v{current}.rolled-back             │
│     ├─ v{target}.bak → v{target}\                       │
│     └─ Update CLI shim → v{target}                      │
│                                                          │
│  4. MIGRATE DATABASE DOWN (if needed)                    │
│     ├─ Run reverse migrations for target version         │
│     └─ Skip if target version uses same schema           │
│                                                          │
│  5. RESTART SERVICES                                    │
│     └─ `sc start ELARA_Server`                           │
│                                                          │
│  6. VERIFY                                              │
│     ├─ `elara --version` == target                       │
│     └─ `elara status` healthy                            │
│                                                          │
└──────────────────────────────────────────────────────────┘
```

---

## 7. Uninstall Workflow

```
┌──────────────────────────────────────────────────────────┐
│                   Uninstall Workflow                      │
├──────────────────────────────────────────────────────────┤
│                                                          │
│  elara uninstall  [--keep-data] [--keep-config]          │
│  or: uninstall.ps1 (bundled with release)                │
│                                                          │
│  1. CONFIRM                                             │
│     ├─ List what will be removed                         │
│     └─ Prompt for confirmation (skip with --force)       │
│                                                          │
│  2. STOP SERVICES                                       │
│     ├─ `sc stop ELARA_Server`                            │
│     ├─ `sc delete ELARA_Server`                          │
│     ├─ `schtasks /delete /tn ELARA_Server /f`            │
│     └─ Kill any running elara processes                  │
│                                                          │
│  3. REMOVE FILES                                        │
│     ├─ Remove C:\ProgramData\ELARA\ (all versions)       │
│     ├─ Remove CLI shim from PATH                         │
│     └─ Remove desktop shortcut (if created)              │
│                                                          │
│  4. HANDLE DATA (user-controlled)                       │
│     ├─ --keep-data:  leave %LOCALAPPDATA%\ELARA\data\    │
│     ├─ --keep-config: leave %LOCALAPPDATA%\ELARA\config\ │
│     └─ Default: prompt (offer: delete / keep / archive)  │
│                                                          │
│  5. HANDLE CREDENTIALS                                  │
│     ├─ Remove from Windows Credential Manager:           │
│     │  ├─ ELARA_GEMINI_API_KEY                          │
│     │  ├─ ELARA_OLLAMA_AUTH                             │
│     │  └─ ELARA_YOUTUBE_TOKEN                           │
│     └─ --keep-config implies keep credentials            │
│                                                          │
│  6. CLEANUP REGISTRY (if service was admin-installed)    │
│     └─ Remove HKLM\SYSTEM\CurrentControlSet\Services\    │
│               ELARA_Server (cleared by sc delete)        │
│                                                          │
│  7. VERIFY REMOVAL                                      │
│     ├─ `where elara` returns nothing                     │
│     ├─ Service not present                               │
│     └─ Print summary of what was removed / kept          │
│                                                          │
└──────────────────────────────────────────────────────────┘
```

---

## 8. Linux Strategy (install.sh)

### 8.1 Entry Script

```bash
# install.sh — ELARA Linux Bootstrap
# Usage: curl -fsSL <url>/install.sh | bash
#
# Detects distro (Ubuntu, Debian, Fedora, RHEL, Arch, openSUSE)
# Supports: --profile, --install-dir, --auto-deps, --no-service, --channel

ELARA_INSTALL_DIR="${ELARA_INSTALL_DIR:-/opt/elara}"
ELARA_DATA_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/elara"
ELARA_CONFIG_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/elara"
```

### 8.2 Workflow (mirrors Windows)

```
System Check → Distro detection, Python 3.14, disk space
Download     → SHA-256 verified extraction
Dependencies → apt/yum/pacman: libsqlite3, python3-venv
Core Install → Copy to /opt/elara/v{version}/
Venv         → python3 -m venv /opt/elara/v{version}/.venv
Database     → SQLite at ~/.local/share/elara/data/elara.db
Service      → systemd unit: /etc/systemd/user/elara-server.service
CLI          → Symlink /usr/local/bin/elara → /opt/elara/current/bin/elara
Config       → ~/.config/elara/providers.json (encrypted if available)
Health Check → elara status, elara doctor
```

### 8.3 systemd Service

```ini
# /etc/systemd/user/elara-server.service
[Unit]
Description=ELARA AI Operating Layer
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
ExecStart=/opt/elara/current/.venv/bin/python -m elara.pc_server
EnvironmentFile=%h/.config/elara/env
Restart=on-failure
RestartSec=5
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=default.target
```

User-level service (no root required). Use `systemctl --user enable --now elara-server`.

### 8.4 Package Manager Support (Phase 2)

| Distro Family | Package Format | Priority |
|--------------|---------------|----------|
| Debian/Ubuntu | `.deb` (apt) | Phase 2 |
| Fedora/RHEL   | `.rpm` (yum/dnf) | Phase 2 |
| Arch          | `PKGBUILD` (AUR) | Phase 2 |

Phase 1 ships a tarball; the `install.sh` handles extraction and setup.

---

## 9. macOS Strategy (install.sh)

### 9.1 Entry Script

```bash
# install.sh — ELARA macOS Bootstrap
# Same URL, auto-detects platform
# Uses /opt/elara (requires sudo) or ~/Library/Application Support/elara (no sudo)
```

### 9.2 Workflow

```
System Check → macOS 12.0+ (Monterey), Python 3.14, disk space
Download     → SHA-256 verified, gatekeeper bypass handled
Dependencies → Homebrew: python@3.14, sqlite
Core Install → /opt/elara/v{version}/ or ~/Library/Application Support/elara/
Venv         → python3 -m venv inside version dir
Database     → ~/Library/Application Support/elara/data/elara.db
Service      → launchd plist: ~/Library/LaunchAgents/com.elara.server.plist
CLI          → /usr/local/bin/elara (Homebrew-style) or ~/.local/bin/elara
Config       → ~/Library/Application Support/elara/config/providers.json
Credential   → macOS Keychain (via `security add-generic-password`)
Health Check → elara status, elara doctor
```

### 9.3 launchd Plist

```xml
<!-- ~/Library/LaunchAgents/com.elara.server.plist -->
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
    "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.elara.server</string>
    <key>ProgramArguments</key>
    <array>
        <string>/opt/elara/current/.venv/bin/python</string>
        <string>-m</string>
        <string>elara.pc_server</string>
    </array>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <true/>
    <key>StandardOutPath</key>
    <string>/tmp/elara-server.out.log</string>
    <key>StandardErrorPath</key>
    <string>/tmp/elara-server.err.log</string>
    <key>EnvironmentVariables</key>
    <dict>
        <key>ELARA_HOST</key>
        <string>127.0.0.1</string>
        <key>ELARA_PORT</key>
        <string>8001</string>
    </dict>
</dict>
</plist>
```

### 9.4 Homebrew Tap (Phase 2)

```ruby
# Formula: elara.rb
class Elara < Formula
  desc "Personal AI Operating Layer"
  homepage "https://github.com/elara-ai/elara"
  url "https://github.com/elara-ai/elara/releases/download/v0.1.0/elara-0.1.0-darwin-arm64.tar.gz"
  sha256 "..."

  def install
    libexec.install "elara"
    bin.install_symlink libexec/"bin/elara" => "elara"
  end

  def service
    run libexec/"bin/elara"
  end
end
```

---

## 10. CLI Command Reference

### 10.1 Command Tree

```
elara
├── status          — Server and service status
├── doctor          — Dependency and system health check
├── tools           — List, enable, disable tools
├── agents          — List, start, stop agents
├── config          — Get/set configuration
├── update          — Check and apply updates
├── rollback        — Roll back to previous version
├── repair          — Diagnose and fix installation issues
├── uninstall       — Remove ELARA
├── start           — Start the server (manual)
├── stop            — Stop the server (manual)
├── restart         — Restart the server
├── logs            — Tail server logs
├── version         — Print version info
└── help            — Usage information
```

### 10.2 Detailed Commands

```
elara status
  Show: server running? (PID, uptime), database OK?, agents active,
        tools available, provider connections, disk space, last update.
  Exit code: 0=healthy, 1=degraded, 2=unhealthy.

elara doctor
  Check: Python version, package deps (pyproject.toml match),
         SQLite integrity, disk space, service registration,
         CLI PATH, provider connectivity (HTTP ping), Ollama/Magnitude.
  Output: table of checks with OK/WARN/FAIL status.
  Auto-fix: --fix flag repairs what it can (venv, symlinks, services).

elara tools
  elara tools list        — All tools with status (enabled/disabled)
  elara tools enable <t>  — Enable a tool by name
  elara tools disable <t> — Disable a tool by name
  elara tools info <t>    — Detailed info about a tool

elara agents
  elara agents list       — Active agents with health scores
  elara agents start <a>  — Start a specific agent
  elara agents stop <a>   — Stop a specific agent
  elara agents logs <a>   — Tail agent logs

elara config
  elara config get <key>  — Get a config value
  elara config set <k> <v>— Set a config value
  elara config show       — Show all config (redacted secrets)
  elara config reset      — Reset to defaults
  elara config providers  — Interactive provider setup wizard
  elara config path       — Show config and data directories

elara update
  elara update            — Check for updates, prompt to apply
  elara update --check    — Check only, don't install
  elara update --channel <stable|beta> — Switch update channel
  elara update --version <x.y.z> — Install specific version

elara rollback
  elara rollback          — Roll back to last version
  elara rollback --to <version> — Roll back to specific version
  elara rollback list     — List available rollback targets

elara repair
  elara repair            — Run diagnostics, propose fixes, apply
  elara repair --fix      — Auto-apply all safe fixes

elara uninstall
  elara uninstall         — Interactive uninstall
  elara uninstall --force — Non-interactive, remove everything
  elara uninstall --keep-data — Preserve user data

elara start | stop | restart
  Manual service control (useful when auto-start is disabled).

elara logs [--follow] [--agent <name>]
  Tail server or agent logs from the journal / log file.

elara version
  Print: version, profile, install path, Python, OS, uptime.
```

### 10.3 CLI Implementation

The CLI is a Python entry point defined in `pyproject.toml`:

```toml
[project.scripts]
elara = "elara.cli.main:main"
```

Module structure:

```
src/elara/cli/
├── __init__.py
├── main.py              # Entry point, argparse/click routing
├── commands/
│   ├── status.py
│   ├── doctor.py
│   ├── tools.py
│   ├── agents.py
│   ├── config.py
│   ├── update.py
│   ├── rollback.py
│   ├── repair.py
│   └── uninstall.py
├── formatters.py         # Table, color output
└── exceptions.py         # CLI-specific errors
```

---

## 11. Distribution

### 11.1 Release Assets (per version)

| Asset | Platform | Description |
|-------|----------|-------------|
| `elara-{version}-windows-amd64.zip` | Windows | PyInstaller dist + scripts |
| `elara-{version}-linux-amd64.tar.gz` | Linux x86_64 | Compiled + scripts |
| `elara-{version}-linux-arm64.tar.gz` | Linux ARM64 | Raspberry Pi / AWS Graviton |
| `elara-{version}-darwin-arm64.tar.gz` | macOS Apple Silicon | Native ARM |
| `elara-{version}-darwin-amd64.tar.gz` | macOS Intel | Universal fallback |
| `elara-{version}.tar.gz` | Cross-platform | Source distribution (sdist) |
| `install.ps1` | Windows | Bootstrap script |
| `install.sh` | Linux/macOS | Bootstrap script |
| `checksums.sha256` | All | SHA-256 for all assets |
| `signature.asc` | All | GPG/CodeSigning signature |

### 11.2 Release Asset Structure (inside archive)

```
elara-{version}-<platform>/
├── elara                    # Main binary (or symlink)
├── elara-server             # Server binary
├── scripts/
│   ├── install/
│   │   ├── install_windows.ps1
│   │   ├── install_linux.sh
│   │   └── install_macos.sh
│   ├── uninstall.ps1
│   └── uninstall.sh
├── .venv/                   # Pre-built virtual env with deps
├── migrations/              # SQLite migration scripts
├── data/
│   └── schema.sql           # Initial DB schema
├── config/
│   ├── providers.example.json
│   └── settings.example.json
├── MANIFEST.json            # Version, profile, deps, SHA-256 of each file
└── CHANGELOG.md
```

### 11.3 Code Signing

| Platform | Mechanism |
|----------|-----------|
| Windows  | Authenticode (`signtool sign`) on executables + installer |
| macOS    | `codesign --sign` + notarization via `xcrun notarytool` |
| Linux    | GPG signature on release archive (`signature.asc`) |
| All      | SHA-256 checksums in `checksums.sha256` |

### 11.4 CI Release Pipeline

```
push tag vX.Y.Z
  │
  ├─ Build matrix:
  │   ├─ Windows (amd64)  → PyInstaller → zip → sign
  │   ├─ Linux   (amd64)  → PyInstaller → tar.gz → gpg sign
  │   ├─ Linux   (arm64)  → cross-compile → tar.gz → gpg sign
  │   ├─ macOS   (arm64)  → PyInstaller → tar.gz → codesign + notarize
  │   └─ macOS   (amd64)  → PyInstaller → tar.gz → codesign + notarize
  │
  ├─ Generate checksums.sha256
  ├─ Generate install.ps1, install.sh (thin bootstraps)
  ├─ Create GitHub Release with all assets
  └─ Update latest-release tag
```

---

## 12. Directory Layout

### 12.1 Windows

```
C:\ProgramData\ELARA\                        # Install root (per-machine)
├── v0.1.0\                                  # Versioned install
│   ├── elara.exe
│   ├── elara-server.exe
│   ├── .venv\
│   ├── migrations/
│   └── scripts/
├── v0.0.9.bak\                              # Backup for rollback
└── current -> v0.1.0\                       # Symlink (updated on install)

%LOCALAPPDATA%\ELARA\                        # User data (per-user)
├── data\
│   ├── elara.db                             # SQLite database
│   └── elara.db-wal
├── config\
│   ├── settings.json                        # User preferences
│   ├── providers.json                       # Provider config (encrypted)
│   └── update-channel                       # stable or beta
├── logs\
│   └── elara-server.log
└── backups\
    └── repair-2026-10-30T150000/           # Repair snapshots
```

### 12.2 Linux

```
/opt/elara/                                  # Install root
├── v0.1.0/
├── v0.0.9.bak/
└── current -> v0.1.0/

${XDG_DATA_HOME:-~/.local/share}/elara/      # User data
├── data/elara.db
├── logs/
└── backups/

${XDG_CONFIG_HOME:-~/.config}/elara/         # User config
├── settings.json
├── providers.json
├── env                                      # Environment variables
└── update-channel
```

### 12.3 macOS

```
/opt/elara/                      # Install root (or ~/Library/Application Support/elara)

~/Library/Application Support/elara/   # User data
├── data/elara.db
├── logs/
└── backups/

~/Library/Application Support/elara/config/  # User config
├── settings.json
└── providers.json

~/Library/LaunchAgents/
└── com.elara.server.plist
```

---

## 13. Security Considerations

### 13.1 Credential Storage

| Platform | Primary | Fallback |
|----------|---------|----------|
| Windows  | Windows Credential Manager (`cmdkey`/`keychain`) | DPAPI-encrypted file |
| macOS    | macOS Keychain (`security add-generic-password`) | Encrypted file (if no TAP) |
| Linux    | Secret Service API (libsecret / dbus) | Encrypted file (sodium/NaCl) |

### 13.2 Install Script Security

1. **SHA-256 verification** — Every downloaded artifact is verified against `checksums.sha256` before extraction.
2. **Code signature check** — Windows: `Get-AuthenticodeSignature`; macOS: `codesign --verify`.
3. **No auto-execute from stdin by default** — `install.sh` prints a warning if detected as piped; user can confirm with `--yes`.
4. **Staging directory** — Extract to a temp directory (not the install directory) — only moved after verification.

### 13.3 Database Security

- SQLite database uses WAL mode for concurrency.
- All API keys stored in the database are encrypted at rest (AES-256 via platform credential store key derivation).
- Database file permissions: 0600 (owner read/write only).

### 13.4 Update Security

- Update artifacts are fetched over HTTPS only.
- Channel pinning prevents downgrade attacks (semver comparison enforces newer versions).
- Rollback is only allowed to previously installed, verified versions.

---

## Appendix A: Existing Bootstrap Code Reference

ELARA already ships a `src/elara/bootstrap/` module that handles runtime bootstrapping:

| File | Responsibility |
|------|---------------|
| `installer.py` | Model installation (Ollama, Magnitude) |
| `dependencies.py` | `DependencyAuditor` + `DependencyProvisioner` for Python packages |
| `recovery.py` | Bootstrap recovery from failed state |
| `environment.py` | Runtime environment detection |
| `hardware.py` | Hardware capability detection |
| `configurator.py` | Initial configuration wizard |
| `controller.py` | Orchestration of bootstrap stages |
| `state.py` | Bootstrap state persistence (JSON) |
| `self_test.py` | Post-install health checks |
| `startup.py` | Server startup logic |

The installer architecture described in this spec extends these existing modules — `DependencyAuditor` and `DependencyProvisioner` are reused in the system check and repair phases. The bootstrap recovery logic maps directly to the repair workflow.

---

## Appendix B: Configuration Schema

```jsonc
// %LOCALAPPDATA%\ELARA\config\settings.json
{
    "version": "0.1.0",
    "install_date": "2026-10-30T15:00:00Z",
    "profile": "full",
    "update_channel": "stable",
    "server": {
        "host": "127.0.0.1",
        "port": 8001,
        "auto_start": true
    },
    "database": {
        "path": "data/elara.db",
        "wal_mode": true
    },
    "service": {
        "type": "scheduled_task",    // or "windows_service", "systemd", "launchd"
        "name": "ELARA_Server"
    }
}
```

```jsonc
// %LOCALAPPDATA%\ELARA\config\providers.json (encrypted at rest)
{
    "gemini": {
        "api_key": "<from credential store>",
        "model": "gemini-2.5-pro",
        "enabled": true
    },
    "ollama": {
        "url": "http://127.0.0.1:11434",
        "model": "llama3.3:latest",
        "enabled": false
    },
    "youtube": {
        "client_id": "<from credential store>",
        "token_file": "data/youtube_oauth.json",
        "enabled": false
    }
}
```

---

*End of specification.*

# ELARA Beta — Early Access

ELARA Beta is an early-access installation of the independent ELARA foundation. It is intended for controlled testing on a personal computer or home server, not as a production-ready family assistant.

## What is included

- Installers for Windows PowerShell and Linux/macOS shell environments.
- Python 3.14.x application environment and ELARA CLI.
- Local server lifecycle and initial web interface.
- Current provider, session, persistence, and identity foundations as implemented in this tagged build.
- Checksummed source bundle and installation documentation.

## Important limitations

- The Beta does not claim that every planned assistant, agent, tool, WhatsApp, Android, or family feature is complete.
- Full first-run provider setup and browser chat must be verified on the target machine before relying on ELARA for daily use.
- Google sign-in from other devices on a home LAN requires a trusted HTTPS hostname and certificate; plain HTTP access by LAN IP is not sufficient for Google OAuth.
- Automatic in-place updates with backup, integrity verification, and rollback are not available. Re-run the installer only after backing up important ELARA data.
- The release is an early-access build. Keep independent backups and do not store critical-only data in it.

## System requirements

- Windows 10/11 64-bit, Linux, or macOS.
- Python 3.14.x and Git. Windows installer can attempt to install these through WinGet.
- Internet access during installation and when using hosted model providers.
- A provider account/API key for model responses; provider setup is not bundled with the installer.

## Install

### Windows PowerShell

Download install.ps1 from this release, then run these commands:

    Set-ExecutionPolicy -Scope Process Bypass
    .\install.ps1

### Linux / macOS

Download install.sh from this release, then run:

    bash install.sh

The installers clone the selected application branch from the public repository. The Beta tag is the source of the release bundle; the standard installer currently installs from main. For a reproducible install of this exact Beta source, use the source archive and follow the installation guide's manual setup instructions.

## Verify after installation

Open a new terminal if PATH has changed, then run:

    elara --help
    elara status

A fresh, not-yet-started installation may report that the server is stopped. That is expected. Do not interpret installer success as proof that provider onboarding, Google OAuth, or the full assistant workflow has been verified.

## Report problems

Please report the operating system, Python version, exact command, and sanitized error output in the repository's GitHub Issues. Never include API keys, passwords, OAuth secrets, recovery codes, or private chat data.

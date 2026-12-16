# ELARA Updates, Rollback, and Backup Status

> **Current implementation status (15 December 2026):** Update installation and rollback are not implemented. The CLI intentionally fails closed. `elara update --check` performs a read-only check of published GitHub releases. Channel switching and version-pinned installation are rejected without changing files or settings. Do not treat the examples in this document as executable recovery procedures.

## Installation safety guard

The legacy `scripts/update.sh` entry point is disabled and exits without stopping
services or changing files. The installer also refuses to reuse an existing
installation directory; it only creates a fresh installation in an empty path.
These guards are intentional until a transactional updater is implemented.

Do not re-run the installer over the active installation as an update.

## Available commands

### Check for a published stable release

```bash
elara update --check
```

This checks the installed package version against published stable GitHub releases. It does not download, install, or modify anything.

### Update and rollback commands

The following operations are currently unavailable and intentionally return an error:

- `elara update` — automatic installation
- `elara update --version VERSION` — install a selected version
- `elara update --channel stable|beta` — change release channel
- `elara rollback list` — historical source references only; no verified install targets
- `elara rollback to VERSION` — restore a previous installation

No service is stopped and no application files or user data are changed by these rejected operations.

## Backup and recovery

ELARA does **not** currently create an automatic pre-update backup. Do not assume that a backup exists, and do not run restore commands copied from older documentation.

Before beta or production use, the project must define and test:
1. The authoritative user-data and configuration directories on each operating system.
2. A consistent backup procedure that includes databases, credentials, and active sessions where appropriate.
3. Backup integrity verification and a documented restore test.
4. An update strategy that stages a new version without overwriting the active installation.
5. Atomic activation, migration safety, post-update health checks, and a tested rollback path.

Until those safeguards are implemented, keep independent copies of any important ELARA data and avoid treating an update or rollback command as a recovery mechanism.

## Release readiness

Update and rollback support will not be marked ready until automated tests verify backup integrity, preservation of user data, interrupted-update recovery, migration failure handling, service health, and rollback on Windows, macOS, and Linux.

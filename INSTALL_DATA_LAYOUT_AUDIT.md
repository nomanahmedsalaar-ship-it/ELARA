# ELARA Install and Persistent-Data Layout Audit

**Review date:** 2026-12-13  
**Branch:** `main`  
**Scope:** Source-level path audit for safe Windows installation, upgrades, uninstall, and cross-platform persistence. This is not a full security audit.

## Executive finding

The current installer and application do not yet share one authoritative layout for application files, user data, configuration, runtime state, and secrets. A global path rewrite is unsafe until the legacy locations and ownership rules are migrated explicitly.

## Confirmed path conflicts

| Area | Current implementation | Risk |
|---|---|---|
| Windows install root | Installer defaults to `%LOCALAPPDATA%\\ELARA` | Same directory is currently used by the default data path. |
| Main data root | `elara.paths.get_data_dir()` returns `%LOCALAPPDATA%\\ELARA` on Windows | Install/uninstall can overlap persistent user data. |
| CLI config | `config_cmd.py` uses `%USERPROFILE%\\.config\\elara` on Windows because it does not use APPDATA | Config path is inconsistent with Windows conventions and with the settings UI/path display. |
| CLI displayed paths | `config path` constructs XDG-style paths directly | Can report paths different from actual storage. |
| Legacy adapter storage | `adapters/storage/__init__.py` uses `%APPDATA%\\.elara` on Windows and `~/.elara` on Linux/macOS | Older data, WhatsApp sessions, logs and runtime files may live outside the newer data root. |
| WhatsApp settings | Defaults to `~/.elara/whatsapp` | Can diverge from adapter storage and account-scoped storage. |
| Lifecycle state | `cli/lifecycle.py` hardcodes `~/.elara` for PID and logs | PID/log paths can diverge from the app's current data directory. |
| Per-account data | Memory and provider vaults use `get_data_dir()/users/<hashed-account-id>` | This is the newer consistent account-scoped pattern, but its parent root conflicts with Windows install root. |
| Encryption fallback | Keyring fallback stores key material under a separate platform config directory | Backups/migration must preserve key continuity; copying only encrypted vault files is insufficient. |

## Existing safe-migration capabilities

- `src/elara/data_migration.py` has a SQLite backup-API migration helper that does not overwrite an existing destination and leaves the source untouched.
- The legacy storage review explicitly rejects automatically assigning ownerless shared legacy memories or credentials to all accounts or guessing that they belong to the first Google account.
- The legacy storage review also requires protected key continuity for encrypted vault backup/restore.

These helpers do not yet constitute a complete installation-layout migration.

## Required target layout

Use one path service as the source of truth and expose separate roots:

- **Application root:** versioned code/runtime installation only; safe to replace during upgrade.
- **User data root:** account databases, conversations, memory, WhatsApp sessions/media, backups and other durable user-owned data.
- **Configuration root:** non-secret settings and configuration.
- **Secret/key continuity:** OS keyring plus documented protected fallback material; never silently relocate or regenerate it during an update.
- **Runtime root:** PID files, sockets and transient logs; can be recreated without deleting user data.

On Windows, use LocalAppData for machine-local application/data/runtime as appropriate and Roaming AppData only for deliberately roaming configuration. Linux should honor XDG data/config/state roots. macOS should use Application Support for durable app data and an appropriate config/state strategy. Explicit environment overrides must take precedence consistently.

## Migration requirements before changing defaults

1. Inventory every existing root without modifying it, including the installer root, `.elara`, `.config/elara`, `.local/share/elara`, APPDATA paths, WhatsApp paths, keyring fallback files, and environment overrides.
2. Detect when install and data roots overlap. Refuse destructive update/uninstall operations until a verified migration or explicit backup is complete.
3. Copy databases with SQLite's backup API; copy ordinary files with metadata and integrity verification; never move or delete the source during the migration phase.
4. Preserve owner-scoped directories exactly. Never merge one account's files into another account.
5. Treat legacy shared/ownerless memory and credentials as unassigned. Require explicit admin adoption; do not fan them out to family accounts.
6. Preserve WhatsApp session ownership and encrypted credential/key continuity. Do not copy a vault without its supported key-continuity procedure.
7. Write a migration manifest with source/destination, file hashes, sizes, timestamps, and completion state. Make migration idempotent and restartable.
8. Verify destination contents and application read access before switching the active path. Keep source data untouched until a later separately confirmed cleanup.
9. Test interrupted migration, disk-full, permission failure, corrupt SQLite, destination collision, symlink/junction attacks, and rollback.
10. Only then update installer defaults, CLI path display, lifecycle paths, WhatsApp defaults, uninstall, backup, and update flows to use the shared path service.

## Release gate

Do not declare Beta Install Ready until Windows install/uninstall/update tests prove that:
- installation files and persistent data are physically separate;
- upgrade backup and rollback preserve chats, memories, account identities, provider settings, WhatsApp sessions, and key continuity;
- uninstall with keep-data leaves all user data/configuration intact;
- uninstall without keep-data reports exactly what it removes and does not touch unrelated files;
- migration is verified, repeatable, and source-preserving;
- Linux and macOS path behavior remains covered by CI.

## Current action

The updater now fails closed instead of claiming an update succeeded when no update was performed. Automatic installation, channel switching, and selected-version installation remain disabled until transactional backup, integrity verification, and rollback exist.

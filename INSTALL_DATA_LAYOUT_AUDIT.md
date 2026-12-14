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


## Additional WhatsApp and runtime findings (2026-12-13)

A follow-up inspection of the actual channel modules confirms these additional compatibility constraints:

| Component | Confirmed behavior | Migration implication |
|---|---|---|
| `channels/whatsapp/config.py` | `WhatsAppSettings` defaults both the session database and media directory to `~/.elara/whatsapp`; environment overrides are `ELARA_WHATSAPP_SESSION_DB` and `ELARA_WHATSAPP_MEDIA_DIR`. | These paths are independent of `get_data_dir()` and the adapter's `WHATSAPP_DIR`. Preserve both explicit overrides and the existing default during a staged migration. |
| `adapters/storage/__init__.py` | The adapter uses `%APPDATA%\\.elara` on Windows, `~/Library/Application Support/.elara` on macOS, and `~/.elara` on Linux. It creates the base and child directories at module import time. | Importing this module can create legacy directories before migration discovery runs. A future path-service integration must avoid import-time destructive or surprising filesystem changes. |
| `cli/lifecycle.py` | PID file and log roots are fixed to `~/.elara` and `~/.elara/logs`, respectively. | Keep the legacy PID lookup compatible during any move; otherwise an existing server may appear stopped and a second server may be launched. |
| `channels/whatsapp/session_map.py` | Chat-to-session mappings are held only in process memory. A new mapping derives `user_id` from the sender JID's phone-number portion. | This mapping is not a durable migration source and is not proof of an authenticated ELARA account identity. Do not treat the phone-derived identifier as Google-account ownership. If persistence is introduced, require an explicit verified account-linking step and tenant-isolation tests. |

### Additional tests required before WhatsApp path migration

- Verify environment overrides for both WhatsApp paths on Windows, Linux, and macOS without changing existing defaults.
- Verify the effective WhatsApp path selected by channel configuration agrees with the path inventory shown by the migration preflight.
- Verify legacy session files and media are inventoried without being moved, overwritten, or reassigned to another account.
- Verify an unlinked WhatsApp JID cannot access an authenticated account merely because its phone number matches a stored display/user identifier.
- Verify lifecycle PID discovery remains compatible before, during, and after a path migration.

## Account-scoped WhatsApp storage audit (2026-12-13)

The account runtime and worker manager provide useful isolation boundaries, but the durable root selection still needs a controlled migration:

| Component | Current behavior | Migration/security implication |
|---|---|---|
| `WhatsAppWorkerManager` | Derives an opaque account directory as `<session_db.parent>/users/<sha256(owner_id)>`, then stores that account's `session.db` and `media` there. | Per-account separation is implemented at the worker layer. Preserve the exact authenticated owner identifier and hash derivation during any path migration; never use a WhatsApp phone number as the owner key. |
| Worker credentials | Generates fresh access and verification tokens for each worker supervisor; verification tokens map to opaque owner keys in memory. | Tokens are intentionally ephemeral. Do not copy them into backups or migration manifests. |
| `WhatsAppAccountRuntimeRegistry` | Requires a non-empty authenticated owner ID and creates a separate runtime/session map for each registered owner. | Registry separation is present in-process; still require API authorization and cross-account negative tests for every route. |
| `SessionMap` | Maps chat JIDs to in-memory session IDs and derives its display `user_id` from the sender JID phone-number portion. | This field is not an authenticated account identity and must not be used for account ownership or authorization. |
| `WhatsAppAccountOptInStore` | Defaults to `ELARA_DATA_DIR` or the relative path `data`; stores owner IDs in `whatsapp_opt_ins.sqlite3`. | Unlike the shared path service, its default can vary with the process working directory. Existing databases may therefore be scattered across launch directories. Inventory before changing the default; do not silently relocate or merge them. |

### Required follow-up checks

- Add tests proving worker session and media directories remain distinct for two authenticated owners and remain stable across restarts.
- Verify all account WhatsApp API routes derive the owner from the verified API session, never from request-body owner IDs or WhatsApp JIDs.
- Add negative cross-account tests for QR, status, start/stop, webhook delivery, media, and session access.
- Add a read-only preflight that reports all candidate opt-in DB locations without moving, merging, or deleting them.
- Before changing the opt-in store default, define a deterministic discovery and migration procedure with backups, collision handling, integrity checks, and rollback.



## WhatsApp opt-in database preflight (2026-12-15)

A read-only helper, `discover_whatsapp_opt_in_databases(cwd=..., environ=...)`,
now reports existing `whatsapp_opt_ins.sqlite3` candidates in the effective
`ELARA_DATA_DIR` and, when that override is configured, the legacy CWD-relative
`data/` location. With no override, it checks only the current working
directory's `data/` location, matching the store's current default.

The helper checks only these explicitly derived paths. It does not recursively
scan the machine, open SQLite databases, create directories, change the active
store path, merge records, or move/delete files. Its output is an inventory of
candidate paths, not proof that a database is valid or that its owner records
are safe to import.

### Migration gate — still not implemented

Before changing the store's default path or importing any candidate:

- Open each candidate read-only and validate the expected schema and SQLite
  integrity; report corrupt, locked, or unsupported databases without mutation.
- Create a verified SQLite backup before any write or merge; preserve original
  files and permissions.
- Compare owner records without silently combining conflicting or duplicate
  identities. Never infer account ownership from a WhatsApp phone number.
- Define deterministic precedence when multiple candidate databases exist.
- Make migration restartable and idempotent, with a manifest and rollback path.
- Test interruption, disk-full, permission errors, corrupt databases, path
  collisions, symlinks/junctions, and concurrent server startup.
- Keep the existing store path and behavior unchanged until all migration
  gates and cross-platform tests pass.

The current helper is diagnostic only; it does not make the opt-in database
migration-ready.



## Update command safety audit (2026-12-15)

The current `elara update` implementation is intentionally fail-closed:

- `elara update --check` reads the installed package version and queries the
  GitHub Releases API; it does not install files.
- Applying an update, changing channels, and selecting a version return an
  error and explicitly report that no services, settings, or files were changed.
- The updater currently has no transactional installer, durable backup
  manifest, migration runner, health verification, or automatic rollback.
  It must not be advertised as an operational updater.

### Required design before enabling update installation

1. Define supported install modes (managed virtual environment, package
   installation, source checkout) and reject unknown or externally managed
   layouts rather than guessing.
2. Resolve the active installation and data/config roots without importing
   modules that create directories or mutate state.
3. Acquire an exclusive update lock; reject concurrent updates and unsafe
   process states.
4. Verify the release artifact identity, version, hashes/signature policy,
   compatibility constraints, and disk space before stopping the server.
5. Create a versioned, integrity-checked backup of code/environment metadata
   and all required mutable state. Never back up ephemeral access tokens.
6. Preserve account ownership, encryption key continuity, permissions, and
   SQLite consistency; use SQLite's backup API for live databases.
7. Stage the new version separately, install dependencies into an isolated
   target, and run preflight checks before switching the active version.
8. Stop only the ELARA process proven to belong to this installation; do not
   kill an arbitrary Python process or trust a stale PID file.
9. Apply migrations as explicit, restartable steps with schema-version checks.
10. Switch atomically where the platform supports it, run health checks, and
    restore the previous version and data from verified backups on any failure.
11. Record a durable transaction journal so interrupted updates can recover
    safely after power loss or process termination.
12. Test Windows, Linux, and macOS, including locked files, antivirus/file
    scanners, permission failures, disk-full, corrupted backups, failed
    dependency installation, failed migrations, health-check failure,
    interrupted transactions, rollback failure, and repeated update attempts.

Do not implement an in-place pip upgrade or Git pull as a substitute for this
transaction. Keep automatic update application disabled until all gates above
have tests and platform CI coverage.

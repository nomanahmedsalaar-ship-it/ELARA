# Portable Account Backup and Restore Design

**Date:** 2026-12-08  
**Branch:** `main`  
**Status:** Initial implementation is on `main`; CI and end-to-end acceptance are pending.

## Goal

Allow one authenticated ELARA account to create an encrypted backup that can be stored outside the machine and restored to the same account on a different ELARA installation, without copying the source machine's master key or damaging other family accounts.

The backup passphrase is the portability boundary. It must be independent of the OS keyring, machine ID, OS username, and ELARA's local master key.

## Current behavior and limitation

- `AccountBackupManager` encrypts an archive with AES-256-GCM and a passphrase-derived scrypt key.
- It archives the account's `data/users/<sha256(account-id)>` directory, portable provider configuration, and (format 3) that account's browser conversations/messages from the shared `conversations.db`.
- Browser chat rows are exported and restored by authenticated owner ID; other owners' rows are not included or modified. Chat database restore is transactional and rejects conversation-ID collisions rather than overwriting existing data.
- That directory can contain `providers.vault`, which is encrypted using ELARA's local master key from the OS keyring/fallback.
- The outer archive is portable, but the inner provider vault is not guaranteed to be decryptable on another machine. Copying the source master key into a destination installation is unsafe because the same local key protects other account vaults and potentially other encrypted data.
- Central provider credentials are stored under a reserved server-owned account key and are intentionally outside a member's account archive.
- The current restore does not re-encrypt provider secrets under the destination installation's key. Therefore the current archive must not be described as a complete cross-machine provider-credential restore.

## Decision: re-encrypt secrets at the archive boundary

Do not export or import the source master key, OS keyring entry, fallback salt, machine ID, or passphrase-derived fallback key.

Instead:

1. On backup, use the authenticated account ID from the server request, never a client-supplied owner ID.
2. Enumerate that account's supported provider configurations through `AccountProviderConfigStore`. This must decrypt every configured entry; any unreadable entry aborts the entire backup.
3. Validate and serialize those provider configurations into a dedicated archive member. The archive's AES-GCM passphrase encryption protects this temporary plaintext representation.
4. Exclude the raw `providers.vault` from the ordinary file tree so the source machine's ciphertext is not mistaken for portable data.
5. On restore, authenticate/decrypt the archive and validate the account binding and provider schema before publishing any files.
6. Restore ordinary account data without the source `providers.vault`.
7. Import provider configurations through the destination's `AccountProviderConfigStore.set_provider()`, which encrypts them using the destination's existing local master key. Never replace the destination master key.
8. If any provider import or file publication fails, roll back the restore as a whole; do not leave a half-restored account. Existing account data must never be overwritten.
9. Wipe temporary plaintext buffers/files on a best-effort basis and keep temporary directories owner-only. Python immutable strings cannot be reliably zeroized, so minimize their lifetime and never log them.

## Scope boundaries

- **Member-owned data:** only the authenticated member's hashed user directory.
- **Provider credentials:** portable only through decrypt-then-re-encrypt; never copy the raw encrypted vault as the portable representation.
- **Central provider configuration:** excluded from member backup. It requires a separate admin-only server backup with explicit confirmation because it affects the whole household.
- **WhatsApp:** session DB and media remain account-bound. Do not move a session between member identities. Initial portable backup should exclude live WhatsApp session credentials unless a separate, tested re-pair/restore flow exists; report that WhatsApp must be paired again on a new installation. Media may be included only if the archive UI clearly reports it and limits are enforced.
- **Legacy global vault and unowned memory:** excluded. No automatic adoption or ownership inference.
- **Account database, JWT signing secret, OS keyring and fallback key material:** excluded from member archive.

## Required implementation changes

### Provider store

Initial implementation on `main`:
- `export_backup_config(owner_id)` returns validated supported provider configurations and aborts on decryption/validation failure.
- `import_backup_config(owner_id, configs, _target_dir=...)` validates the full map and writes a new encrypted destination vault using the destination installation's local key. Restore can target its private staging directory; existing vaults are never overwritten.
- The import staging path is constrained to the data root and an ELARA restore staging directory.
- The member archive excludes the raw `providers.vault`; portable configs are included as a dedicated JSON member inside the outer AES-GCM encrypted archive, with a 64 KiB size limit.
- A separate `provider-config-only` scope is available for the reserved central provider identity. It contains no account files and is exposed only through admin-checked routes: `POST /v1/admin/backup/central-provider` and `POST /v1/admin/backup/central-provider/restore`.
- Restore re-encrypts provider configs before publishing the staged account directory. Central provider settings remain excluded.
- Live WhatsApp directories and the per-account `google_drive.vault` refresh-token vault are excluded; restore reports that WhatsApp re-pairing and Google Drive reconnection are required when applicable. Inventory reports provider names and repair/reconnect status while counting only portable files/bytes.
- Legacy archives containing raw machine-bound provider vaults or WhatsApp session state are rejected rather than restored incorrectly.
- Authenticated API tests cover provider backup download and restore with distinct source/destination keyrings. Portable archive tests verify Google Drive OAuth refresh-token vault bytes never leave the source machine.

Remaining: full failure-injection/rollback coverage for admin scope, stronger atomic directory publication review, and real second-machine acceptance.

Central provider store must not be reachable through these member backup methods.

### Archive manager

- [x] Add a versioned archive manifest describing included data categories, account binding, creation time, and format version (format 3, with format 1/2 compatibility).
- [x] Exclude `providers.vault` and live WhatsApp directories from raw file traversal.
- [x] Store provider configs in a dedicated member only when present, protected by the archive passphrase encryption.
- Restore must reject duplicate, traversal, symlink, unexpected-root, and unsupported-version entries.
- Validate all archive members and provider schemas before filesystem publication.
- Publish with atomic same-filesystem staging and a no-overwrite operation. Do not rely on a check-then-rename sequence that can overwrite a concurrently created destination.
- Roll back staged files and imported provider state if any step fails.
- Preserve current size limits and add compressed-size, expanded-size, and provider-count limits.

### API and UI

- Inventory should identify included categories without returning secret values.
- Backup/restore UI must warn users to keep the passphrase separately; ELARA cannot recover a lost passphrase.
- Restore must explain that WhatsApp needs re-pairing on a new installation.
- Never send passphrases or provider secrets to logs, analytics, URLs, or browser local storage.
- Use the authenticated account identity exclusively; a backup for another identity must be rejected.

## Required tests before implementation is called complete

1. Provider backup contains no plaintext in the encrypted output and restores credentials on a fresh installation with a different local master key.
2. Wrong passphrase, wrong account, corrupted ciphertext, malformed provider JSON, and unsupported provider all fail without publishing files.
3. A single unreadable source provider credential aborts backup; no partial archive is returned.
4. Destination provider credentials are re-encrypted under the destination key; the source master key is unchanged and destination master key is unchanged.
5. Existing account data and provider settings are never overwritten by restore.
6. Failure during the second provider import rolls back the first import and staged files.
7. Member backup cannot include or restore central provider configuration or another user's directory.
8. WhatsApp live session files are excluded from portable restore; same-account media policy is explicit and tested.
9. Cross-platform CI covers Windows, Linux and macOS path/atomic-publish behavior.
10. A real second-machine restore is performed before release readiness is upgraded.
11. Browser chat export/restore includes only the authenticated owner's rows, preserves message order, and rejects conversation-ID collisions without publishing partial account data.

## Release wording

Until these tests and the real second-machine acceptance pass, describe the current feature only as an encrypted account-data archive. Do not claim portable provider credentials, full household backup, or complete machine migration.


## Implementation review — 2026-12-15

A source review of `src/elara/security/account_backup.py` and its current tests confirms that the account archive is encrypted with AES-GCM, bound to the authenticated account key, stages extracted files on the destination filesystem, rejects existing non-empty account directories, and removes the temporary stage on ordinary exceptions. Provider credentials are exported as portable configuration and re-encrypted by the destination provider store; raw provider vaults, live WhatsApp state, and the machine-bound Google Drive vault are excluded.

### Blocking restore-publication gap

The current restore path still uses a check-then-publish sequence: it checks whether the destination exists/is empty, later removes an empty destination with `rmdir()`, and then calls `stage.rename(destination)`. This is not a portable atomic no-overwrite directory publication primitive. Another process can create or replace the destination between those operations; POSIX rename semantics may replace an empty destination directory. The existing test proves that a pre-existing non-empty destination is preserved, but it does not exercise a concurrent destination-creation race.

**Status: unresolved; do not call restore publication race-safe or the backup feature release-complete.** Before changing this code, select and implement a supported no-replace publication strategy for Windows, Linux, and macOS (including behavior when the platform/filesystem lacks the required primitive). Add deterministic race/failure-injection tests proving a concurrent destination is never replaced, and prove interrupted publication leaves either the original destination or a recoverable staged state. Do not silently fall back to ordinary POSIX `rename()` semantics.

### Verification boundary

The Smart CI run on 2026-12-14 completed successfully, but its pytest step was skipped because the changed paths were workflow-only and delegated to dedicated workflows. It did not execute `tests/security/test_account_backup.py` or prove this restore path. A full test run and cross-platform publication tests remain required.


## Browser conversation backup — implementation in progress

Format 3 member archives include a dedicated encrypted `chat-data.json` member. It is generated by `ConversationStore.export_owner_backup()` using the authenticated owner identity, and restored through `restore_owner_backup()` with strict field/size/role validation and one SQLite transaction. Conversation IDs and message order are preserved. The shared database is not copied wholesale, and a collision with any existing conversation ID causes restore to fail without publishing the staged account directory.

Focused regression coverage checks that Alice's archive contains only Alice's conversations, that her transcript is restored with order intact, and that Bob's conversation remains absent; another test injects an ID collision and verifies the account directory is not published. CI is pending for this implementation. API-level backup/restore coverage and real second-machine acceptance remain outstanding.

Older format 1/2 archives remain readable and restore without chat history because those formats did not contain it. Provider-only archives remain separate and never contain member conversations.


## Backup inventory chat metadata

The authenticated account backup inventory now reports `conversations`, `messages`, and `chat_bytes` alongside account-file metadata. Counts and byte totals are queried with an owner filter against the shared conversation database, so a member's inventory never includes another member's chat rows. `chat_bytes` is the UTF-8 byte total of stored conversation IDs, titles/timestamps, and message roles/content/timestamps; it excludes SQLite indexes, database pages, and archive serialization overhead. Chat-only accounts are included even when they have no per-account files. Inventory returns metadata only and never transcript contents. Focused unit and authenticated API tests cover owner isolation and the chat-only case; CI verification is pending.

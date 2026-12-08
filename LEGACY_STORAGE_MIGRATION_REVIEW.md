# Legacy Storage Migration Review

**Review date:** 2026-12-08  
**Branch:** `main`  
**Scope:** Source-level review of provider-vault encryption continuity and memory ownership. This is not a full security audit.

## Findings

### 1. Legacy encrypted credential vault

The legacy `SecurityEngine` default vault is `~/.elara/vault/credentials.vault`. Its Fernet migration source is `~/.elara/vault/credentials.enc` plus `credentials.enc.key`.

The newer account-scoped provider configuration does not use that path. It stores one encrypted `providers.vault` under `get_data_dir()/users/<sha256-owner-id>/`. Central-provider mode uses the reserved server-owned owner key.

The legacy `MigrationEngine` migrates Fernet browser credentials into a `CredentialVault`; it does not establish which legacy credential belongs to which Google/guest account, and it does not automatically populate the new central-provider configuration. Therefore, importing the old global vault into the central provider owner would risk sharing unrelated credentials with every family member.

**Decision:** Do not automatically import the legacy global vault into the central provider store. Keep the old files and migration backups intact. A future migration must be an explicit admin-led adoption flow, show the credential inventory without exposing secrets, require the admin to select provider credentials, and verify the original encryption key remains accessible before writing to the new vault.

### 2. Encryption-key continuity

The vault's master key is stored in the OS keyring when available. If the system keyring is unavailable, the fallback stores encrypted key material and salt in a separate platform config directory:
- Windows: `%LOCALAPPDATA%/elara`
- macOS: `~/Library/Application Support/elara`
- Linux: `$XDG_CONFIG_HOME/elara` or `~/.config/elara`

The encrypted vault file alone is therefore not a complete backup. Moving it to another machine, OS account, or a new data directory without the corresponding OS keyring entry or fallback key material can make it unreadable. The fallback derivation also binds to machine and user identity (and optional `ELARA_MASTER_PASSPHRASE`).

**Decision:** Any vault backup/restore or migration must include a tested, protected key-continuity procedure. Never copy only `providers.vault` or `credentials.vault` and claim credentials are backed up.

### 3. Legacy memory ownership

The legacy standalone Core memory default was `data/memories.json`. The older `LayeredMemory` default workspace `.` persisted user-approved memories at `data/memories.json` and consent at `data/consent.json`.

Current authenticated memory workspaces are isolated under `get_data_dir()/users/<sha256-owner-id>/`. A legacy shared/default file has no reliable owner ID, so it cannot safely be assigned to every account or guessed to belong to the first Google user.

**Decision:** Do not automatically fan out legacy memory or consent files to family accounts. Preserve the originals. Provide a first-admin adoption/export flow only after ownership is explicitly confirmed; otherwise leave the legacy data untouched and explain how to archive it.

### 4. Remaining acceptance work

- Add an admin-visible inventory/adoption workflow for legacy memory and provider credentials, with explicit ownership confirmation.
- Test backup and restore of encrypted vault plus its key material on the same machine and on a documented migration target.
- Verify corrupt/missing key material fails closed without replacing the original vault.
- Keep WhatsApp session databases and media account-bound; do not merge or copy between users.
- Run real Windows, Linux/macOS, and Android-browser acceptance before declaring release readiness.

## Source files reviewed

- `src/elara/providers/account_config.py`
- `src/elara/security/keyring.py`
- `src/elara/security/vault.py`
- `src/elara/security/migration.py`
- `src/elara/security/engine.py`
- `src/elara/api/memory_routes.py`
- `src/elara/memory/consolidated.py`
- `src/elara/memory/memory.py`
- `src/elara/paths.py`

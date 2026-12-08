# Google Drive Backup Design

**Date:** 2026-12-08  
**Status:** Encrypted member/admin archive APIs and owner-bound Google Drive OAuth connection are implemented. Drive file upload/list/download/restore integration remains outstanding.

## User requirement

Each member should be able to store their own ELARA backup in their own Google account's Drive. The administrator should be able to store their personal backup and a separate backup of shared ELARA administrator data (initially the centrally configured AI providers) in the administrator's own Drive.

## Backup boundaries

### Member backup

Use the existing authenticated member archive:
- Member-owned data only.
- Member's provider credentials are decrypted only to create the portable provider-config member, then protected by the archive passphrase.
- Raw local provider vault, OS keyring, machine-specific key material, central provider settings, account database, JWT signing secret, and WhatsApp live session state are excluded.
- Restore remains bound to the same member identity and never overwrites existing account data.

### Administrator backup

Keep two separate archives:
1. The administrator's normal member backup, created through the member backup endpoint.
2. A separate administrator-only central configuration archive, initially containing only centrally managed provider settings.

The central provider-only archive and admin-only API endpoints are now implemented on `main`:
- `POST /v1/admin/backup/central-provider`
- `POST /v1/admin/backup/central-provider/restore`

These use a distinct `provider-config-only` archive scope. They reject member-data archives and never include files from the central account directory. The restore route supports a cache-invalidation callback so running user Cores reload the restored provider settings. CI and acceptance remain pending.

Do not silently add central provider credentials to ordinary member archives. Do not describe the central configuration archive as a full server backup. User database, JWT signing secret, machine keyring, active WhatsApp sessions, logs, and runtime queues are not part of this first admin archive.

## Google Drive authorization

- Request Drive access incrementally, only after the member explicitly chooses Drive backup.
- Prefer the narrow `drive.file` scope and create/manage only ELARA backup files/folders. Do not request broad Drive read/write access unless a concrete requirement cannot be met with this scope.
- Use the OAuth identity already linked to the authenticated ELARA account; do not let a client provide an arbitrary Drive owner ID.
- Store refresh credentials server-side, encrypted, and scoped to the authenticated ELARA owner. Never put refresh tokens in browser local storage, URLs, logs, or backup archives.
- Admin central backup upload must require the ELARA admin role and use the administrator's own linked Google account.
- Handle revoked consent and missing Drive scope with a clear reconnect action; never silently fall back to another family member's Google account.

## Archive protection and passphrase

- Upload only the existing AES-GCM encrypted archive. Do not upload plaintext provider config.
- The backup passphrase is not sent to Google Drive and is not stored by ELARA.
- Require the member to enter the passphrase when creating or restoring an archive. Explain clearly that a lost passphrase cannot be recovered.
- For scheduled unattended backups, do not store a plaintext passphrase. A separate user-controlled recovery-key design is required before enabling unattended encrypted backups.

## Drive storage behavior

- Create a clearly named `ELARA Backups` folder through the narrow Drive scope.
- Use timestamped backup names and include archive format version, not email addresses or secrets, in filenames.
- Verify upload completion and retain the Drive file ID, size, timestamp, and archive checksum in non-secret metadata.
- Provide list/download/delete operations only for ELARA backup files created by the app.
- Enforce local archive size limits, handle resumable uploads, retry transient network errors safely, and prevent duplicate uploads on retry.
- Retention cleanup must be opt-in and show what will be deleted before deleting anything.

## Implemented OAuth connection foundation

The following routes are implemented:
- `GET /v1/account/backup/google/status`
- `GET /v1/account/backup/google/start`
- `GET /v1/account/backup/google/callback`
- `POST /v1/account/backup/google/disconnect`

The OAuth flow requests only `drive.file` in addition to OpenID/email, asks for offline access, binds a one-time state to the initiating ELARA owner and browser cookie, verifies the returned Google identity matches that ELARA account, and stores only the refresh token in an account-scoped encrypted vault. Refresh tokens are never returned to the browser. Guest accounts without a linked, approved Google identity are rejected. The callback requires a new Google Console redirect URI configured as `ELARA_GOOGLE_DRIVE_REDIRECT_URI`.

The Settings page now exposes a Backups category with Google Drive connect/status/disconnect controls. The browser API client exposes the same actions. The OAuth callback rechecks account approval and the persisted Google identity binding before storing the token. No Drive file upload, listing, download, or restore is implemented yet.

Configuration required in Google Cloud Console:
- Add the exact `ELARA_GOOGLE_DRIVE_REDIRECT_URI` value as an authorized redirect URI for the existing OAuth client.
- Configure `ELARA_GOOGLE_CLIENT_ID` and `ELARA_GOOGLE_CLIENT_SECRET` as already required by Google sign-in.
- Set `ELARA_GOOGLE_DRIVE_REDIRECT_URI` to the public ELARA callback URL ending in `/v1/account/backup/google/callback`.
- Consent-screen verification and production publishing requirements for the Drive scope must be completed by the operator.

## API and UI sequence

1. User selects **Back up to Google Drive**.
2. ELARA confirms which categories will be included and excluded.
3. User enters the archive passphrase and grants Drive scope if not already granted.
4. ELARA creates the encrypted archive locally, uploads it to that user's Drive, verifies completion, and returns non-secret metadata.
5. Restore lists only that user's ELARA backup files, downloads the selected archive, requests the passphrase, and uses the existing authenticated restore flow.
6. Admin has an additional separate action for the central provider configuration archive; this action is hidden/rejected for non-admins.

## Required tests and acceptance

- A member cannot list, download, delete, or restore another member's Drive backup.
- Guest accounts without Google identity cannot use Drive backup until explicitly linked to a Google account and granted Drive consent.
- Revoked OAuth refresh tokens fail closed and do not redirect to another member's Drive.
- Admin central backup endpoint rejects non-admins and never exposes provider secrets in API responses or logs.
- Member archives never contain central provider configuration; central archives never contain member data.
- Drive upload retries do not create unbounded duplicate files.
- A backup downloaded from Drive restores on a clean second machine with a different local master key.
- Verify Drive quotas and upload limits with real Google test accounts before release.

## Explicit non-goals for the first implementation

- Emailing backup archives as Gmail attachments.
- Backing up or copying the ELARA JWT signing secret, OS keyring, machine identity, or active WhatsApp session tokens.
- Claiming a full-machine/full-server disaster recovery image.
- Automatic scheduled backup until a safe unattended passphrase/recovery-key design exists.

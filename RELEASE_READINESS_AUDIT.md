# ELARA Release Readiness Audit

**Audit date:** 2026-12-08  
**Branch reviewed:** `main`  
**Scope:** Broad product/release audit; this is not a claim of a complete line-by-line security review.

## Executive decision

**Status: NOT RELEASE READY.** The latest Guardian Security workflow and Core Runtime matrix (Ubuntu, Windows, macOS) passed on the reviewed revision. Those jobs validate selected test suites, not the full product or real-device installation.

The following blockers should be resolved before a public stable release.

## P0 — Release blockers

### 1. Persistent guest/local identity — foundation implemented, linking remains open

Implementation on `main` now includes:
- A server-persisted opaque guest identity in the authentication database.
- A 7-day HttpOnly browser session cookie validated against persisted guest state and revocable on logout; the signed guest token has a 30-day expiry.
- A dashboard entry point labelled "Continue without Google".
- Guest sessions receive the reader role; Google sign-in is not required for ordinary local ELARA access.
- Guest identities are separate from Google accounts and from one another.

Still required before release:
- Verified guest-to-Google linking is now implemented: OAuth + email OTP binds one approved Google account to the existing guest ID, and Google sessions continue using that unchanged ID as the data owner for memories, tasks and account backups.
- Automated linking tests now verify that the guest owner ID remains unchanged after linking, a second device signs in to the same owner ID, the guest-scoped account-backup data remains under that ID, and a second guest cannot claim the same Google account. The API Auth Security workflow passed these tests on 2026-12-08 (run 48000265231).
- Still remaining: end-to-end verification of every chat/session/provider store, link recovery UX, unlink/relink policy and full Android browser acceptance. Passing the account-backup marker test does not prove every application data store is migrated.
- Cross-device guest recovery or a clear, safe recovery/export path. Clearing browser cookies currently loses the browser's only credential for that guest identity.
- End-to-end tests proving chats, memories, tasks, providers and other stores remain isolated and are migrated atomically during linking.
- Android browser real-device acceptance and documentation of guest recovery limitations.

### 2. First-run setup is not yet hands-off

Evidence:
- JWT secret provisioning is now automatic and persistent; remaining first-run work includes provider setup, service lifecycle and complete onboarding.
- `docs/windows-home-server.md` asks the operator to set host, port and JWT secret manually, then run `elara start`.
- `install.ps1` installs the package and launcher but does not provision a persistent server service or complete first-run configuration.

Impact:
- Installation does not yet deliver the appliance-like experience requested for a family home server.

Required:
- Generate and persist a cryptographically random JWT secret during first setup in a platform-appropriate private data directory.
- Make setup idempotent and safe to rerun; never overwrite an existing secret or user database.
- Provide one clear first-run path for admin/provider configuration, followed by a simple LAN-ready screen.
- Do not require Google OAuth or SMTP to use local guest mode.
- Add clean-install and upgrade tests.

### 3. Data directory is not consistently provisioned

Evidence:
- `src/elara/api/auth_routes.py::_users_db_path` defaults to relative `data/auth_users.db` unless `ELARA_DATA_DIR` is set.
- The reviewed installers do not establish a canonical persistent `ELARA_DATA_DIR` for the server.
- Windows documentation describes logs under the user profile but does not establish the same canonical location for the auth database.

Impact:
- Data placement can depend on the process working directory, which is fragile for service startup, upgrades, shortcuts and recovery.

Required:
- Define one platform-specific application-data root and use it consistently for auth DB, sessions, conversations, provider config, WhatsApp state, backups and logs.
- Keep runtime data outside the source checkout/virtual environment.
- Add migration and backup/restore tests; uninstall must preserve user data unless the user explicitly chooses data deletion.

## P1 — Must resolve or explicitly scope before stable release

### 4. Automatic service lifecycle and recovery are incomplete

Evidence:
- `docs/windows-home-server.md` documents manual start/stop and notes that the current doctor includes a systemd check rather than a Windows service installer.
- No verified Windows/macOS service installation, boot startup, restart policy or unattended recovery acceptance run was identified in the reviewed release path.

Required:
- Implement platform service adapters or clearly scope the first release to a supervised foreground process.
- Test boot/start, crash recovery, clean shutdown, upgrade restart and stale PID cleanup on each supported OS.
- Never claim 24/7 self-management until these tests pass.

### 5. Release artifacts and release gating are incomplete

Evidence:
- `.github/workflows/release.yml` creates a Windows source ZIP and checksum.
- The release workflow does not show a dependency on the full cross-platform test and installer workflows.
- Linux/macOS source installation is tested in CI, but equivalent release artifacts/checksums are not produced by this release workflow.

Required:
- Make release creation depend on all required CI checks.
- Publish clearly named platform/source artifacts and SHA-256 checksums for supported platforms.
- Add a tagged-release smoke test that installs the exact artifact, starts the server, checks health, and exercises a minimal authenticated/guest flow.

### 6. Guardian approval is not integrated end-to-end

Evidence:
- `src/elara/security/human_approval.py` documents an in-memory protocol core not wired into ToolDecisionRunner.
- Controlled/restricted actions are deliberately blocked until the independent approver protocol is complete.

Impact:
- Terminal and controlled file operations remain unavailable. This is safer than a weak approval bypass, but capability limitations must be explicit.

Required:
- Keep controlled actions blocked until durable approver enrollment, signed action-bound approval, one-time consumption, durable audit and end-to-end tests are complete.
- Alternatively, ship the first stable release with these capabilities clearly disabled and documented.

### 7. Google OAuth/OTP deployment requirements need a polished optional path

Evidence:
- `src/elara/api/google_auth_routes.py` requires Google OAuth settings and SMTP configuration for email OTP.
- `docs/google-oauth-setup.md` documents external Google Console and SMTP setup.
- The dashboard implements OTP entry, but OAuth from another device requires a trusted HTTPS callback as described in the Windows pilot guide.

Required:
- Keep Google login optional for LAN guest use.
- Make missing Google/SMTP configuration a clear optional-feature state, not a blocker to local use.
- Provide a documented HTTPS deployment path and clear setup diagnostics.

## P2 — Quality and operational readiness

### 8. WhatsApp self-chat is a Google-account-only capability

Product requirement confirmed on 2026-12-08:
- WhatsApp self-chat pairing and all WhatsApp-specific features (QR pairing/reconnect, inbound voice notes and voice replies) are available only to users authenticated with a linked Google account.
- Guest/local users can continue using normal ELARA features, but must not be able to pair WhatsApp or call WhatsApp APIs.
- Linking a guest profile to Google must preserve the existing profile and conversation history; WhatsApp access becomes available after the account link is successfully verified.
- Each Google user must have a separate WhatsApp session and private state.

Required implementation and acceptance:
- Enforce the entitlement on the server/API and WhatsApp worker boundary; hiding dashboard controls alone is insufficient.
- Return a clear authorization response for guest attempts and do not create QR codes, sessions or background WhatsApp connections for guests.
- Test guest denial across every WhatsApp endpoint/action, Google-user pairing, session isolation between two Google users, and guest-to-Google linking without data loss.
- Document that Google sign-in is required specifically for WhatsApp, not for ordinary local ELARA use.

### 9. Python/runtime support is narrow

Evidence:
- `pyproject.toml` requires Python `>=3.14,<3.15`; installers enforce Python 3.14.

Required:
- Either test and support the declared runtime consistently, or broaden the supported range only after full dependency and OS matrix tests.
- Document minimum RAM/disk expectations and a lightweight mode for modest home hardware.

### 9. Full release acceptance is not yet evidenced

Evidence:
- `docs/windows-home-server.md` explicitly says its checklist is a manual pilot and not proof of live testing on every Windows machine.
- Current passing CI workflows cover selected automated suites, not the complete browser, provider, WhatsApp, backup/restore and real-network journey.

Required:
- Run the documented clean-install acceptance checklist on a real Windows PC and one Linux/macOS host.
- Test Android browser at common phone viewport sizes on the same Wi-Fi.
- Verify two family members, guest + registered identity, provider sharing, chat isolation, restart persistence, backup/restore and network loss/recovery.
- Keep a dated evidence report with exact OS/runtime versions and sanitized logs.

## Release sequence

1. **Foundation:** canonical data directory, generated persistent secrets, idempotent first-run setup.
2. **Family access:** guest/local identity, private profile storage, optional Google account linking, Android browser UX.
3. **Reliability:** service lifecycle, health monitoring, recovery, safe updates/rollback and backup/restore.
4. **Capability scope:** complete Guardian integration or explicitly disable restricted tools in the stable release.
5. **Release engineering:** cross-platform test gates, platform artifacts/checksums, tagged artifact smoke tests.
6. **Real-device acceptance:** Windows home-server pilot plus Android LAN browser and at least one additional OS.

## Evidence discipline

A passing workflow is evidence only for the jobs and tests it actually ran. A feature is not marked release-ready until implementation, automated tests, failure-path tests, documentation and the relevant real-device acceptance evidence exist.


## 2026-12-08 follow-up: guest recovery and persistent storage

- Added one-time guest recovery credentials. Only a SHA-256 digest is stored; issuing a new code replaces the previous code; successful recovery consumes the code and increments the guest token version to revoke old sessions. The sign-in screen supports recovery, and the account menu can rotate the code.
- Recovery regression suite initially had one test-only failure caused by a missing `hashlib` import (346 passed, 1 failed); the import fix was pushed in commit `65ae29844fccd831264121c848ec9f4cd23596be`. The corrected run has not yet been confirmed green.
- Memory workspaces, provider vaults, per-user Core memory files, and the task database now resolve their default root through `get_data_dir()`, honoring `ELARA_DATA_DIR` and platform-specific persistent locations. Explicit paths passed by tests/operators remain supported.
- SessionStore now also defaults to the platform persistent data directory (`sessions.db`) rather than a working-directory-relative path. Its schema/API still does not carry authenticated owner IDs, and repository usage is not yet connected to the authenticated family chat boundary; do not treat this generic session subsystem as family-private conversation history until owner scoping and authorization are implemented and tested.
- CI for the newest path changes is queued/in progress at the time of this audit update; do not treat these commits as verified until the relevant workflow runs finish successfully.


## 2026-12-08 follow-up: ownership boundaries and storage review

- Latest backup path alignment changes passed API Authentication Security Tests (48002074057) and Guardian Security Tests (48002062167).
- Task API creates, lists, reads, cancels and approves tasks using the authenticated JWT subject; schedules and templates are owner-scoped. Task worker resolves each owned task against that owner's Core before execution. Keep regression coverage for cross-account read/mutation and schedule isolation.
- Generic SessionStore remains a shared SQLite schema without owner_id; SessionManager CRUD methods are unscoped. It is not safe to expose as multi-user chat history until owner-bound session creation, lookup, message operations, search and deletion are implemented together. Existing authenticated memory API/workspaces are separate and use the JWT subject.
- Direct TaskStore() construction previously defaulted to relative data/tasks.db, even though the server initializer supplied the canonical path. Constructor now also defaults to get_data_dir()/tasks.db; explicit paths remain supported. A regression test covers this default.

- Follow-up source trace checked the application Core, API server, central runtime, and agent orchestrator: none imports or wires `SessionManager`, `SessionStore`, or `get_session_manager()`. The generic session subsystem is currently a standalone library/tested subsystem, not the active authenticated family-chat persistence path. Do not retrofit owner IDs into it blindly; first define the real chat API/storage boundary, then introduce owner-scoped persistence there.

### Browser chat persistence and ownership trace (2026-12-08)
- The active browser chat endpoint is `POST /chat` in `src/elara/api/server.py`. It authenticates the request, derives the owner from the JWT subject, and calls `get_user_core(owner_id)`; this provides a per-account Core and account-specific memory workspace.
- The endpoint's `ChatRequest` accepts only `message` and `task_type`. The browser client currently sends `{message, context}`, but `context` is not part of the Pydantic request model and is not consumed by the endpoint.
- `ElaraCore.process()` supports a `conversation_history` argument, but the browser endpoint does not pass one. The UI's `PanelChat.messages` is in-memory JavaScript state only. Therefore browser chat transcript/history is not persisted and context is not carried between requests or restored after refresh. Per-account memory is not equivalent to a chat transcript.
- WhatsApp account runtimes maintain separate in-memory per-chat histories, isolated by account runtime, but those histories are also not durable across process restart.
- The generic `SessionStore` remains unwired and is not the active chat persistence implementation.
- Release blocker: implement a dedicated authenticated chat-conversation store with an immutable owner ID on each conversation, enforce owner scoping on create/read/list/append/delete, pass bounded history into `ElaraCore.process()`, and return only conversations belonging to the JWT subject. Add cross-account isolation, restart persistence, migration, and browser refresh/reconnect tests before claiming family chat history is ready.


### Initial conversation-store implementation (2026-12-08)
- Added `src/elara/chat/repository.py` with a dedicated SQLite `ConversationStore` defaulting to `get_data_dir()/conversations.db`.
- Store operations require an explicit non-empty owner ID; conversation list/get/messages/append/delete queries are owner-scoped. Ownership is never updated by the store API.
- Message roles are restricted to user/assistant, content is bounded, message append is transactional, and conversation deletion cascades to messages.
- Added focused tests for cross-owner access denial, restart persistence, deletion cascade, input validation, and owner requirement in `tests/chat/test_repository.py`.
- These commits add the persistence primitive only. The FastAPI endpoints, JWT-derived owner wiring, bounded history passed into `ElaraCore.process()`, browser conversation list/restore, and API-level cross-account tests are not yet implemented. Do not call chat persistence integrated or release-ready.
- No GitHub Actions run was returned for the test commit at the time of this audit update; tests have not been represented as passing.


### Authenticated conversation API integration (2026-12-08)
- Added `src/elara/api/chat_routes.py` with authenticated list/create/read-messages/delete endpoints. Owner identity is derived from the validated JWT subject via `get_current_user`; no owner ID is accepted from the client.
- Updated `POST /chat` to create or resolve an owner-scoped conversation, persist the user turn, pass prior stored turns as `conversation_history` to Core, persist the assistant response, and return `conversation_id`. Foreign conversation IDs return 404. Provider exceptions now return HTTP 503 rather than a false successful response.
- Added API-level route tests for cross-account list/read/delete isolation and missing authentication in `tests/api/test_chat_conversation_routes.py`.
- GitHub Actions did not return a workflow run for test commit `3272bf491bc960f7559184d14f0b2fbd832b03b3` at the time of this update. Runtime tests have not yet been verified by CI.
- Remaining P0: browser UI must consume conversation list/create/history endpoints, preserve the returned conversation ID, and restore history after refresh. Need API tests for `POST /chat` ownership/history/provider failure and real browser acceptance. Do not mark family chat persistence release-ready yet.


### Browser chat UI integration (2026-12-08)
- `ui/scripts/api.js` now exposes conversation list/create/read/delete methods and sends `conversation_id` with each `/chat` turn.
- Active dashboard entry point is `ui/scripts/main.js` (not the older `app.js`). Chat panel now loads the user's conversation list, restores the newest conversation on entry, opens prior conversations, starts new conversations, refreshes stored messages after each reply, and supports deleting all of the current user's conversations.
- Added conversation route/repository tests to the API security workflow trigger and pytest command. This was necessary because the prior workflow did not include the new test files.
- Workflow run #428 (run ID `48003661242`) was observed in progress after the CI change; no passing result is claimed yet. The earlier run #427 was cancelled while a newer run superseded it.
- Still required: confirm CI passes, add end-to-end tests for `POST /chat` history/ownership/provider failure, test browser refresh and multi-account separation on a real device, and address pending legacy-data migration before public release.


### Conversation-store CI regression and correction (2026-12-08)
- API security workflow run #428 exposed a real persistence defect: `ConversationStore.create()` used a custom connection context manager that closes SQLite connections without auto-committing. New conversation rows therefore disappeared, causing seven failures (351 passed, 7 failed).
- Fixed by explicitly committing the conversation INSERT before reading it back (commit `f0b61e827fa22523067662dd7834215e113d0703`). Updated the existing `/chat` regression to expect `conversation_history` and verify both user and assistant turns are persisted (commit `76f2a2daef1d5c2795bb038a9b8316ae677d70b8`; equivalent main-branch update `3f9992cfc82562cf0c4b5ead3ea9d51dbf4159fe`).
- Workflow run #429 caught the now-fixed expectation mismatch in the old API test (357 passed, 1 failed). CI path filters now include `tests/test_api_server.py`; run #431 was observed in progress after the main-branch test update. No green result claimed until the full job completes.



### Post-CI edge-case hardening (2026-12-08)
- Confirmed API Authentication Security Tests workflow run #432 completed successfully, including dependency install, JavaScript syntax check, and API regression suite.
- Added validation to conversation API owner extraction: a missing/blank JWT subject now returns HTTP 401 rather than being converted to the literal owner string `"None"` (commit `bf1139de3bb11868ae6085d2560eb59784315624`). Added route regression (commit `d9fe99f2c5ec8962ca8dced6d6ea92150a819196`).
- Added whitespace-only message rejection with HTTP 422 before creating/appending a conversation (commit `bad920b5fd04918a7dca04ea2f7889b410e16397`), plus regression test (commit `9d0be3ce26e14123cd8475f68716f93210f57d5b`). These new changes are awaiting CI; do not count them as verified yet.

- The whitespace regression initially referenced pytest without importing it; corrected with commit `56715b81ecb68e60b4ebd8160baad4c45157b897`. CI run #437 was queued after that correction. Runs #433–#435 were superseded/cancelled during rapid pushes; run #436 was still running at last check. The earlier run #432 remains the last confirmed green run.


### Legacy authentication database migration (2026-12-08)
- Added `src/elara/data_migration.py` with a fail-safe SQLite migration helper. It uses SQLite's backup API (so committed WAL data is included), writes a temporary database beside the destination, and publishes with an atomic no-overwrite hard link. The source database is never deleted or modified.
- Auth initialization now checks the legacy `data/auth_users.db` in the process working directory and beside the installed source tree before creating the canonical `get_data_dir()/auth_users.db`.
- If the canonical database already exists, migration is skipped; it is never merged or overwritten automatically. Corrupt legacy data or a platform/filesystem that cannot safely publish the copy causes a clear startup failure while preserving the original.
- Added tests for successful copy, source preservation, existing-destination protection, missing-source no-op, corrupt-source fail-safe, and auth path integration. CI workflow path filters and test command include the new module and tests.
- Scope remains limited: this first migration handles the legacy auth database only. Legacy task/session stores, old provider vault layouts, and other files still require separate inventory and migration work before release.


### Task/session database migration coverage (2026-12-08)
- Confirmed API/security workflow run #441 passed after the first auth-database migration implementation.
- Extended the safe SQLite migration helper with ordered legacy-path discovery.
- Default `TaskStore` and `SessionStore` initialization now look for legacy `data/tasks.db` and `data/sessions.db` in the working directory and installation source tree before creating canonical databases. Explicit custom database paths are not migrated or altered.
- Added integration tests for both stores and included the source files and migration tests in the API/security workflow.
- These task/session migrations copy the old database byte-consistently through SQLite backup and preserve the original. They do not rewrite legacy task ownership: ownerless historical tasks remain ownerless and must not be exposed to family accounts.
- Remaining legacy-data work: inventory and migration of old provider-vault/config files and per-user memory workspaces; validate encrypted-vault key continuity before any vault migration. Browser conversation persistence is already on its own canonical store. WhatsApp session/media migration needs separate account-bound handling and must not merge users' sessions.


### Provider-vault integrity and migration safety (2026-12-08)
- Found a data-loss hazard in `CredentialVault._load_vault()`: any parse/decrypt/version error was caught and converted into an empty in-memory vault. A later credential write could then overwrite the only encrypted copy. It now fails closed with a clear error and preserves the original file (commit `1aae2e3fe53cbe577e1fcf310fd22c8ad3a4a6b1`).
- Added a regression test that opens a corrupt/unsupported provider vault, expects a failure, and verifies the exact original bytes remain unchanged (commit `32dadbc8b6dfad00572d510f5d56653992e93c4e`). CI workflow now includes the vault source and provider-config test module (commits `0b7f50d9616fc3fc3712045286a3341aeda3d267`, `62d11a40613af2adce5be71c9acebbe73066abfc`).
- Provider vault migration is deliberately not automated yet. The legacy global vault may contain credentials beyond provider configuration, and encrypted data is readable only if the original OS keyring or machine-bound fallback key remains available. Copying it into the central provider owner without a verified key-continuity and credential-ownership procedure risks inaccessible secrets or accidental sharing.
- Memory migration is also deferred pending a reliable mapping from legacy memory files to the stable internal account ID. A shared/global legacy memory file must never be copied into every family member's workspace.


### Default memory path and legacy ownership review (2026-12-08)
- Found that standalone/default `ElaraSettings` still wrote to relative `data/memories.json`, which depends on the launch working directory and bypasses the new platform data directory.
- Default memory storage now resolves to `get_data_dir()/memories.json`; explicit `ELARA_MEMORY_PATH` remains supported. Added regression coverage for the platform path and explicit override. CI workflow includes the changed settings and test (commits `cf9e1e5b75582644be1a6a7f590794cd7931f464`, `f3069bacc3a8d5e48b3ad8a65763b08eb3a2a8ea`, `workflow updated in this change`).
- Legacy ownership finding: old default `data/memories.json` is a single shared/standalone file and has no reliable owner identifier. It must not be copied into every `data/users/<hash>` account. Automatic migration is deferred until an explicit first-admin adoption flow can verify and assign ownership; original file must remain intact until successful adoption.
- `LayeredMemory` also persists consent at `<workspace>/data/consent.json` and its MemoryStore at `<workspace>/data/memories.json`. Current authenticated memory workspaces are hashed per-account directories. Working and episodic buffers are in-memory by default; semantic memory has no disk persistence in the current implementation. This is distinct from the Core `MemoryStore` file.
- Documentation still contains stale claims about `data/memories.json` and `~/.elara/`; reconcile docs with actual platform paths before release.


### Verified follow-up results (2026-12-08)

- Cross-platform migration workflow run #269 (48006717847) completed successfully on **Ubuntu, Windows and macOS**. The matrix executed the legacy SQLite migration test suite on all three operating systems, including the no-overwrite publication behavior. This is CI evidence only; it does not replace upgrade testing against real user installations.
- API Authentication Security workflow run #450 (48007227225) completed successfully after adding three direct /chat endpoint regression tests:
  - a second turn receives the persisted user/assistant history from the same conversation;
  - a conversation belonging to another account returns 404 without invoking that account's Core or exposing messages;
  - a provider failure returns 503, preserves the submitted user message, and does not persist an assistant response.
- These results supersede the earlier pending/unknown CI notes above for the migration matrix and browser chat API integration. Browser refresh, Android viewport behavior, real multi-device use and full clean-install acceptance remain unverified.
- The release decision remains **NOT RELEASE READY**. In particular, installer/service lifecycle, encrypted-vault backup and key continuity, explicit adoption of legacy unowned memory, release artifact gating, and real-device acceptance remain open.


### Fallback keyring recovery hardening (2026-12-08)

- Source review found that `FallbackKeyringBackend._read_encrypted_master_key()` returned `None` for both an absent key and a present-but-unreadable key. `KeyringManager.ensure_master_key()` could then generate and store a replacement, risking permanent loss of access to the existing encrypted vault.
- Changed the fallback backend to raise `KeyringError` when an existing encrypted master-key file cannot be decrypted or does not contain a 32-byte key. A genuinely absent key still returns `None` and can be created normally.
- Added regressions for changed machine identity and corrupt key-file bytes; both assert `ensure_master_key()` fails and preserves the existing encrypted key file (and salt where present).
- Added `src/elara/security/keyring.py` and `tests/test_security_engine.py` to the API/security workflow path filters and test command.
- Implementation commits: `ed7b2e8329cdb01d3cbf9cbd22d1200c5acd5096`, `3f76b30bfe79089caaa9b56a902a972ccac8749b`, `ce2db0984c172527eb4721b97e0b2e754b01982a`. The workflow-run lookup has not returned a run for this final commit yet; do not mark these regressions CI-verified until a successful run is observed.
- This is a fail-closed protection, not a complete portable backup/restore solution. A future restore workflow must securely preserve or re-establish the master key, fallback salt, machine/user identity or an explicitly supported recovery secret; it must verify decryption before replacing any live vault.


### Credential vault fail-closed behavior (2026-12-08)

- Follow-up source review found three paths that could conceal key mismatch: `retrieve_credential()` returned `None` on decryption failure (indistinguishable from an absent provider credential), `export_credentials()` silently skipped undecryptable entries, and key rotation skipped undecryptable entries before replacing the master key.
- Hardened retrieval to raise a clear `ValueError` on decryption failure; credential export now aborts instead of producing a partial export; key rotation decrypts every entry before changing the key and aborts if any entry is unreadable. If writing the rotated vault fails, the implementation restores the prior in-memory key/crypto state and attempts to restore the prior keyring key.
- Added regression tests for wrong-key retrieval, partial-export prevention, and rotation abort preserving the original key and on-disk vault.
- Commits: `a216f687beeaffa02b40583f93340f8f7c370b51`, `ec09c4f2c46cf789bb5dd78ccfc59dcce06265e6`, `74b0ff07f52a1d81757bfeeb7db7b1b656059180`.
- CI lookup for the latest test commit has not returned a run yet; these tests remain pending CI verification.
- Portable backup is still incomplete: the account archive copies encrypted per-user `providers.vault`, but does not include a safe portable key-recovery mechanism. On a different machine, the destination keyring may hold a different master key, so copied provider credentials may be undecryptable. The central provider vault is also outside the per-user account archive. Do not advertise the current account archive as a complete provider-credential backup or cross-machine restore solution.


### Portable backup design decision (2026-12-08)

- Security CI run #454 passed after the credential retrieval/export/key-rotation fail-closed changes: https://github.com/nomanahmedsalaar-ship-it/ELARA/actions/runs/48008097525.
- Added `PORTABLE_BACKUP_DESIGN.md` (commit `1abfb1592a9747c0d9a0613b17786a97f68fd355`). Decision: never export or copy the source machine's master key, OS keyring entry, fallback salt, or machine-bound key material. Portable provider backup must decrypt only the authenticated member's provider configs into the passphrase-encrypted archive, then re-encrypt them using the destination installation's local key on restore.
- The design excludes central provider config from member backups; it also requires live WhatsApp session secrets to be excluded until a separate tested re-pair/restore flow exists. It specifies all-or-nothing validation/restore and cross-platform plus real second-machine tests.
- This is a design document only. The current archive still copies raw per-user `providers.vault` ciphertext and is not a complete cross-machine provider restore. Do not mark portable provider backup complete or release-ready.


### Portable provider backup integration (2026-12-08)

- API Security run #458 passed for the initial provider-store import/export primitives: https://github.com/nomanahmedsalaar-ship-it/ELARA/actions/runs/48008729420. Core run #273 has Ubuntu and Windows test steps passing; macOS remained queued at last inspection: https://github.com/nomanahmedsalaar-ship-it/ELARA/actions/runs/48008729467.
- Implemented format-2 encrypted account archive integration on `main`: provider configs are decrypted from the authenticated account's per-user provider vault and stored only as a dedicated member inside the outer passphrase-encrypted archive; raw `providers.vault` is excluded. Restore validates the provider map and stages a fresh provider vault encrypted under the destination machine's local key before publishing account data.
- Live WhatsApp directories are excluded from portable archive; restore response includes `whatsapp_repair_required`. Legacy archives containing raw machine-bound `providers.vault` or WhatsApp state are rejected rather than silently restoring unusable session/key material.
- Central provider configuration remains excluded from member backups. Admin-wide central backup remains a separate, not-yet-implemented feature.
- New tests cover different source/destination master keys, credential recovery, exclusion of raw vault ciphertext and WhatsApp session bytes, and aborting backup when provider decryption fails.
- Relevant commits: `477ba0c`, `c14338c`, `99c46d2`, `fe7dc2c`, `bd58284`, documentation `8f207fb`.
- Latest integration commits have not yet been verified by CI. This is initial implementation, not release acceptance. Still required: full failure injection/rollback tests, archive manifest compatibility review, atomic directory publication review, API-level portable restore test, Windows/macOS CI, and real second-machine acceptance.


### Portable archive v2 CI correction (2026-12-08)

- First integration CI run #463 exposed a manifest-version check that still accepted only format 1; three restore tests failed (the new format-2 archive and an API restore case were rejected). This was a real implementation bug, not an infrastructure failure.
- Fixed the check to accept supported formats 1 and 2 in commit `02954a150deeac81a33c0c84b78b68d6efbf3618`. The new portable-provider regression test exercises format 2. Follow-up API Security run #464 is in progress at last check: https://github.com/nomanahmedsalaar-ship-it/ELARA/actions/runs/48009383548.
- Do not mark portable backup integration verified until #464 and the cross-platform Core matrix complete successfully.


### Portable backup follow-up verification and inventory (2026-12-08)

- API Security run #464 passed after the manifest-v2 acceptance fix: 424 tests passed, including the portable provider backup/restore round-trip and prior account restore regressions: https://github.com/nomanahmedsalaar-ship-it/ELARA/actions/runs/48009383548.
- Core run #275 passed on Ubuntu, Windows and macOS, including provider-store tests and the macOS installer smoke test: https://github.com/nomanahmedsalaar-ship-it/ELARA/actions/runs/48009226157.
- Added an authenticated API-level test for downloading/restoring provider credentials with distinct source/destination keyrings. Added 64 KiB provider-config archive limit and corrected archive entry count for manifest + provider member. Backup inventory now reports provider names and WhatsApp re-pair requirement, while file/byte totals exclude machine-bound vault and WhatsApp directories.
- Latest CI for these final follow-up changes is run #468 and remains in progress: https://github.com/nomanahmedsalaar-ship-it/ELARA/actions/runs/48009697314.
- Portable backup integration is still not release-accepted until #468 passes, failure-injection/rollback tests are added, atomic directory publication is reviewed, and a real second-machine restore is performed.


### Portable restore rollback test and cross-platform gate (2026-12-08)

- API Security run #469 passed after adding injected provider-import failure coverage; the restore test confirms staged account files are removed and no partial account directory is published: https://github.com/nomanahmedsalaar-ship-it/ELARA/actions/runs/48009828531.
- Added `tests/security/test_account_backup.py` to the Core Runtime matrix on Ubuntu, Windows and macOS, including push/PR path filters. Run #276 is now queued/in progress: https://github.com/nomanahmedsalaar-ship-it/ELARA/actions/runs/48009908020.
- This extends platform verification to the archive/restore implementation itself; the earlier #275 success covered provider-store portability but not the account archive tests.


### Google Drive backup follow-on scope (2026-12-08)

- Added `GOOGLE_DRIVE_BACKUP_DESIGN.md` (commit `4a1768a`). This documents the requested per-member backup to each member's own Google Drive and a separate admin-only archive for central provider configuration. It favors incremental `drive.file` consent, server-side owner-scoped refresh credentials, and uploads of already passphrase-encrypted archives only.
- No Google Drive API integration exists yet. The current feature is encrypted archive download/restore through ELARA; do not claim automatic Gmail/Drive backup, scheduled backup, or full server disaster recovery.
- Unattended backup remains blocked until a safe recovery-key design exists; ELARA must not store a plaintext backup passphrase.


### Admin-only central provider archive (2026-12-08)

- Added separate provider-only archive scope to `AccountBackupManager`; this archive includes only central provider configs, never member files. Restore rejects account-scoped archives, and account restore rejects provider-only scope.
- Added admin-protected endpoints: `POST /v1/admin/backup/central-provider` and `/v1/admin/backup/central-provider/restore`. Restore invokes an app callback to invalidate cached user Cores so restored provider settings take effect.
- Added tests for non-admin rejection, central-only content, restore into a distinct local keyring, archive scope isolation, and cache invalidation. Relevant commits: `818ae1d`, `80bb627`, `e5687a1`, `85139ee`, `7e8e170`, `2411815`, `3325071`, `71c61db`.
- Latest API CI after these admin route changes is pending/in progress; latest cross-platform account-backup Core run #278 is also pending/in progress with macOS queued: https://github.com/nomanahmedsalaar-ship-it/ELARA/actions/runs/48010625792.
- Admin archive is limited to central provider configuration, not a full server backup. Google Drive upload is still unimplemented.


### Admin backup CI correction (2026-12-08)

- API Security run #477 caught a missing test-only import (`CentralProviderConfigStore`) in the new admin backup integration test; 427 tests passed and one test failed before exercising the route. Added the missing import in commit `baf0c4d`; latest run #482 is pending: https://github.com/nomanahmedsalaar-ship-it/ELARA/actions/runs/48011092438.
- Added central provider vault cache invalidation after admin restore, and wired the production route to the same central store instance used by the server. This ensures restored credentials are reloaded rather than serving stale cached vault contents.
- Core run #279 (which includes the cross-platform account-backup test suite and provider cache invalidation method) has Ubuntu passed, Windows running, and macOS queued at last check: https://github.com/nomanahmedsalaar-ship-it/ELARA/actions/runs/48010986004.


### Admin backup integration verified on API CI (2026-12-08)

- API Security run #482 passed with 428 tests, including admin-only central provider archive creation/restoration, member-vs-provider archive scope rejection, central provider cache invalidation, and member portable restore rollback: https://github.com/nomanahmedsalaar-ship-it/ELARA/actions/runs/48011092438.
- Core run #279 has Ubuntu and Windows successful, including portable account archive tests and provider-cache changes. macOS job remains queued, so the cross-platform archive matrix is not fully complete: https://github.com/nomanahmedsalaar-ship-it/ELARA/actions/runs/48010986004.
- Admin archive is provider-config-only, not full ELARA server recovery. Google Drive upload, backup retention, and real second-machine restore remain unimplemented/unverified.


### Google Drive OAuth connection foundation (2026-12-08)

- Added `src/elara/api/google_drive_backup_routes.py` and registered it in the API. Approved Google-verified accounts can initiate a separate incremental OAuth grant requesting `drive.file` with offline access; OAuth state is one-time, browser-cookie-bound and tied to the ELARA owner. Callback verifies the Google ID token identity matches the account's persisted linked Google identity and rechecks approval before saving.
- Refresh tokens are stored only in an account-specific encrypted `google_drive.vault` under the account data directory; they are never returned to browser responses. Added status/connect/disconnect endpoints and browser API client methods. Added tests for scope/consent parameters, pending-account denial, callback identity mismatch, encrypted token storage, and per-account disconnect isolation.
- Google Console requires an additional exact redirect URI configured through `ELARA_GOOGLE_DRIVE_REDIRECT_URI`. This new OAuth connection is not a completed backup feature: Drive upload/list/download/restore, retention and real-account acceptance remain unimplemented.
- New code/tests are in API Security CI; run #486 was in progress and run #487 pending at the time of this audit update. Do not treat the OAuth connection as CI-accepted until the latest run passes.


### Google Drive token isolation from portable archives (2026-12-08)

- Review found the new per-account `google_drive.vault` would otherwise be included by the generic account-file backup traversal. Fixed `AccountBackupManager` to exclude that machine-bound refresh-token vault from member archives and inventory file totals, reject legacy archives that contain it, and report `google_drive_reconnect_required` when restoring a backup from an account that had Drive connected.
- Added regression coverage that seeds a fake Google Drive token-vault file and proves it is absent from the encrypted archive and restored account directory. This is an important privacy boundary: OAuth refresh tokens must never travel with member portable backups.
- Latest CI is pending/in progress after OAuth and backup isolation changes; no pass claim until the final workflow run succeeds.


### Google Drive OAuth API CI result (2026-12-08)

- API Security run #493 passed: **435 tests passed**, including Google Drive OAuth ownership/credential isolation, callback account-binding checks, backup-vault exclusion, and dashboard JavaScript syntax: https://github.com/nomanahmedsalaar-ship-it/ELARA/actions/runs/48109311454.
- Guardian Security run #176 passed after the account backup changes: https://github.com/nomanahmedsalaar-ship-it/ELARA/actions/runs/48109284578.
- Core run #281 is still in progress: Ubuntu and Windows tests are running; macOS is queued. Do not claim the new portable archive changes passed the full OS matrix until this run completes: https://github.com/nomanahmedsalaar-ship-it/ELARA/actions/runs/48109311203.


### Core portable-backup matrix progress (2026-12-08)

- Core run #281: Ubuntu passed **202 tests**; Windows passed **201 tests with 1 skipped**. macOS remains queued, so the matrix is not fully complete yet: https://github.com/nomanahmedsalaar-ship-it/ELARA/actions/runs/48109311203.
- Added Settings → Backups UI controls for Google Drive connect/status/disconnect and documented the new `ELARA_GOOGLE_DRIVE_REDIRECT_URI` environment variable in `.env.example`. These controls only connect/disconnect the account; they do not yet upload or restore files.

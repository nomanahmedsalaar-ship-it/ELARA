# ELARA Roadmap

**Vision:** Build ELARA as an independent, persistent personal AI operating layer. ELARA must not require Hermes at runtime or reuse Hermes implementation code.

**Execution policy:** Work milestone-by-milestone. A milestone is complete only when its acceptance criteria are covered by automated tests or documented manual verification. Keep changes committed on the active development branch.


## Household deployment target

The first home deployment target is one ELARA server on the household HP Z440, accessed from phone and PC browsers over the same Wi-Fi. The agreed two-mode access model is documented in [Household Access Model](docs/architecture/HOUSEHOLD-ACCESS-MODEL.md):
- First Google/Gmail account bootstraps as administrator; later family accounts are isolated members.
- Same-Wi-Fi browsers may use a limited no-login household guest experience.
- Gmail-linked members may explicitly opt in to their own WhatsApp connection.
- Guest mode never exposes private chats, memories, Gmail, WhatsApp, provider credentials, or admin controls.
- Proactive household content is shared-scope only; personal-data-derived content remains private unless explicitly shared.
- Initial release is LAN-only; remote internet access requires a separate secure design.

## Milestone 1 — Reliable foundation (complete)

- [x] Linux, macOS, and Windows install, verify, upgrade, and uninstall paths.
- [x] Python/runtime version detection and clear dependency diagnostics.
- [x] Fresh installation reports a valid stopped/uninitialized status without treating it as an installer crash.
- [x] CLI output works on Windows terminals and UTF-8/ASCII environments.
- [x] Installer CI passes on all three operating systems, including strict exit-code checks.
- [x] Installation docs match actual supported behavior.

**Exit gate: PASSED.** Verified on 2026-12-12:
- Installer CI run [#48937905847](https://github.com/nomanahmedsalaar-ship-it/ELARA/actions/runs/48937905847): Linux, macOS, Windows fresh install, CLI help/status/import, diagnostics, genuine previous-commit-to-current-branch upgrade, uninstall; script lint all passed.
- Full Pytest run [#48937905834](https://github.com/nomanahmedsalaar-ship-it/ELARA/actions/runs/48937905834): 237/237 test files; 2,652 collected, 2,651 passed, 0 failed, 0 errors, 1 skipped; no missing reports. Includes the UTF-8/ASCII console encoding regression tests.
- Core Runtime run [#48937905808](https://github.com/nomanahmedsalaar-ship-it/ELARA/actions/runs/48937905808): Ubuntu, Windows, and macOS jobs passed.

## Milestone 2 — Core assistant

- [ ] Provider abstraction with secure API-key storage and configurable primary/fallback models.
- [ ] Conversation/session engine with streaming responses and cancellation.
- [ ] Persistent memory with explicit user controls, provenance, and retrieval tests.
- [ ] Configuration schema, migrations, validation, and safe defaults.
- [ ] First-run onboarding that can configure a provider and verify connectivity.

**Exit gate:** a new user can install ELARA, configure a model, start a conversation, restart ELARA, and continue a persisted session.

## Milestone 3 — Agent runtime and tools

- [ ] Typed tool registry with schemas, permissions, timeouts, and structured results.
- [ ] Planner/executor loop with bounded steps, budgets, cancellation, and error recovery.
- [ ] File and workspace tools with path sandboxing.
- [ ] Shell/command tool disabled by default and protected by explicit approvals.
- [ ] Tool and agent lifecycle, event stream, and audit trail.
- [ ] Unit and integration tests for denied, malformed, timed-out, and successful tool calls.

**Exit gate:** ELARA can complete a multi-step task using approved tools, while unsafe actions are blocked and auditable.

## Milestone 4 — Interfaces and integrations

- [ ] Stable local API and WebSocket/event interface.
- [ ] Terminal chat experience and background service lifecycle.
- [ ] Optional messaging adapters (WhatsApp and other providers) behind isolated interfaces.
- [ ] Plugin/connector contract with capability declarations and per-integration permissions.
- [ ] Device and notification abstractions.

**Exit gate:** the same assistant/session/tool runtime is usable from CLI and at least one optional remote interface without duplicating agent logic.

## Milestone 5 — Security, reliability, and operations

- [ ] Threat model and documented trust boundaries.
- [ ] Secret storage, rotation, redaction, and no-secret-in-logs tests.
- [ ] Authentication, authorization, approval policy, and audit-log integrity.
- [ ] Database backup/restore and schema migration tests.
- [ ] Health checks, diagnostics, crash recovery, and bounded background tasks.
- [ ] Dependency and supply-chain checks, static analysis, and security regression tests.

**Exit gate:** security tests pass; recovery and backup/restore are exercised; critical actions are permission-gated and auditable.

## Milestone 6 — Independent release

- [ ] One-command install and documented upgrade/uninstall for Linux, Windows, and macOS.
- [ ] Reproducible release artifacts, versioning, changelog, and signed/checksummed releases.
- [ ] User, admin, developer, and troubleshooting documentation.
- [ ] End-to-end acceptance suite from clean machine to configured assistant and tool-driven task.
- [ ] Explicit proof that ELARA runs without Hermes installed or running.
- [ ] Release readiness review and known-limitations list.

**Exit gate:** a clean machine can install ELARA, configure it, run assistant conversations and approved tools, update/rollback it, and operate independently of Hermes.

## Engineering rules

1. Prefer small, testable commits; never claim a milestone complete while its exit gate is failing.
2. Keep platform-specific behavior behind small adapters and test each supported platform.
3. Default to least privilege. Never execute destructive or external actions without the configured approval policy.
4. Do not hard-code credentials, provider keys, personal paths, or machine-specific assumptions.
5. Preserve user data during application upgrades and make uninstall data-retention behavior explicit.
6. Keep Hermes compatibility optional and isolated; ELARA's core must remain independent.

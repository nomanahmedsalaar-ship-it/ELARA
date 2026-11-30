# ELARA IMPLEMENTATION ROADMAP — Production-Ready, Voice-First, Hermes-Equivalent

**Project:** ELARA (cross-platform agent platform) | **Date:** 2026-11-26
**Source:** Consolidated from 6 parallel sub-agent analyses
**Status:** PAUSED — awaiting subagent re-entries to consolidate findings into this roadmap

---

## 0. Executive Summary

ELARA is a substantial codebase with strong capability coverage across LLM providers, tool catalog (43+ tools), CLI/API/Web UI, skills (15 ported), and security primitives (SecurityEngine, vault, keyring, audit). However, it is not yet production-ready as a voice-first, Hermes-equivalent assistant. The roadmap is organized into 6 phases (P0–P5), each with concrete tasks, existing components to reuse, missing components to implement, acceptance criteria, and automated/security tests.

| Phase | Focus | Status |
|-------|-------|--------|
| P0 | Security hardening (daemon, vault, auth, sandbox) | Design complete |
| P1 | Agent execution, terminal, filesystem, browser, tools | Design complete |
| P2 | Sub-agent delegation, background scheduler | Design complete |
| P3 | Memory, error recovery, scheduler | Design complete |
| P4 | Real-time voice-first conversation (EN + Roman Urdu, full-duplex) | Design complete |
| P5 | Cross-platform support (Linux, Windows, Android/Termux) | Design complete |

**Critical gate:** No application code will be modified (per user directive). This roadmap is for planning and delegated sub-agents.

---

## 1. P0 — Security Hardening (Daemon, Vault, Auth, Sandbox)

**Prerequisite:** None
**Priority:** P0 — Fix all critical security vulnerabilities first
**Owner:** Delegated to `deleg_7034e68f` (completed)

### 1.1 Existing Components to Reuse
- `src/elara/security/__init__.py` (1485 bytes) — now fully implemented
- `blob.py` (6999 B) — CryptoEngine (AES-256-GCM)
- `keyring.py` (12919 B) — SystemKeyringBackend/FallbackKeyringBackend
- `vault.py` (17494 B) — CredentialVault
- `migration.py` (8758 B) — Fernet→AES-GCM MigrationEngine
- `audit.py` (5914 B) — AuditLogger JSON
- `engine.py` (9191 B) — SecurityEngine singleton
- `tests/test_security_engine.py` (18550 B)
- `tests/test_audit_log.py` (31611 B)
- `tests/test_terminal_approval.py` (12683 B)
- `tests/test_consent_revocation_concurrency.py` (19142 B)
- `src/elara/log/audit_writer.py` — HMAC-SHA256-chained audit log
- `src/elara/tools/terminal_policy.py` — TerminalCommandPolicy
- `src/elara/api/auth_routes.py` — JWT create/decode, get_current_identity
- `src/elara/api/visual_routes.py` — voice/WebSocket endpoints

### 1.2 Missing Components to Implement (Detailed)

**Workstream A — Daemon Architecture with IPC:**
- **Reuse:** `security/__init__.py` (SecurityEngine singleton, 1485 B), `log/audit_writer.py` (HMAC-SHA256-chained JSONL audit writer), `tools/terminal_policy.py` (TerminalCommandPolicy), `api/auth_routes.py` (JWT), `api/visual_routes.py` (voice endpoints + WS)
- **(a1)** SecurityGuardian/SecurityEngine runs as separate OS process (daemon); ELARA core NEVER performs approval checks; only calls daemon via IPC
- **(a2)** Transport: Unix domain socket (Linux/macOS) or Windows named pipe; socket file in `~/.elara/run/` with 0700 perms
- **(a3)** Protocol: length-prefixed JSON RPC; request `{request_id, method, params, session_id, user_id, agent_identity}`; response `{request_id, result, error}`
- **(a4)** Auth: per-connection HMAC-SHA256 challenge (nonces) + long-lived daemon token; end-to-end session key derived per ELARA instance (HKDF)
- **(a5)** RPC methods: check_approval, provide_approval, get_decision, health, rotate_key, audit_sign, attestation_register
- **(a6)** Failure semantics (SG-009 fail-closed): IPC timeout, daemon crash, parse failure, missing auth → DENIED
- **Acceptance:** Guardian runs as separate OS process; ELARA connects via unix socket (Linux) / named pipe (Windows); kill Guardian → all tool execution fails (fail-closed); ToolExecutor calls daemon for every approval; local ToolSafetyPolicy is fast-path cache only; IPC auth with HMAC + HKDF session key; fail-closed on all failure modes

**Workstream B — Credential Vault:**
- **Reuse:** `security/blob.py` (CryptoEngine AES-256-GCM, 6999 B), `security/keyring.py` (SystemKeyringBackend/FallbackKeyringBackend)
- **(b1)** Uses AES-256-GCM authenticated encryption; master key from OS keyring (Windows/macOS/Linux), fallback to encrypted 0o600 file
- **(b2)** Per-credential unique nonce; no nonce reuse; AAD binds credential id + service
- **(b3)** Master key rotation re-encrypts all credentials without data loss
- **(b4)** Fernet vault migrates to AES-GCM on first access (versioned format, atomic write)
- **(b5)** Vault dir 0o700, vault file 0o600; no plaintext in ELARA memory
- **Acceptance:** AES-256-GCM roundtrip; wrong key / tampered blob → decryption fails; master key rotation re-encrypts without data loss; Fernet migrates to AES-GCM on first access; per-credential unique nonce; vault dir/file perms correct

**Workstream C — Authentication / Authorization Fixes:**
- **Reuse:** `api/auth_routes.py` (JWT create/decode HS256, get_current_identity, PBKDF2-SHA256 100k iterations), `api/visual_routes.py` (voice endpoints + WS role gating)
- **(c1)** Remove dev fallback secret; missing ELARA_JWT_SECRET → refusal to start or keyring-derived key; HS256 → RS256 with key rotation
- **(c2)** RBAC: READER/EDITOR/ADMIN; ToolSafetyPolicy checks role before approval
- **(c3)** /tasks/{id}/approval requires session_id + user_id; daemon validates match
- **(c4)** Rate limiting (per-session + per-IP), request size limits, WebSocket limits
- **(c5)** CORS restricted to explicit origins; no wildcard with credentials
- **(c6)** Password change required on first login for migrated accounts
- **Acceptance:** No dev JWT fallback secret; missing ELARA_JWT_SECRET → refusal to start; RBAC enforced; /tasks/{id}/approval validates session_id + user_id; rate limiting per-session + per-IP; CORS restricted; password change on first login for migrated accounts

**Workstream D — Terminal Approval Gate Enforcement:**
- **Reuse:** `tools/terminal_policy.py` (TerminalCommandPolicy allow-list + regex block + git ops)
- **(d1)** Hard-coded approved=True blocked (is_deterministically_approved required)
- **(d2)** Terminal commands require daemon authority; expired/replayed/mismatched rejected
- **(d3)** Command + session + user + deadline bound for approval reference
- **(d4)** ToolSafetyPolicy remains fast-path cache; daemon is the single source of truth
- **Acceptance:** Hard-coded approved=True blocked; terminal commands require daemon approval; expired/replayed/mismatched rejected; command/session/user/deadline bound

**Workstream E — Voice / WebSocket Auth:**
- **Reuse:** `api/visual_routes.py` (voice endpoints + WS)
- **(e1)** All voice endpoints require JWT (voice_role); non-editor → 403
- **(e2)** WS /v1/visuals/live validates JWT on upgrade; role-gated; close 4401/4403
- **(e3)** No valid JWT → close without accept
- **Acceptance:** Voice endpoints JWT required (401 unauthenticated, 403 non-editor); WS /v1/visuals/live token validation (4401/4403); no valid JWT → close without accept

**Workstream F — Audit Log Design:**
- **Reuse:** `security/audit.py` (AuditLogger JSON), `log/audit_writer.py` (HMAC-SHA256-chained)
- **(f1)** Structured JSONL; HMAC-SHA256-chained (per-secret, per-key-id); append-only; 10MB rotation × 10 files; chain.meta.json with verify()
- **(f2)** Redaction of secrets/passwords; tamper-evident via chained tags
- **(f3)** Request audit middleware records method, params, session_id, user_id, result, duration, ip, role
- **Acceptance:** JSONL format; HMAC-SHA256 chained; append-only; rotation; verify() passes; redaction of secrets; request audit middleware present

**Workstream G — Code Execution Sandbox:**
- **(g1)** seccomp-bpf container (Linux): no network, no ptrace, no filesystem writes beyond allowed dirs; read-only rootfs; resource limits (CPU/mem/process)
- **(g2)** Fallback seccomp-bpf minimal syscall allow-list for non-Linux; macOS Seatbelt profile
- **(g3)** Trusted code only; no arbitrary script execution without daemon approval
- **Acceptance:** seccomp-bpf denies network/ptrace/writes outside allowed dirs; container fallback secured; resource limits set

### 1.3 Vulnerabilities to Close

| ID | Severity | Description | Fix |
|----|----------|-------------|-----|
| VULN-001 | CRITICAL | Terminal bypasses approval gate (safety_policy.py:162-175) | Daemon-authoritative terminal approval gate |
| VULN-002..007 | High | Command binding, replay prevention, expiry, privilege escalation, command injection, session binding | RBAC + session-bound approvals + daemon enforcement |
| FIND-001 | High | Voice endpoints unauthenticated | Partially fixed (voice_role required exists in visual_routes.py) |
| FIND-002 | High | WS /v1/visuals/live unauthenticated | Partially fixed (JWT validated on upgrade, 4401/4403 closes) |
| FIND-003 | Medium | JWT HS256 with weak env secret | Remove dev fallback; require ELARA_JWT_SECRET or keyring-derived key; RS256 recommended |
| — | Medium | CORS wildcard with credentials | Restrict to explicit origins |
| — | High | Default admin seeded at import (admin@elara.local/admin123) | Seeded with mandatory first-login password change + rotation |
| — | Medium | browser.py plaintext vault fallback on ImportError | Fail-closed (no fallback) + audit |
| — | High | SecurityEngine 0-byte placeholder | RESOLVED (__init__.py now 1485 bytes) |

### 1.4 Acceptance Criteria

**Daemon architecture (a):**
- Guardian runs as separate OS process; ELARA connects via unix socket (Linux) / named pipe (Windows)
- Kill Guardian → all tool execution fails (fail-closed); ELARA cannot bypass
- ToolExecutor calls daemon for every approval; local ToolSafetyPolicy is fast-path cache only
- IPC auth: per-connection HMAC-SHA256 challenge + daemon token; session key derived per instance (HKDF)
- RPC: length-prefixed JSON; check_approval, provide_approval, health, rotate_key, attestation_register
- Fail-closed: IPC timeout, daemon crash, parse failure, auth failure → DENIED

**Credential vault (b):**
- Master key from OS keyring (Windows/macOS/Linux); fallback encrypted file 0o600
- AES-256-GCM roundtrip; wrong key / tampered blob → decryption fails
- Master key rotation re-encrypts credentials without data loss
- Fernet vault migrates to AES-GCM on first access (versioned format, atomic write)
- Per-credential unique nonce; no nonce reuse
- Vault dir 0o700, vault file 0o600, no plaintext in ELARA memory

**Authentication/authorization (c):**
- No dev JWT fallback secret; missing ELARA_JWT_SECRET → refusal to start
- RBAC: READER/EDITOR/ADMIN; ToolSafetyPolicy checks role before approval
- /tasks/{id}/approval requires session_id + user_id; daemon validates match
- Rate limiting (per-session + per-IP); request size limits; WebSocket limits
- CORS restricted to explicit origins; no wildcard with credentials
- Password change required on first login for migrated accounts

**Terminal approval gate (d):**
- Hard-coded approved=True blocked (is_deterministically_approved required)
- Terminal commands require daemon approval; expired/replayed/mismatched rejected
- Command + session + user + deadline bound for approval reference

**Voice/WS auth (e):**
- Voice endpoints JWT required (401 unauthenticated, 403 non-editor); role gating; rate limiting
- WS /v1/visuals/live token validation (4401/4403); role gating; no valid JWT → close without accept

**Audit log (f):**
- Structured JSONL; HMAC-SHA256 chained; append-only; rotation; verify() passes
- Redaction of secrets/passwords; request audit middleware present

**Sandbox (g):**
- seccomp-bpf denies network/ptrace/writes outside allowed dirs; container fallback secured; resource limits set

### 1.5 Tests

**Existing (preserve green):**
- `test_security_engine.py` (18.5 KB) — blob format, CryptoEngine (encrypt/decrypt roundtrip, wrong key, tampered ciphertext, nonce uniqueness 10k), Keyring, CredentialVault, MigrationEngine, SecurityEngine integration
- `test_audit_log.py` (31.6 KB) — JSONL format, redaction, rotation, log reading, verify, stats
- `test_terminal_approval.py` (12.7 KB) — Terminal approval gate, replay, expiry, target binding, session binding
- `test_consent_revocation_concurrency.py` (19.1 KB) — Revocation concurrency, file lock, atomic write, trim race fix

**New suites to create:**
- `tests/test_guardian_ipc.py` — Guardian daemon IPC: connect/disconnect, RPC call, HMAC auth challenge, fail-closed on disconnect, circuit breaker, health check, daemon crash recovery
- `tests/test_rbac.py` — RBAC role → tool permission mapping; READER cannot call CONTROLLED_WRITE/RESTRICTED; EDITOR can; ADMIN can all
- `tests/test_vault_aesgcm.py` — AES-GCM roundtrip, nonce uniqueness, key rotation, migration, on-disk perms, atomic write, legacy Fernet migration
- `tests/test_terminal_approval_daemon.py` — Terminal approval via daemon; expired/replayed/mismatched rejected; hard-coded approved=True blocked; command binding
- `tests/test_voice_auth.py` — Voice endpoints JWT required (401 unauthenticated, 403 non-editor); role gating; rate limiting
- `tests/test_visuals_ws_auth.py` — WS /v1/visuals/live token validation (4401/4403); role gating; no valid JWT → close without accept
- `tests/test_api_middleware.py` — Rate limiting (per-session + per-IP), CORS restriction, request size limits
- `tests/test_sandbox_seccomp.py` — Seccomp-bpf deny-target matrix: network blocked, ptrace blocked, writes outside allowed dirs denied, read-only rootfs, resource limits enforced
- `tests/test_audit_chaining.py` — Audit HMAC chain integrity, rotation, tampered-log detection, redaction of secrets
- `tests/test_fail_closed_matrix.py` — Kill daemon, tamper vault, weak JWT, unauthenticated voice/WS, missing IPC → all denied (fail-closed)

---


## 2. P1 — Agent Execution, Terminal, Filesystem, Browser, Tools

**Prerequisite:** P0 (security hardening) — approval gate must be daemon-authoritative
**Priority:** P1 — Complete reliable agent execution, terminal, filesystem, browser and tools
**Owner:** Delegated to `deleg_bf272e4a` (completed)

### 2.1 Existing Components to Reuse
- `agents/{registry,runtime,orchestrator,supervisor}.py` — agent lifecycle
- `ExecutionPlanner/ExecutionGoal/ReplanningService` — planning
- `ElaraCore._run_task()` — task execution
- `AgentSignalBus` — signals
- `ExecutionCheckpoint` (SQLite WAL) — persistence
- `tasks/checkpoint.py` — RetryPolicy (3 retries, backoff)
- `DuplicateActionGuard` — idempotency
- `tools/execute_code.py` — persistent Python kernel subprocess
- `tools/terminal_backend.py` — PowerShellBackend working; DockerBackend/SSHBackend stubs
- `tools/terminal_policy.py` — allow-list + regex block + git ops
- `tools/executor.py` — ToolExecutor approval gate
- `tools/safety_policy.py` — 3-tier
- `tools/{file_read,file_write,file_edit,file_list,file_search,file_info,file_move,file_delete}.py`

### 2.2 Missing Components to Implement
- **(a) Reliable agent execution pipeline:**
  - Persisted DuplicateActionGuard in CheckpointStore.idempotency_key
  - Global error middleware in FastAPI (replace bare 401/500)
  - Global handler around ElaraCore.process()
  - Circuit breaker + tenacity fallback on AIProviderRouter
  - Execution `attempt.py` boundary marking step start vs end
  - Supervisor process manager wrapping TaskWorker/TaskScheduler with liveness monitoring and bounded restart
- **(b) Terminal execute_code sandbox:**
  - Resource limits (time, memory, process count) via subprocess process-group + resource.setrlimit
  - Optional DockerBackend default in production
  - Strict input validation (max size, no heredoc chaining, no `|`, `;`, `&&`, backticks)
  - Kill `-TERM` then `-KILL` on timeout
  - Write-to-temp kernel workdir with private perms, clean on exit
  - Hook DockerBackend/SSHBackend to policy
- **(c) Filesystem tool completeness:**
  - Close exported-513-43-tool coverage gaps in tests
  - Cross-platform path normalization (POSIX vs Windows)
  - Atomic write for file_write (write-to-temp+rename via os.replace)
  - SELinux/AppArmor confinement hooks for sandboxed file ops
  - Default deny on symlinks escaping workspace
  - Recursive operation bounds (max depth/recursion)
- **(d) Browser tool end-to-end test coverage:**
  - Fix mobile UI defects (mobile_nav 5/7 → 7/7, min_height>=48px, 2 console errors)
  - Add UI contract assertions for every nav item + panel across resolutions
  - Dedicated E2E workflow tests: navigate->extract->close modal->login->WS live->log out
  - Add deterministic UI smoke to CI (github/workflows)
  - BrowserVaultTool encryption-path test
- **(e) MCP test suite:**
  - Server lifecycle (stdio, SSE)
  - add/list/get/update/remove, authorize, connect/disconnect, tools listing + introspection
  - call-tool round-trip, proxy-exporter flow, error handling and timeout
  - Approval integration for MCP tool calls
  - State-persistence/serialization test
- **(f) Tool reliability fixes:**
  - Make terminal/file_edit approval mandatory at ToolExecutor boundary
  - Apply deterministic approval to every controlled tool (not opt-in)
  - Persist+enforce exact command/target binding, single-use tokens, expiry, thread-safety
  - Harden TerminalCommandPolicy (path injection, argument injection, git allow-list)
  - Centralized error handling in executor (bounded retries, idempotency-guard on destructive tools)
  - BrowserTool/BrowserSession: idle timeout, retry, context restore, error normalization

### 2.3 Acceptance Criteria
- 100% of existing agent/planning test suite green
- Checkpoint resume restarts a killed task with step+tool+args match-validated
- No thread dies silently on unhandled exception (supervisor restart logged)
- Circuit breaker trips after N failures and falls back to configured provider
- execute_code terminates under configured timeout/memory caps
- Resource exhaustion is killed, never escaping the workdir
- Terminal + file_edit + all controlled tools approval-gated with zero bypasses
- Browser E2E passes at 1920x1080, 1366x768, 360x640 with 7/7 items, 7/7 panels, 0 console errors
- MCP has passing pytest suite (stdio+SSE) with approval integration
- All Tools return normalized ToolResult on any exception
- Reliability regression on CI for browser+mobile+WS+API

### 2.4 Tests
- `test_agent_execution_pipeline.py` — kill/restart/resume/circuit-breaker/supervisor
- `test_sandbox.py` — overrun, memory spike, injection, kill -TERM/-KILL, DockerBackend
- `test_filesystem_completeness.py` — atomic write, symlink escape, path normalization, recursion bounds
- `test_browser_e2e.py` — playwright 3 resolutions + auth + WS workflow + vault fallback
- `test_mcp.py` — stdio/SSE lifecycle, add/list/get/update/remove, authorize, call-tool, proxy exporter
- `test_tool_reliability.py` — approval enforcement, terminal policy, executor normalization, browser timeouts
- `test_security.py` — VULN-001..007, FIND-001..003
- `test_approval_enforcement.py` — token binding/expiry/replay/single-use/cross-target
- CI: pytest + pytest-cov gate + ruff + mypy strict + playwright matrix; security gate on test_security.py

---

## 3. P2 — Sub-Agent Delegation, Background Scheduler

**Prerequisite:** P0, P1 (for tool execution within delegated sub-agents)
**Priority:** P2 — Complete sub-agent delegation and orchestration
**Owner:** Delegated to `deleg_b2c9b040` (completed)

### 3.1 Existing Components to Reuse
- `delegate_task.py` (31532 B) — task delegation system
- `orchestration/central_runtime.py` — orchestration hub
- `orchestration/supervisor.py` — agent supervision
- `orchestration/agent_orchestrator.py` — agent routing
- `tasks/worker.py` (24386 B) — TaskWorker: single-threaded, claim_pending_task (atomic BEGIN IMMEDIATE), per-step retry with RetryPolicy(max_retries=3), checkpoint-before-step, approval pause
- `tasks/models.py` + `service.py` — TaskStatus state machine, atomic claim, create/complete/fail/resume/retry
- `tasks/checkpoint.py` — RetryPolicy, ExecutionMonitor (heartbeat), DuplicateActionGuard
- `cronjob_manage.py` (23948 B) — cron job management
- `process_manage.py` (14523 B) — process management
- `tests/test_delegation_bugs.py` (5853 B) — delegation bug tests

### 3.2 Missing Components to Implement (Detailed)

**Workstream A — Independent Sub-Agent Process Isolation:**
- **Reuse:** `delegate_task.py` (31532 B), `agents/orchestrator.py`, `agents/registry.py`, `tasks/checkpoint.py`, `tasks/repository.py`, `tasks/service.py`
- **(a1)** Sub-agent launcher: separate process (subprocess/fork with same venv) instead of in-process `service.execute()`
- **(a2)** Sub-agent process manager: PID + process-group start, graceful SIGTERM→SIGKILL escalation, waitpid reaping, death-by-OOM handling
- **(a3)** Parent-to-child result IPC: stdio or unix socket + machine-readable manifest (id, status, result, error, elapsed)
- **(a4)** Heartbeat/alive enforcement: silent child killed on launcher timeout (enforced in launcher, not just wait())
- **(a5)** Resource limits via setrlimit/os.ulimit (CPU time, VM, file descriptors)
- **(a6)** Guarantee-cancellation: cancel marks task cancelled AND sends SIGTERM to child process group; child has signal handler to abort and flush manifest
- **(a7)** Result schema validation with bounded retry (reuse `DelegateTaskTool._validate_output`)
- **(a8)** Steering: signals child process group + child-side handler to abort and emit manifest
- **Acceptance:** delegated task runs in distinct child process; clean completion/failure manifest; timed-out child killed and reported; cancel terminates process group and marks cancelled; resource limits enforced; schema validation + bounded retry works; steering reaches running child; no orphaned children after parent crash

**Workstream B — Enterprise Background Scheduler (Job Queue/Retry/Ack):**
- **Reuse:** `tasks/models.py`, `tasks/repository.py` (atomic claim_pending_task with BEGIN IMMEDIATE), `tasks/service.py`, `tasks/checkpoint.py` (RetryPolicy, ExecutionMonitor, DuplicateActionGuard)
- **(b1)** Job queue table with state (queued/ready/processing/completed/failed/dead_queued); ACK only after successful completion; un-ACKed jobs time out back into queue
- **(b2)** Per-job retry policy: max_retries, exponential backoff with jitter and cap, configurable; DLQ for exhausted retries; DLQ handler dispatches to error-handling agent
- **(b3)** Multi-worker execution: several worker processes/threads claiming and acknowledging; killed worker leaves un-ACKed work re-claimable
- **(b4)** Strict job-state machine enforced in store and service layer
- **(b5)** Worker health: heartbeat per worker, health monitor restarts dead workers and reports liveness (B1/B2 items)
- **(b6)** Delayed/priority queueing: schedule job to become ready at future time, priority order, batch claim
- **(b7)** Queue metrics, job endpoint list/get, wait (AMQP-style)
- **(b8)** Job audit trail: queued/claimed/acked/failed/DLQ events with per-job event log
- **Acceptance:** 10 workers, 500 jobs, zero duplicate processing; killed worker leaves un-ACKed jobs re-queued; retry exhaustion routes to DLQ replayable; priority ordering honored; delayed jobs fire at scheduled time; worker restart mid-execution doesn't duplicate or lose jobs

**Workstream C — Cron Scheduler Extensions:**
- **Reuse:** `tasks/scheduler.py` (parse_cron, matches_cron, TaskScheduler), `tasks/repository.py` (schedules table), `tools/cronjob_manage.py`, `tasks/triggers.py`
- **(c1)** Real next-fire computation (croniter or hand-rolled) respecting DST and month/day edge cases
- **(c2)** Multiple schedule types: cron, interval (15m), delayed (one-shot after N seconds), one-shot, daily-at with timezone, crontab specials (@hourly/@daily/@weekly)
- **(c3)** Multiple-scheduler resilience: leader election/lock so one dispatcher runs; reschedule-on-restart for skipped runs
- **(c4)** Full schedule CRUD API + audit trail (create/modify/delete + who/when) + expression validation
- **(c5)** Push notifications for scheduled jobs reusing cronjob_manage push_channel/whatsapp
- **(c6)** First-class trigger-based scheduling: events (memory/health/file) and webhook/API triggers creating tasks
- **Acceptance:** GNU-cron-equivalent schedules produce identical next-run times; interval 15m and timezone-aware schedules correct; exactly one dispatcher runs across N instances; restart doesn't miss runs and reschedules skipped runs; schedule CRUD + audit work; push notifications fire

**Workstream D — Robust Process Lifecycle Management:**
- **Reuse:** `process_manage.py`, `tasks/checkpoint.py` (ExecutionMonitor), `agents/runtime.py`, `agents/supervisor.py`, `agents/health_monitor.py`, `agents/server_monitor.py`, `agents/signal_bus.py`
- **(d1)** Process supervisor service: PID registry, liveness monitoring (process alive + health-probe endpoint), resource usage (RSS, CPU, FDs), restart policy (none/always/until-N/exponential backoff), graceful stop ordering
- **(d2)** Contracted process API: start(command, cwd, env, uid/gid, limits), stop(grace), status(pid), wait(pid, timeout), logs(pid, tail), resource snapshot()
- **(d3)** Zombie prevention: reaper thread doing waitpid; children of managed processes kept in same process group or killed as group
- **(d4)** Signal rigor: SIGTERM→graceful shutdown→SIGKILL escalation with per-instance timeout
- **(d5)** System restart supervisor: bootstrap/watchdog restarts whole ELARA daemon after system crash; state persisted to disk (extends bootstrap/recovery.py)
- **(d6)** Global resource accounting: per-fleet memory/CPU cap so total process set can't exhaust the box
- **Acceptance:** start/stop/wait/list round-trip; no zombies; SIGTERM escalates to SIGKILL after grace period; killed process auto-restarted within window and stopped after max-restarts; health probe detects dead process; child consuming all memory killed by global cap; supervisor state survives parent restart; no orphaned PIDs

**Workstream E — Orchestration Improvements (Routing, Fallback, Supervision, Durable Workflow):**
- **Reuse:** `orchestration/central_runtime.py`, `agents/orchestrator.py`, `agents/registry.py`, `agents/supervisor.py`, `agents/router.py`, `agents/signal_bus.py`, `agents/health_monitor.py`, `agents/server_monitor.py`, `contracts/`
- **(e1)** CentralRuntime as stateful, durable workflow engine with per-step checkpointing and resume after crash
- **(e2)** Router with fallback and load awareness: goal→agent selection considers capability score, queue depth, agent health; fallback agent from capability registry
- **(e3)** Remove sequential-only SupervisorAgent; support DAG/parallel subtasks: per-subtask timeout, dependency ordering, parallel dispatch of independent subtasks
- **(e4)** Tie orchestration to Workstreams A/D: delegated sub-agents are owned lifecycle objects with health and supervision
- **(e5)** Tracing and monitoring: per-task per-subtask telemetry (duration, retries, tool calls), event-bus emission with trace IDs, dashboard API
- **(e6)** Global error policy: fail-fast vs retry vs escalate, circuit breaker for LLM providers, graceful degradation when provider down
- **(e7)** Security: authorization for delegation (who can delegate to which agent), strict output validation on every delegated result, delegation-loop guard preventing A→B→A recursion, cap on concurrent sub-agents per caller
- **(e8)** Contract-first interfaces (IExecutionService, IExecutionPlanner, IMemoryStore, etc.) for swappable routing/supervision
- **Acceptance:** goal decomposed into 3 subtasks executes in dependency order with independent subtasks parallel (elapsed < sum of sequential); mid-execution controller restart resumes workflow from last checkpoint; router selects fallback agent when primary failing; supervised child processes reflected in registry and restarted by supervisor; delegation loop guard prevents A→B→A; per-task telemetry with trace IDs emitted; delegation rate cap enforced

### 3.3 Overall Dependencies
- B (enterprise scheduler) must ship before C (cron restarts) because cron dispatch relies on the same job queue/ack machinery
- D (process supervisor) must ship before A (sub-agent isolation) because A's launcher is a supervised process
- E (orchestration) ties A–D together and must ship last as the integration layer

### 3.4 Tests
**Automated:**
- `test_subagent_launcher.py` — scheduler, timeout kill, cancel, IPC manifest, resource limit, steering
- `test_process_supervisor.py` — spawn/stop/wait/reaper/restart policy
- `test_job_queue.py` — claim/ack/DLQ/multi-worker concurrency, ack-timeout re-queue, crash recovery, priority, delayed
- `test_cron_scheduler.py` — parse/next-fire regression, multi-instance lock, restart reschedule
- `test_orchestration.py` — DAG/parallel routing, checkpoint resume, fallback agent, loop guard, telemetry
**Security tests:**
- Command-injection block test (shell metacharacters rejected)
- Environment-scrubbing test (no credentials leaked to child processes)
- Workdir confinement test, no-setuid test, execve audit test
- SQL-injection test (parameterized only)
- Queue isolation per workspace, payload size limit test
- Controlled-tool approval gate test for untrusted code
- DLQ garbage collection test, audit-log redaction test
- Delegation authorization test (deny-by-default allowlist)
- Output schema validation test, loop-detection test, trace-telemetry redaction test
- Cap-enforcement test (fork bomb cannot bypass)

---


## 4. P3 — Memory, Error Recovery, Scheduler

**Prerequisite:** P0 (security for memory access), P2 (scheduler for job queue)
**Priority:** P3 — Improve memory, scheduler and error recovery
**Owner:** Delegated to `deleg_a7d06116` (completed)

### 4.1 Existing Components to Reuse
- Memory: `memory/store.py`, `memory/retriever.py`, `memory/recall.py`, `memory/working.py`, `memory/semantic.py`, `memory/episodic.py`
- `memory/profile_service.py`, `memory/intent.py`, `memory/query_intent.py`
- `tasks/triggers.py` — TriggerEngine (polling, 5s interval)
- `bootstrap/recovery.py` — BootstrapController, BootstrapStateManager, BootstrapStatusService
- `execution/checkpoint.py` — ExecutionCheckpoint, DuplicateActionGuard
- `events/` — EventBus, typed domain events (TaskCreated, TaskCompleted, StepStarted, StepCompleted, ApprovalRequested, ExecutionError)
- `tests/test_events.py` — event bus isolation tests
- `benchmark_voice.py`, `benchmark_stt.py` — existing benchmarks

### 4.2 Missing Components to Implement (Detailed)

**Workstream A — Persistent Memory Storage with Cross-Session Persistence:**
- **Reuse:** `memory/memory.py` (MemoryStore — atomic-rename + fcntl locking), `memory/consolidated.py` (LayeredMemory — WORKING/EPISODIC/SEMANTIC/TASK/USER_APPROVED layers + MemoryConsent), `memory/profile_service.py` (profile derivation, retriever scoring, dedup-on-write), `security/engine.py` (SecurityEngine — AES-256-GCM at-rest encryption), existing `data/memories.json` (436 records) + `consent.json`
- **(a1)** SQLite (WAL, journal) persistent store behind MemoryStore: PRAGMA journal_mode=WAL, migrations, transactions, configurable batch writes, upsert by content-hash for idempotent cross-session writes
- **(a2)** Per-layer ownership + TTL/eviction (max age, max entries, consolidation horizon) with storage sync
- **(a3)** Cross-session persistence config: storage path, encryption toggle, schema version; read-back at bootstrap so memories + consents + profile survive restart (not process-local)
- **(a4)** Append-only audit write log for memory changes
- **(a5)** Graceful degradation: corrupt store → empty store + EventBus alert (no crash)
- **Acceptance:** Memories written in session N visible in fresh process ≤2s; concurrent writers (≥3 threads/processes) lose no data, no corruption (fsync + WAL integrity); restart loads memories + consents + profile without error; TTL/eviction trims and syncs to disk; at-rest DB encrypted; plaintext never persisted to disk; corrupt store degrades to empty store + audit alert, no crash

**Workstream B — Enterprise Scheduler with Job Queue/Retry/Ack:**
- **Reuse:** `tasks/scheduler.py` (parse_cron, matches_cron, CronParseException, TaskScheduler due-matching), `tasks/repository.py` (SQLite WAL store, atomic claim), `tasks/service.py` (TaskStatus state machine), `bootstrap/recovery.py` + `recovery_api.py` (checkpoint/retry/resume-exhausted pattern), `tools/cronjob_manage.py` (job metadata model + notification behavior)
- **(b1)** Enterprise job queue: SQLite-backed queue table (id, goal, priority, queue, attempt, max_attempts, status, created_at, retries_at, ack_commit), atomic claim (BEGIN IMMEDIATE UPDATE WHERE status=queued), priority ordering HIGH>MEDIUM>LOW
- **(b2)** Retry policy: exponential backoff with jitter, persisted per-job attempt count, retry-after; max attempts enforced
- **(b3)** Ack semantics: explicit ack commit (queued→claimed→completed/failed); at-least-once with idempotent job handlers
- **(b4)** Scheduler: replace brute-force polling with due-check computing next_run_at exactly (cron.next N runs), writes jobs to queue, occurrence-log prevents duplicates; disabled schedules never create jobs; survives restart
- **(b5)** Dead-letter queue (DLQ) table + CLI to replay/flush DLQ
- **(b6)** Extended CronjobManageTool: run_scheduled → queue_job; persist queue state; push-notify on ack/completion/failure
- **Acceptance:** Due schedule creates QUEUED job with correct metadata; same occurrence never produces duplicate jobs (occurrence log); disabled schedule produces no jobs even when due; failed job auto-retries with backoff; after max_attempts moves to DLQ; job completes only via explicit ack commit (lost ack → no double-execute); scheduler state survives restart; invalid cron rejected at creation (400); priority ordering honored (HIGH before LOW)

**Workstream C — Global Error Handler + System Restart Supervisor + Circuit Breaker:**
- **Reuse:** `bootstrap/recovery.py` + `recovery_api.py` (state.json checkpoint-retry-resume-exhausted), `agents/supervisor.py` + `AgentSignalBus` (event-isolation pattern), `ElaraCore` + `api/server.py` lifespan + get_core() lru_cache (bootstrap hook), `ElaraMonitoring` + AgentHealthMonitor + ServerHealthMonitor (health probes), `tasks/worker.py` handle_task_error → mark FAILED
- **(c1)** Global exception handler: register at app + per-loop level (scheduler thread, worker thread, API endpoints, WS handler). On unhandled exception: log to AuditLogger, emit system.error event, escalate to supervisor, NEVER exit process; per-loop best-effort continue
- **(c2)** Restart supervisor: single supervisor process (or systemd unit elara-supervisor) that watches ELARA core bootstrap; restart with backoff on crash; keeps last-good bootstrap_state.json; handles unrecoverable via stale-state recovery
- **(c3)** Circuit breaker: per-provider + per-tool breaker (open/half-open/closed), failure threshold, cooldown, sliding window; wired into AIProviderRouter + ToolExecutor
- **(c4)** Fallback provider: provider router already has fallback injection; wire breaker state into it (open → switch to fallback provider → half-open probe)
- **(c5)** Health endpoint /healthz with dependency status (memory store writable, queue reachable, provider reachable)
- **(c6)** Error taxonomy + metrics emitted on EventBus for observability
- **Acceptance:** Unhandled exception in any worker thread logged + EventBus event + supervisor restarts loop (no process exit); supervisor restarts ELARA on crash with backoff (2s, 4s, 8s), bounded max restarts, then idle (not zombie); circuit breaker trips, routes to fallback provider, half-open after cooldown; fatal provider outage: core remains alive, jobs queue instead of failing immediately; /healthz reports accurate per-dependency status; restart supervisor preserves last-good bootstrap_state across crash

**Workstream D — Benchmark Tests for Error Handling:**
- **Reuse:** `benchmark_voice.py` + stt_benchmark output (benchmark harness pattern — perf_counter, parameterized runs, fixtures)
- **(d1)** Load/concurrency benchmark: task queue (N workers × M jobs), memory writes (concurrent), scheduler tick, WS handler
- **(d2)** Error-injection benchmark: provider outage, tool failure, approval denial, retry limit exhaustion; measure recovery time, error rate, backlog drain
- **(d3)** Metrics harness: wall time, throughput (jobs/s), error rate, retry latency, circuit-breaker trip time, memory RSS growth, scheduler drift vs scheduled time
- **(d4)** Runnable via pytest benchmark fixtures + standalone CLI (benchmark_error_handling.py) with --config.json output
- **Acceptance:** Benchmark runs to completion deterministically (fixed seed/fixture), writes metrics JSON; queue drain rate within ±10% of target under load; error injection: provider outage yields error rate 1.0 (expected), not process crash; retry benchmark: retry latency vs configured backoff (regression check); circuit-breaker benchmark: trip time ≤ configured threshold, half-open transition stable for 3 probes; memory benchmark: RSS growth ≤ baseline (no leak) across 10k writes; scheduler benchmark: drift after 1h ≤ 1s with 60s poll interval

**Workstream E — Test Coverage Expansion:**
- **Reuse:** `test_reliability.py` (frontend) + RELIABILITY-FINAL-REPORT.md (WebSocket long-connection FAILED → fix + add long-connection stability test), `tests/bootstrap/test_recovery.py` + `test_recovery_api.py` (extend with queue/retry coverage), `tests/tasks/*` (extend to cover queue, retry, ack, DLQ, scheduler), `tests/errors/*` (new: circuit breaker, global handler, fallback, supervisor), `tests/perf/*` (new: benchmarks)
- **(e1)** conftest.py + pytest config: fixed seed fixtures, tmp_path per test, coverage threshold (target ≥80% line)
- **(e2)** Coverage gaps to close: 6/14 failing tests in test_reliability.py suite → identify root cause, fix, add regression tests; no tests for: queue/retry/ack, circuit breaker, fallback provider, restart supervisor, memory SQLite, scheduler survival, DLQ, at-rest encryption, cross-process memory, scheduler no-duplicate, invalid-cron rejection; no benchmark suite for error handling
- **Acceptance:** Full pytest suite passes (≥80% line coverage) with CI gate; WebSocket long-connection test passes (stability + no memory growth) — closes RELIABILITY-FINAL-REPORT failure; new test files pass: test_queue, test_retry, test_ack, test_dlq, test_circuit_breaker, test_fallback, test_supervisor_restart, test_memory_sqlite, test_scheduler_survival, test_benchmarks; CI: pytest -q gate fails build on any new failure or coverage <80%; regression: existing task-engine tests unchanged and passing

### 4.3 Overall Dependencies
- (a) → (e): memory is prerequisite for profile/recall consumers
- (b) depends on TaskStore/TaskService (already in tasks/)
- (c) depends on (a) store health + (b) queue health
- (d) depends on (b) queue + (c) error hooks
- (e) consolidates all → must run last

### 4.4 Tests
**Automated:**
- `tests/memory/test_persistence_sqlite.py` — cross-process write/read, batch flush, encryption round-trip, corruption recovery
- `tests/memory/test_layers.py` — per-layer persistence, TTL eviction, consent-gated write
- `tests/memory/test_migration.py` — memories.json/consent.json → SQLite, idempotent
- `tests/memory/test_concurrency.py` — 16 concurrent writers, fsync-verified no loss, PRAGMA quick_check pass
- `tests/tasks/test_task_scheduler.py` — CRUD, parser, next-run computation, no-duplicate, disabled, invalid-cron, restart-survival
- `tests/tasks/test_task_queue.py` — atomic claim, priority ordering, ack, retry+backoff, DLQ, replay
- `tests/tasks/test_task_integration.py` — schedule→queue→worker end-to-end within pytest (SQLite fixtures)
- `tests/bootstrap/test_supervisor_restart.py` — crash simulation, backoff restart, max-restart exhaustion, state preservation
- `tests/errors/test_global_handler.py` — thread-unhandled exception, audit log entry, system.error event, supervisor escalation
- `tests/errors/test_circuit_breaker.py` — open/half-open/closed transitions, fallback provider switch, reset via half-open probe
- `tests/errors/test_fallback.py` — provider outage → fallback → recovery, queue vs immediate fail
- `tests/errors/test_healthz.py` — /healthz dependency status matrix
- `tests/perf/benchmark_task_queue.py` — load, throughput, drain-rate regression
- `tests/perf/benchmark_error_handling.py` — error injection matrix, retry latency, circuit-breaker trip/time, RSS growth, scheduler drift
- `tests/perf/conftest.py` — shared fixtures (workers, queue, store) for perf suites
- `benchmark_error_handling.py` — standalone CLI with --config.json output
**Security tests:**
- Command-injection block test, environment-scrubbing test, workdir confinement test, no-setuid test, execve audit test
- SQL-injection test (parameterized only), queue isolation per workspace, payload size limit test
- Controlled-tool approval gate test for untrusted code, DLQ garbage collection test, audit-log redaction test
- Delegation authorization test (deny-by-default allowlist), output schema validation test, loop-detection test, trace-telemetry redaction test, cap-enforcement test
**CI gate:** `python -m pytest -q --cov=elara --cov-report=term-missing --cov-fail-under=80`

---


## 5. P4 — Real-Time Voice-First Conversation (EN + Roman Urdu)

**Prerequisite:** P0 (voice auth, secure transport), P1 (tool execution for voice plugin)
**Priority:** P4 — Build natural real-time voice conversation (full-duplex, interruption)
**Owner:** Delegated to `deleg_43f2b26c` (completed)

### 5.1 Existing Components to Reuse
- `src/elara/voice/engine.py` — VoiceEngine, VoiceSession, STTProvider/TTSProvider/WakeWordDetector ABCs
- `stt.py` — VoskSTT (preferred), NullSTT (fallback)
- `tts.py` — EdgeTTS (free online), PiperTTS (offline preferred), NullTTS (fallback)
- `voice/wakeword.py` — VoskWakeWord, NullWakeWord
- `voice/session.py` — VoiceSession with context management
- `src/elara/visuals/voice.py` — voice pipeline hooks
- `src/elara/api/visual_routes.py` — /v1/voice/speak, /v1/voice/interrupt, /v1/voice/language, /v1/voice/status, WebSocket
- `benchmark_voice.py`, `benchmark_stt.py`, `stt_benchmark_output.txt`
- `tests/load_test_elara.py` — load testing
- `ELARA_MASTER_ARCHITECTURE.md` — system design reference
- `ELARA_MIGRATION_ROADMAP.md` — migration guidance

### 5.2 Missing Components to Implement (Detailed)

**Current state (verified against repo):** Voice module has `src/elara/voice/engine.py` (VoiceEngine, VoiceSession, STTProvider/TTSProvider/WakeWordDetector ABCs), `stt.py` (FasterWhisperSTT with push_audio() streaming hook stubbed to None, VoskSTT, NullSTT), `tts.py` (EdgeTTS 24kHz, PiperTTS, NullTTS), `wakeword.py` (VoskWakeWord, NullWakeWord). Static file-to-file pipeline: transcribe_file() / synthesize_to_file() only. No real-time streaming, no WebRTC, no full-duplex. VoiceController (visuals/voice.py) has VoiceJob + VoiceStatus, adaptive English/Roman Urdu detector (detect_language, 15% marker threshold), LanguageMode.AUTO, interruptible queue, barge-in — NOT wired to STT/TTS providers (Null by default).

**Installation (verified):** faster-whisper==1.2.1 + ctranslate2 (CPU int8), edge-tts==7.3.1, torch, websockets, aiohttp, av (PyAV), numpy, onnxruntime. NOT installed: vosk, piper, pyaudio, sounddevice, webrtcvad, openai-whisper.

**Reuse patterns:** `bio/sensory.py` (VoiceSession protocol frames, STTOrganelle/TTSAganelle, transcribe(), tts_stream_chunks(), run_gateway(), barge_in(), SensoryCell with energy/immune reporting); `channels/whatsapp/worker.py` (WorkerProcess/WorkerSupervisor lifecycle, health checks, auto-restart); `api/visuals_routes.py` (/v1/voice/speak, /v1/voice/interrupt, /v1/voice/language, /v1/voice/status, /v1/visuals/live WS); `api/server.py` websocket /v1/live; `tests/load_test_elara.py` (pytest conventions).

**(a) Streaming STT + chunked TTS core (Phase 1):**
- Implement push_audio streaming on FasterWhisperSTT: buffer PCM16 16kHz mono, call model.transcribe on chunks, yield partials + final
- VAD-based endpointer
- Language-aware decoding; model matrix load (small.en / small multilingual / ur)
- Chunked async EdgeTTS (already async, output 24kHz MP3 → ffmpeg → PCM16 16kHz mono stream)
- Or Piper streaming via piper-phonemize + streaming synthesis
- Cancel/barge-in token per utterance

**(b) Full-duplex audio with interruption (Phase 2):**
- Audio capture backend (pyaudio/sounddevice or PortAudio streaming)
- 16-bit PCM 16kHz mono ring buffers
- Overlapping STT/TTS threads; BusyWait-free overlap (asyncio + background threads)
- Transport: WebSocket or WebRTC (WebRTC optional)
- Telephony bridge (FreeSWITCH/PJSIP or Twilio OSS alternate) — optional, pluggable
- Wake word: Vosk en/ur grammar model or pyopen-wakeword for "hey elara"/"elo elara"; integrate with audio capture
- Channel-to-shell mapping: wake word → start_recording → STT → gateway → TTS → interrupt token

**(c) Language support English + Roman Urdu (Phase 3):**
- Roman Urdu text normalization (Roman Urdu phonemization for Piper if used)
- Code-switching: fallback to multilingual model when switch detected
- STT model matrix: en/ur/auto (multilingual 'small' for hi/ur/auto; 'small.en' for English-only; Vosk ur model)
- TTS per-language voice selection: Edge voices en-US-AriaNeural/GuyNeural, ur-PK-AsadNeural/UzmaNeural, hi-IN-SwarmNeural
- Language detection from first phrase; delay < 500ms
- No default fallback to English on unrecognized Urdu (user can switch)
- Quick-switch keyboard shortcut for language without voice disconnect

**(d) Voice-first UX design (Phase 3):**
- Voice-only mode (start with voicemode=1, UI minimal but visible)
- Keyboard+text fallback accepts all voice interactions when voice unavailable
- Interrupt/voice-switch/queue visible and functional
- Persona (tone, verbosity) from ElaraPersonality preserved across voice turns
- Session transcript persists to MemoryStore with consent; audit trail records voice events
- Welcome/back channel ready at voice start; own status channel
- UI: websocket voice client (browser mic → PCM → WS → server → PCM → speakers), keyboard/text fallback modal, language switch UI, barge-in visual, error/reconnection UX

**(e) Free and open-source engines (all phases):**
- All STT/TTS providers free/OSS: faster-whisper, edge-tts, Piper, Vosk, pyopen-wakeword
- No paid APIs invoked; documentation states plugin registry and approval workflow for non-OSS substitution
- Installer auto-detects installed engines; offers models download (small.en, small multilingual, piper models) under ~/.elara/models; fails gracefully with actionable steps when a model is missing

### 5.3 Acceptance Criteria
**(a) Streaming STT + TTS:**
- Streaming STT yields partial/final text segments within <300ms of audio arrival; final segment within <3s of utterance end (VAD endpointer)
- Chunked TTS yields first PCM16 16kHz mono chunk within <500ms of request; yields new chunk every ~30ms for 10s utterance; supports cancel/barge-in (interrupt within 200ms)

**(b) Full-duplex audio with interruption:**
- User and assistant audio flow concurrently; barge-in (client stop/barge_in frame, or /v1/voice/interrupt) terminates in-flight TTS and accepts new speech within 300ms
- Audio capture, transport, playback use 16-bit PCM 16kHz mono; chunk duration exactly 30ms; backpressure prevents buffer overflow at 100% CPU
- Session survives network interruption and reconnects while preserving transcript/context (idempotent state)

**(c) Language support (English + Roman Urdu):**
- Language AUTO detection classifies en vs roman-urdu correctly on held-out phrases (≥90%); explicit en/ur switches persist for session
- STT decodes en, hi, ur/auto with multilingual 'small' model (ur STT WER <20% on roman-urdu eval set; en WER <10%)
- TTS produces intelligible output for en (Edge en-US-AriaNeural) and ur (ur-PK-AsadNeural/UzmaNeural); per-language voice selection; Roman Urdu text normalization/phonemization for offline Piper

**(d) Voice-first UX:**
- One-click voice start (or wake word) and stop; listening/speaking state visible; keyboard+text fallback accepts all voice interactions when voice unavailable; interrupt/voice-switch/queue visible and functional
- Persona (tone, verbosity) from ElaraPersonality preserved across voice turns; session transcript persists to MemoryStore with consent; audit trail records voice events

**(e) Free and open-source engines:**
- All STT/TTS providers are free/OSS (faster-whisper, edge-tts, Piper, Vosk, pyopen-wakeword); no paid APIs invoked; documentation states plugin registry and approval workflow for non-OSS substitution
- Installer auto-detects installed engines, offers models download (small.en/small multilingual/piper models) under ~/.elara/models, fails gracefully with actionable steps when a model is missing

### 5.4 Tests (Automated per-phase, CI-gated)

**Unit (pytest):**
1. Provider contract tests: STTProvider/TTSProvider/WakeWordDetector ABC conformance; sample-rate/buffer-format invariants (16kHz, mono, 16-bit PCM, 30ms chunks); sample-rate mismatch raises; NullProvider returns empty/no-op
2. FasterWhisperSTT streaming tests: synthetic PCM chunks fed via push_audio; partials emitted before final; final text equals reference; language switch invalidates model cache; missing model raises with actionable error
3. EdgeTTS chunked tests: synthesize returns audio bytes of expected duration at 24kHz→16kHz resampled; cancel/barge-in yields partial output; duplicate synthesize does not leak handles
4. VoiceSession protocol tests: start/stop frames toggle recording; binary PCM frames buffered to max length; barge_in cancels in-flight job; unknown frames ignored; session state machine transitions; snapshot fields correct

**Integration:**
5. Language tests: detect_language() thresholds (<15% markers → EN, ≥15% → UR); normalize_language coercion; UR/EN/AUTO persistence across turn boundaries; code-switching text returns correct mode
6. Audio pipeline tests: capture → ring buffer → WS → session end-to-end with Null providers (network-free); generated speech file playback → transcript equals source; silence audio → no_speech; max recording length enforced; turn count cap enforced; injected malformed frames rejected
7. Benchmark tests: benchmark_stt (p50/p95 latency en/hi/ur; WER thresholds), benchmark_voice (phases 1-8: STT latency, WER, TTS latency, quality, concurrent 5x, memory leak, model cache, report); cProfile/py-spy sampling under load
8. Property/contract tests: turn count cap, max recording length, audio chunk duration = 30ms, session state machine valid transitions, no leaked asyncio tasks/threads after cancel, bounded queue backpressure

**End-to-end:**
- test_voice_pipeline.py — STT streaming, TTS streaming, barge-in, interrupt, audio loopback
- test_language_routing.py — EN/UR intent routing, code-switching fallback, language detection <500ms
- test_voice_auth.py — voice endpoints JWT required; role gating
- test_voice_ws.py — WebSocket /v1/voice live; token validation; barge-in protocol
- test_voice_benchmarks.py — latency (p50/p95), WER, memory leak, concurrency
- test_voice_sandbox.py — subprocess sandboxing, no secrets in logs
- Integration: test_voice_end_to_end.py — full conversation round-trip (voice→text→action→response→voice)

### 5.5 Security Tests
1. Auth/authorization: every voice endpoint and websocket requires valid token; forbidden roles reject with 4401/4403; token expiry enforced
2. Secrets hygiene: log/audit output scan for keys, tokens, passwords, audio content; no secrets in exceptions
3. Supply chain: dependency lock file + pip-audit in CI; no new transitive cracks; transitive pin verification
4. Runtime security: sandbox subprocesses (STT/TTS) with resource limits (CPU, memory, time); audio buffers bounded with backpressure; graceful degradation under 100% CPU; no infinite retry loops on gateway failure
5. Data protection: voice transcripts recorded to MemoryStore with consent enforcement; retention limits; PII redaction in logs; session IDs unguessable and not enumerable
6. Interruption safety: barge_in cannot corrupt session state; in-flight jobs finish cleanly; cancel tokens released; no zombie tasks after disconnect
7. Input validation: oversized/truncated audio rejected; invalid sample rate/format rejected; malformed JSON frames rejected
8. DoS prevention: TTS injection via audio path impossible (audio never parsed as JSON); unbounded audio buffer DoS prevented by bounded queues; threading safety of sessions under concurrent barge-in
9. Voice endpoint auth tests: token rejection on /v1/voice/* and ws; no tokens/API keys in logs or audit
10. Transcription audit: audit trail written with user identity (who spoke what, when)

---


## 6. P5 — Cross-Platform Support (Linux, Windows, Android/Termux)

**Prerequisite:** P0 (for security on all platforms), P1 (for tool testing)
**Priority:** P5 — Production-ready multi-platform support
**Owner:** Delegated to `deleg_9160bf2e` (completed)

### 6.1 Existing Components to Reuse
- `adapters/platform/__init__.py` — platform/Termux detection, IS_TERMUX, MACHINE_ARCH
- `adapters/storage/__init__.py` — platform-appropriate base dir, data/logs/sessions/models/whatsapp paths
- `adapters/network/__init__.py` — get_default_host/get_env_host/get_platform_host, LAN binding rules
- `adapters/runtime/__init__.py` — start_server_background, stop_server_process, wait_for_server, get_service_manager, ServerLifecycle
- `adapters/runtime/linux_service.py`, `termux_service.py`, `windows_service.py`
- `install_linux.sh` (apt/dnf/pacman + systemd user service)
- `install_macos.sh` (Homebrew + launchd)
- `install_windows.ps1/.bat` (Chocolatey + venv + NSSM)
- `install_termux.sh` (Termux pip + .env + start script)
- `src/elara/pc_server.py` — uvicorn entrypoint (default 127.0.0.1:8000)
- `src/elara/api/server.py` — FastAPI app, /health, /v1/auth/, /v1/live WebSocket
- `pyproject.toml` [project.scripts] → elara = elara.cli.main:main
- `src/elara/bootstrap/environment.py` — EnvironmentDetector
- `src/elara/adapters/storage/__init__.py` — is_termux/is_linux/is_macos/is_windows helpers
- `src/elara/adapters/install/` — EMPTY (no install adapters yet; to be implemented)

### 6.2 Missing Components to Implement
- **(a) Termux pkg verification:**
  - `pkg install -y python` invoked from adb shell; installer verifies pkg availability at runtime (command -v pkg) before falling back
  - Fallback chain: pkg → apt → pip
  - Installer records 'TERMX_PKG_OK' in state and exits 0; on failure, reports tried chain in --verbose
  - Verified with real Termux device/emulator (no su/root required)
- **(b) Ubuntu/proot-distro installation:**
  - Dedicated install_proot.sh/pyproot.yml that detects proot-distro via /usr/bin/proot or .proot-distro marker
  - Creates base dir under $HOME/.proot-distro/... or $XDG_DATA_HOME
  - Uses proot-distro's python3/pip with --system-site-packages style venv
  - Registers systemd user service OR proot-compatible background wrapper (no systemd dependency)
  - `elara doctor` passes on proot host with all deps available
- **(c) Desktop computer-use GUI fix:**
  - X11 auth fixed: no 'cannot open display' and no 'MIT-MAGIC-COOKIE missing' under XAUTHORITY
  - Wayland fallback (XWayland or --no-sandbox paths) for modern desktops
  - GUI smoke test: starts server, opens dashboard via local display, reports window/frame rendered
  - Automated check: browser widget/computer-use session can launch without manual X auth config
  - CI job on headless desktop runner (Xvfb + firefox/chromium)
- **(d) Cross-platform installation testing:**
  - CI matrix with jobs: linux, macos, windows, termux (adb emulator or CI Termux), proot-distro
  - Each job runs installer non-interactively (--yes), then elara --help, status, doctor, import, /health, /chat smoke
  - Uninstall job verifies clean removal
  - Shellcheck on .sh installers; pwsh syntax check on .ps1
  - Release artifacts built per platform with SHA256 checksums
- **(e) CLI/API cross-platform verification:**
  - Scripted run of every COMMAND_REGISTRY command (status, doctor, tools list/enable/disable/info, agents list/start/stop/logs, config get/set/show/reset/providers/path, update, rollback, repair, uninstall, admin create, onboard, start, stop, restart, logs, version) on each platform
  - /health 200, /v1/auth/me, /v1/agents/positions, /v1/live WebSocket ping/pong across all platforms
  - Tests exercised with python -m pytest tests/ and also via installed console script `elara` (not just python -m)
  - No platform-specific sys.platform branches in CLI/API code paths (use adapters only)

### 6.3 Acceptance Criteria
- Termux: pkg install works from adb shell; installer verifies pkg availability; TERMX_PKG_OK recorded; fallback chain works; exits 0 on success
- Proot-distro: install_proot.sh creates base dir; elara doctor passes; background wrapper works; CI job on proot-distro image
- Desktop GUI: X11 auth fixed; Wayland fallback works; GUI smoke test passes; no manual X auth config needed
- CI matrix: all platforms install, start, pass /health, /chat, elara status; clean uninstall; shellcheck + pwsh syntax OK
- CLI/API: all COMMAND_REGISTRY commands scripted on each platform; no platform-specific sys.platform branches; TestClient-based API tests pass

### 6.4 Tests
- Unit: platforms detection (IS_TERMUX true on android arm64), storage path resolution per platform, network binding default
- CLI: pytest tests/cli/* — elara <command> via installed console script on each platform
- API: pytest tests/api/* — TestClient on FastAPI app asserting /health, /v1/auth/login, /v1/agents/positions, WebSocket ping/pong
- Bootstrap: pytest tests/bootstrap/* — EnvironmentDetector, DependencyAuditor, Installer, StatusService for proot-distro + Termux profiles
- Installer: shellcheck install_linux.sh install_macos.sh install_termux.sh install.sh; pwsh syntax check install_windows.ps1; CI 'installer-matrix' job
- GUI: Python smoke test using platform display (Xvfb on Linux/macOS, Windows equivalent) asserting dashboard HTTP 200 + computer-use widget process starts
- Integration: platform-agnostic test_install_matrix.py — given platform key, invokes installer, waits for /health 200, asserts elara status + --version exit 0, uninstalls
- CLI inventory: tests verify all 16 COMMAND_REGISTRY commands exist with help text

---

## 7. Implementation Sequence

| Order | Phase | Blocker |
|-------|-------|---------|
| 1 | P0 (Security) | None — must be first |
| 2 | P1 (Execution/Tools) | P0 |
| 3 | P2 (Delegation/Scheduler) | P0, P1 |
| 4 | P3 (Memory/Recovery/Scheduler) | P0, P2 |
| 5 | P4 (Voice) | P0, P1 |
| 6 | P5 (Cross-platform) | P0, P1, P2 |

---

## 8. Risks and Mitigations

| Risk | Mitigation |
|------|------------|
| Sub-agent IPC complexity | Start with same-process IPC, add daemon IPC in P0 |
| Voice quality (EN + Roman Urdu) | Use multilingual model with language-specific heads; benchmark WER both directions |
| Security daemon availability | Fallback: local ToolSafetyPolicy fast-path; fail-closed on IPC failure |
| Cross-platform test matrix CI cost | Start with Linux only, add macOS, then Windows, then Termux |
| Voice-first UX disruption | Provide keyboard+text fallback; default voice off until P4 complete |

---

## 9. Success Metrics

| Metric | Current | Target (P5) |
|--------|---------|-------------|
| Reliability tests passing | 8/16 (59%) | 16/16 (100%) |
| API endpoints working | 10/17 (59%) | 17/17 (100%) |
| Tool catalog tools | 43+ | 43+ (all with tests) |
| Voice pipeline | Static file-to-file | Full-duplex streaming |
| Cross-platform | 4 documented, some unverified | All 4 verified in CI |
| Coverage gate | <80% on core | >=80% |
| Security vulnerabilities open | VULN-001..007, FIND-001..003 | All closed |

---

## 10. Next Steps

1. **Await sub-agent re-entries** — each sub-agent's results re-enter the conversation as a new message
2. **Consolidate roadmap findings** into this file
3. **Dispatch implementation sub-agents** for P0 (security hardening)
4. **Begin P0 work** — no application code modified (per user directive)

---

*Document generated: 2026-11-26 | For: Noman Ahmed Arain | Contact: WhatsApp, Pakistan (UTC+05:00) | Project: ELARA Galactic Command Universe*

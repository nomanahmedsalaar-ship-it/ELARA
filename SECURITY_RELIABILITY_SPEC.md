# ELARA Security & Reliability Specification

**Date:** 2026-10-30
**Scope:** Read-only audit of `C:/ELARA/elara/src/elara/`
**Target:** Independent platform security and reliability requirements
**Audited modules:** tools/, tasks/, agents/, execution/, bootstrap/, api/, memory/, providers/, config/, log/, security/

---

## 1. Sandboxing & Process Isolation

### 1.1 Current State

| Component | File | Status |
|-----------|------|--------|
| Terminal backend | `tools/terminal_backend.py` | PowerShellBackend (only working impl). DockerBackend and SSHBackend are stubs returning `not yet implemented`. |
| Terminal policy | `tools/terminal_policy.py` | Allow-list (`Get-Location`, `Get-ChildItem`, `python`, `pytest`, `git`) + block-patterns (piping, `Invoke-Expression`, `Remove-Item`, `shutdown`, etc.) |
| Process sandboxing | — | **None.** No Windows Job Objects, no container isolation, no WASM runtime. |

### 1.2 Assessment

- **Terminal execution** spawns `subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ...])` in the same process group and user session. A malicious command that bypasses the allow-list (e.g., argument injection via an allowed command) gains full user-level access.
- **DockerBackend/SSHBackend** exist as abstract backends but return stub errors. The architecture supports future sandboxed execution but nothing is wired up.
- **No sandboxing** for `execute_code` (not yet implemented) — no Python `venv`, no `restrictedpython`, no WASM (`wasmtime`), no gVisor.

### 1.3 Requirements

**S1 — Tool Execution Isolation**
- **Priority:** High
- **Requirement:** All tool execution must run in a sandboxed context. Minimum viable approach: Windows Job Object with `JOBOBJECT_BASIC_LIMIT_INFORMATION` limiting CPU time, memory, and blocking `CreateProcess` from child processes.
- **Alternative:** For cloud/production deployment, Docker container per task with `--security-opt no-new-privileges --read-only --tmpfs`.
- **Long-term:** WASM (`wasmtime`) for untrusted code execution (`execute_code` tool).
- **Current gap:** PowerShellBackend runs in the same process space with no job object.

**S2 — Terminal Backend Abstraction Completed**
- **Priority:** Medium
- **Requirement:** Complete DockerBackend and SSHBackend implementations. Default to DockerBackend in production environments.
- **Current gap:** Both backends return stub `BackendResult(success=False)`.

**S3 — Code Execution Sandbox**
- **Priority:** High (for future `execute_code` tool)
- **Requirement:** Python execution must use `restrictedpython` or equivalent sandbox. Never execute untrusted Python via `exec()` or `subprocess.run(["python", "-c", ...])`.
- **Current gap:** `execute_code` tool not yet implemented; `python -c` is blocked in TerminalCommandPolicy.

---

## 2. Permissions & Approval Policies

### 2.1 Current State

| Layer | File | Mechanism |
|-------|------|-----------|
| Safety policy | `tools/safety_policy.py` | Three-tier: `READ_ONLY_TOOLS`, `CONTROLLED_WRITE_TOOLS`, `RESTRICTED_TOOLS` |
| Deterministic approval | `tools/approval_policy.py` | Token-based matching: only `YES`, `APPROVE`, `CONFIRM`, `CONFIRMED`, `GO` accepted. `OK`, `SURE`, `maybe` etc. explicitly rejected. Conditional markers (`BUT`, `IF`, `WAIT`) veto everything. |
| Approval manager | `tools/approval_manager.py` | Single-use requests, 5-minute expiry, action/target binding, thread-safe (`threading.Lock`). |
| Execution bridge | `execution/bridge.py` | Intercepts controlled/restricted tools, creates `ApprovalRequest`, returns `APPROVAL_REQUIRED` result. |
| Decision runner | `tools/decision_runner.py` | Same approval gate for chat-mode tool calls. |
| Terminal policy | `tools/terminal_policy.py` | Regex block-patterns + command allow-list + git operation allow-list. |
| API approval | `api/task_routes.py` | `POST /tasks/{id}/approval` — accepts `yes`/`no`/`approved`/`denied`. |

### 2.2 Assessment

**Strengths:**
- Three-tier tool categorization is well-structured and extensible.
- Deterministic approval policy is correctly designed: fail-closed, token-based, no semantic interpretation.
- Single-use approval requests prevent replay attacks.
- Action/target binding prevents cross-authorization (approving file write on A cannot authorize deletion of B).
- Expiry prevents stale approvals.

**Weaknesses:**
- **No role-based access control (RBAC).** Single user, no multi-user model.
- **No approval policy granularity.** All controlled-write tools use the same policy. A bulk file delete and a small edit both require the same approval.
- **Terminal "restricted" classification** doesn't enforce approval — `_validate_restricted_tool` only checks the command is non-empty. It relies entirely on `TerminalCommandPolicy` allow-list.
- **No approval escalation.** Repeated approvals for the same action type don't trigger elevated scrutiny.
- **No user session binding.** Approval requests aren't tied to a user session — any caller can approve any pending request.

### 2.3 Requirements

**P1 — Approval Escalation Policy**
- **Priority:** Medium
- **Requirement:** After N consecutive approvals for the same tool within a time window, require explicit re-confirmation with a higher threshold (e.g., type the target path).

**P2 — Session-Bound Approvals**
- **Priority:** High
- **Requirement:** Each `ApprovalRequest` must include a `session_id` and `user_id`. The API approval endpoint must validate that the requester matches the session that created the request.

**P3 — Role-Based Tool Access**
- **Priority:** Medium
- **Requirement:** Introduce roles: `READER` (read-only tools), `EDITOR` (read + controlled-write), `ADMIN` (all tools). Default to `READER`.

**P4 — Terminal Command Granularity**
- **Priority:** Medium
- **Requirement:** TerminalCommandPolicy should be configurable per-environment (`development` vs `production`). Production should have a stricter default allow-list.

---

## 3. Credential Handling

### 3.1 Current State

| Credential | File | Storage |
|------------|------|---------|
| Gemini API key | `config/settings.py` | `os.getenv("GEMINI_API_KEY")` — plaintext env var |
| FreeLLM API key | `config/settings.py` | `os.getenv("ELARA_FREE_LLM_API_KEY")` — plaintext env var |
| Ollama URL | `config/settings.py` | `os.getenv("ELARA_OLLAMA_URL")` — plaintext |
| Magnitude URL | `config/settings.py` | `os.getenv("ELARA_MAGNITUDE_URL")` — plaintext |
| Memory data | `data/memories.json` | Unencrypted JSON file on disk |
| Bootstrap state | `data/bootstrap_state.json` | Unencrypted JSON file |
| Tasks/checkpoints | `data/tasks.db`, `data/checkpoints.db` | Unencrypted SQLite |

### 3.2 Assessment

- **No encryption at rest.** API keys in environment variables are standard practice but `memories.json` and SQLite databases contain potentially sensitive user data without encryption.
- **No keyring integration.** No `keyring` module usage. No Windows Credential Manager, OS Keychain, or libsecret.
- **No token rotation.** API keys are static. No refresh logic for OAuth tokens.
- **No credential revocation.** No mechanism to invalidate or rotate credentials.
- **Provider credentials in transit:** Gemini uses `google-genai` SDK (HTTPS by default). Ollama connects to `http://127.0.0.1:11434` (localhost, no TLS).
- **Bootstrap state** exposes `recovery_count: 210` — not a security issue but indicates unstable bootstrap.

### 3.3 Requirements

**C1 — OS Keyring Integration**
- **Priority:** High
- **Requirement:** Use `keyring` module to store API keys in Windows Credential Manager (`keyring.set_password("elara", "gemini_api_key", ...)`). Read via `keyring.get_password()`. Fallback to env vars for CI/CD.

**C2 — Encrypted Config**
- **Priority:** High
- **Requirement:** Use `cryptography.fernet` to encrypt `memories.json` and sensitive fields in SQLite. Derive encryption key from OS keyring-stored master key.

**C3 — Token Rotation**
- **Priority:** Medium
- **Requirement:** Implement token expiry tracking in `ElaraSettings`. For OAuth-based providers (future), implement refresh token rotation. For API-key providers, expose a `/admin/rotate` endpoint.

**C4 — Secure Bootstrap**
- **Priority:** Medium
- **Requirement:** Bootstrap state (`bootstrap_state.json`) should not persist credentials. The `recovery_count: 210` suggests repeated failed bootstrap cycles — add maximum retry limit and corruption detection.

---

## 4. Recovery & Durability

### 4.1 Current State

| Component | File | Mechanism |
|-----------|------|-----------|
| Execution checkpoints | `tasks/checkpoint.py` | SQLite-backed `CheckpointStore` with WAL mode. Saves `ExecutionCheckpoint` before each step. `get_latest()` for restart recovery. |
| Task persistence | `tasks/repository.py` | SQLite `TaskStore` with WAL mode. Atomic status transitions (`BEGIN IMMEDIATE`). State machine: `pending → running → completed/failed/cancelled/waiting_approval`. |
| Bootstrap recovery | `bootstrap/recovery.py` | Reads `bootstrap_state.json`, determines next stage, resumes controller. Backup to `.recovery` extension on corrupt state. |
| Retry policy | `tasks/checkpoint.py` | `RetryPolicy` with exponential backoff (1s base, 2x multiplier, 60s cap, 3 retries). |
| Duplicate guard | `tasks/checkpoint.py` | `DuplicateActionGuard` — SHA-256 keyed set of executed actions. In-memory only (lost on crash). |
| Task worker | `tasks/worker.py` | `resume_approved_task()` — restores checkpoint, validates step ID/tool match, re-executes from approval point. |
| Execution monitor | `tasks/checkpoint.py` | `ExecutionMonitor` — heartbeat tracking, stale task detection. In-memory only. |
| Recovery API | `bootstrap/recovery_api.py` | FastAPI `POST /bootstrap/recover` endpoint. |

### 4.2 Assessment

**Strengths:**
- **WAL journal mode** on SQLite databases provides crash safety for concurrent reads/writes.
- **Checkpoint before execution** pattern saves state before each step, not after.
- **Atomic task claiming** (`BEGIN IMMEDIATE`) prevents duplicate task execution across workers.
- **Step-level recovery** — resumed tasks validate step IDs and tool names match the saved checkpoint.
- **Bootstrap stage resumption** correctly identifies the next uncompleted stage.
- **Approval-aware resumption** — when a task is interrupted during approval, the worker saves `approval_request_id`, `step_tool_name`, `step_arguments` for replay.

**Weaknesses:**
- **DuplicateActionGuard is in-memory.** On crash/restart, the same action can be re-executed. Should be persisted in `checkpoints.db` (already has `idempotency_key` column but it's not integrated with `DuplicateActionGuard`).
- **ExecutionMonitor is in-memory.** Heartbeat/stale detection is lost on restart.
- **No WAL checkpoint for checkpoints.db itself.** While WAL mode is enabled, there's no periodic checkpoint (PRAGMA `wal_checkpoint`). This can lead to WAL file growth.
- **Bootstrap state is JSON, not atomic.** Writing to `bootstrap_state.json` is not atomic (no write-to-temp-then-rename pattern).
- **No graceful shutdown handler.** `TaskWorker.stop()` joins the thread but there's no `signal.SIGTERM` handler to flush checkpoints before exit.
- **MemoryStore (`memories.json`) has no WAL.** Direct `json.dump` without atomic rename.

### 4.3 Requirements

**R1 — Persisted DuplicateActionGuard**
- **Priority:** High
- **Requirement:** Integrate `DuplicateActionGuard` with `CheckpointStore` using the existing `idempotency_key` index. Check `get_by_idempotency_key()` before marking.

**R2 — Graceful Shutdown**
- **Priority:** High
- **Requirement:** Register `signal.SIGTERM`/`signal.SIGINT` handlers that: (1) save current checkpoints, (2) flush WAL databases, (3) stop worker threads, (4) exit.

**R3 — Atomic File Writes**
- **Priority:** Medium
- **Requirement:** All JSON file writes (`memories.json`, `bootstrap_state.json`) must use write-to-temp-then-rename (`os.replace()`) for crash safety.

**R4 — Periodic WAL Checkpoint**
- **Priority:** Low
- **Requirement:** Run `PRAGMA wal_checkpoint(PASSIVE)` periodically (every 100 commits or every 60 seconds) to prevent WAL file unbounded growth.

---

## 5. Audit Logging

### 5.1 Current State

| Component | File | Logging |
|-----------|------|---------|
| Logger | `log/logger.py` | Basic `logging.getLogger()` with `StreamHandler` and text format: `%(asctime)s | %(levelname)s | %(name)s | %(message)s` |
| Approval decisions | `tools/approval_manager.py` | `ApprovalDecision` dataclass captures full audit trail (request ID, action, target, user response, token classification, policy result, timestamps). **But not persisted to disk.** |
| Tool execution | `tools/executor.py` | No audit logging. No request/response capture. |
| API requests | `api/server.py` | No middleware for request/response logging. |
| Agent events | `agents/events.py` | `AgentEvent` dataclass with event type, agent name, message, severity. Published via `SignalBus`. Not persisted. |
| Bootstrap | `bootstrap/` | Bootstrap state includes `started_at`, `updated_at`, `completed_stages`. Not an audit log. |

### 5.2 Assessment

**Strengths:**
- `ApprovalDecision` dataclass has excellent structure for audit capture — every field needed for forensic analysis is present.

**Weaknesses:**
- **No structured audit log.** `ApprovalDecision` objects are created but never written to disk. They exist only in memory and are lost on restart.
- **No tool call audit trail.** `ToolExecutor.execute()` doesn't log which tool was called, with what arguments, and what the result was.
- **No API request logging.** FastAPI app has no middleware for request/response logging.
- **No centralized audit sink.** Logs go to stdout only. No file handler, no JSON structured format.
- **No log rotation.** `StreamHandler` with no size limit or rotation policy.
- **No log level configuration.** Hardcoded `logging.INFO`. No way to enable DEBUG for troubleshooting or WARN for production.

### 5.3 Requirements

**A1 — Structured Audit Log**
- **Priority:** High
- **Requirement:** Implement an `AuditLogger` that writes JSON-structured records to `data/audit.log`. Each record includes: `timestamp`, `event_type` (tool_call, approval_request, approval_decision, api_request, error), `task_id`, `user_id`, `details`.

**A2 — Approval Decision Persistence**
- **Priority:** High
- **Requirement:** Persist every `ApprovalDecision` to `data/audit.log` or a dedicated SQLite `audit_decisions` table. Include all fields from the dataclass.

**A3 — Tool Call Logging**
- **Priority:** High
- **Requirement:** `ToolExecutor.execute()` must log: tool name, arguments (redacted for credentials), result summary, duration, success/failure.

**A4 — API Request Logging**
- **Priority:** Medium
- **Requirement:** Add FastAPI middleware that logs request method, path, status code, duration to the audit log.

**A5 — Log Rotation**
- **Priority:** Low
- **Requirement:** `logging.handlers.RotatingFileHandler` with 10 MB max, 5 backup files.

---

## 6. Resource Monitoring

### 6.1 Current State

| Component | File | Monitoring |
|-----------|------|------------|
| Agent health | `agents/health_monitor.py` | Tracks failures and heartbeats via `AgentEvent` signals. `healthy` property. |
| Server health | `agents/server_monitor.py` | Tracks Ollama/Magnitude connectivity. `online` flag. |
| Combined monitoring | `agents/monitoring.py` | Aggregates agent + server health. |
| Execution monitor | `tasks/checkpoint.py` | `ExecutionMonitor` — heartbeat timestamps and progress per task. |
| Health endpoint | `api/server.py` | `GET /health` returns `{"status": "ok"}`. `GET /status` returns provider connectivity + monitoring state. |
| Task health | `api/task_routes.py` | `GET /tasks/health` returns pending/recoverable task counts. |

### 6.2 Assessment

**Strengths:**
- Multi-layer health monitoring: agent-level, server-level, task-level.
- Provider connectivity checks (Ollama, Magnitude) with online/offline status.
- WebSocket live endpoint with error reporting.

**Weaknesses:**
- **No CPU/memory monitoring.** No `psutil` integration. No per-task resource accounting.
- **No API cost tracking.** No token counting, no cost estimation, no per-provider rate tracking.
- **No rate limiting.** FastAPI app has no rate limiter. No request throttling.
- **No circuit breaker.** Provider failures don't trigger automatic fallback beyond `AIProviderRouter._fallback_providers`.
- **In-memory monitoring.** `ExecutionMonitor` and `AgentHealthMonitor` lose state on restart.
- **No alerting.** Alerts are stored in lists but never sent to external systems (email, webhook, notification).

### 6.3 Requirements

**M1 — CPU/Memory Monitoring**
- **Priority:** Medium
- **Requirement:** Use `psutil` to monitor ELARA process CPU%, memory RSS. Alert when CPU > 80% or memory > 80% of available. Log to audit stream.

**M2 — API Cost Tracking**
- **Priority:** Medium
- **Requirement:** Track tokens used per provider call. Store cumulative counts in `data/metrics.json` or SQLite. Expose via `GET /metrics`.

**M3 — Rate Limiting**
- **Priority:** Medium
- **Requirement:** Add `slowapi` or similar middleware to FastAPI. Default: 60 requests/minute for `/chat`, 10 requests/minute for `/tasks`.

**M4 — Circuit Breaker for Providers**
- **Priority:** Medium
- **Requirement:** After N consecutive failures from a provider, temporarily disable it and use the fallback. Implement with `tenacity` or custom circuit breaker.

---

## 7. Background Operations

### 7.1 Current State

| Component | File | Pattern |
|-----------|------|---------|
| Task scheduler | `tasks/scheduler.py` | Daemon thread polling every 60s. Checks cron schedules, creates tasks. |
| Task worker | `tasks/worker.py` | Daemon thread polling every 2s. Claims and executes pending tasks. Handles approval pauses. |
| Agent runtime | `agents/runtime.py` | Lifecycle: CREATED → RUNNING → COMPLETED/FAILED/BLOCKED. Signal-based event publishing. |
| Agent orchestrator | `agents/orchestrator.py` | Selects agents by capability, manages runtimes, executes goals. |
| Supervisor agent | `agents/supervisor.py` | Decomposes goals into subtasks, delegates to specialists. Sequential execution. |
| Server startup | `api/server.py` | FastAPI `lifespan` context manager initializes `TaskStore` and `TaskWorker`. |
| Signal bus | `agents/signal_bus.py` | Pub/sub for agent events. |

### 7.2 Assessment

**Strengths:**
- Clean separation of scheduler (cron) and worker (execution).
- Daemon threads for background operations.
- Signal bus for inter-agent communication.
- Task state machine with atomic transitions.
- Graceful worker shutdown via `stop()` + thread join.

**Weaknesses:**
- **No supervisor process management.** Daemon threads have no restart policy. If `TaskWorker` crashes with an unhandled exception, the thread dies silently.
- **No process health checks.** No periodic verification that background threads are alive.
- **No dead letter queue.** Failed tasks beyond max retries are simply marked `failed` — no re-queueing mechanism.
- **Single worker model.** Only one task worker thread. No concurrency for parallel task execution.
- **No graceful degradation.** If the default provider is down, the system doesn't automatically fall back to another provider (router has fallback, but only for specific task types).
- **Thread safety gaps.** `DuplicateActionGuard._executed_keys` and `ExecutionMonitor._heartbeats` are dicts without locks, accessed from the worker thread.
- **Bootstrap recovery count: 210** suggests the bootstrap process is in a failure loop.

### 7.3 Requirements

**B1 — Thread Supervisor**
- **Priority:** High
- **Requirement:** Wrap `TaskWorker` and `TaskScheduler` in a supervisor that monitors thread liveness and restarts on unexpected termination. Maximum restarts per minute to prevent restart loops.

**B2 — Background Health Check**
- **Priority:** Medium
- **Requirement:** Add a health check thread (or integrate with existing scheduler) that verifies: (1) task worker is alive, (2) SQLite databases are accessible, (3) default provider is reachable.

**B3 — Dead Letter Queue**
- **Priority:** Low
- **Requirement:** Tasks that exhaust retries move to a `DEAD_LETTER` status with error metadata. Expose via `GET /tasks?status=dead_letter` for manual inspection.

**B4 — Concurrent Worker Pool**
- **Priority:** Low
- **Requirement:** Support N parallel worker threads (configurable) for concurrent task execution. Use SQLite `BEGIN IMMEDIATE` for safe concurrent task claiming.

---

## 8. Gap Summary Matrix

| ID | Requirement | Priority | Category | Effort |
|----|-------------|----------|----------|--------|
| S1 | Tool Execution Isolation (Windows Job Objects) | High | Sandboxing | L (8h) |
| S2 | Complete DockerBackend/SSHBackend | Medium | Sandboxing | L (10h) |
| S3 | Code Execution Sandbox (restrictedpython/WASM) | High | Sandboxing | L (8h) |
| P1 | Approval Escalation Policy | Medium | Permissions | M (4h) |
| P2 | Session-Bound Approvals | High | Permissions | M (4h) |
| P3 | Role-Based Tool Access | Medium | Permissions | L (8h) |
| P4 | Environment-Aware Terminal Policy | Medium | Permissions | S (2h) |
| C1 | OS Keyring Integration | High | Credentials | M (4h) |
| C2 | Encrypted Config (Fernet) | High | Credentials | M (6h) |
| C3 | Token Rotation | Medium | Credentials | M (4h) |
| C4 | Secure Bootstrap (atomic writes, retry limit) | Medium | Credentials | S (2h) |
| R1 | Persisted DuplicateActionGuard | High | Recovery | M (4h) |
| R2 | Graceful Shutdown Handler | High | Recovery | M (4h) |
| R3 | Atomic File Writes | Medium | Recovery | S (2h) |
| R4 | Periodic WAL Checkpoint | Low | Recovery | S (1h) |
| A1 | Structured Audit Log | High | Audit | M (4h) |
| A2 | Approval Decision Persistence | High | Audit | M (4h) |
| A3 | Tool Call Logging | High | Audit | M (4h) |
| A4 | API Request Logging | Medium | Audit | S (2h) |
| A5 | Log Rotation | Low | Audit | S (1h) |
| M1 | CPU/Memory Monitoring | Medium | Monitoring | M (4h) |
| M2 | API Cost Tracking | Medium | Monitoring | M (4h) |
| M3 | Rate Limiting | Medium | Monitoring | M (4h) |
| M4 | Circuit Breaker for Providers | Medium | Monitoring | M (4h) |
| B1 | Thread Supervisor | High | Background | M (6h) |
| B2 | Background Health Check | Medium | Background | M (4h) |
| B3 | Dead Letter Queue | Low | Background | M (4h) |
| B4 | Concurrent Worker Pool | Low | Background | L (8h) |

**Total estimated effort:** ~125h across 27 requirements

---

## 9. Existing Strengths (Retain As-Is)

1. **Deterministic approval policy** — Token-based matching with explicit allow-list, conditional/uncertain rejection. No semantic interpretation. Correctly fail-closed.
2. **Single-use approval requests** — Bound to action/target, expiry-enforced, consumed-on-use.
3. **WAL-mode SQLite** — Both `tasks.db` and `checkpoints.db` use WAL journal mode for crash-safe concurrent access.
4. **Atomic task claiming** — `BEGIN IMMEDIATE` prevents duplicate execution.
5. **Step-level checkpointing** — Checkpoint saved before each execution step, not after. Enables recovery to exact step boundary.
6. **Approval-aware resumption** — Saved step ID, tool name, and arguments validated against resumed plan.
7. **Three-tier tool safety policy** — Clean separation of read-only, controlled-write, and restricted tools.
8. **Terminal command policy** — Allow-list + block-pattern + git operation restrictions.
9. **Bootstrap stage resumption** — Correctly identifies and resumes from the next uncompleted stage.
10. **Provider router with fallback** — `AIProviderRouter` supports per-task-type provider assignment and fallback chains.

---

## 10. Critical Risks

1. **No process sandboxing** — Tool execution runs with full user privileges. Any bypass of TerminalCommandPolicy grants unrestricted system access.
2. **In-memory duplicate guard** — `DuplicateActionGuard` is lost on crash. After restart, previously executed destructive actions (file delete, terminal commands) can be re-executed.
3. **No credential encryption** — API keys in plaintext env vars and unencrypted user data on disk.
4. **No audit trail** — Approval decisions exist only in memory. No forensic capability for post-incident analysis.
5. **Bootstrap in failure loop** — `recovery_count: 210` indicates the bootstrap process is stuck. Without a retry limit, this is an infinite loop.
6. **Thread crash recovery** — Background worker threads are not monitored. An unhandled exception kills the thread silently with no restart.
7. **No rate limiting** — API endpoints have no request throttling. An attacker can flood `/chat` or `/tasks`.

---

*Read-only audit. No code changes made. All findings based on current source at `C:/ELARA/elara/`.*

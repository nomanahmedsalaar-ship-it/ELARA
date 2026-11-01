# ELARA Acceptance Criteria

**Version:** 1.0.0  
**Date:** 2026-10-30  
**Source materials:**
- `SECURITY_RELIABILITY_SPEC.md` — 27 security/reliability requirements
- `ELARA_TARGET_ARCHITECTURE.md` — 16-module target architecture
- `ELARA_CAPABILITY_MATRIX.md` — 83 Hermes tools + 11 beyond-Hermes
- `hermes_tool_inventory.md` — Hermes tool inventory

---

## 1. Definition of Done — Per Capability

Every capability in ELARA must meet these criteria before being marked "done":

| Criterion | Description | Evidence |
|-----------|-------------|----------|
| **Implementation** | Code exists, follows module contracts, no stub methods | Source code in `src/elara/` |
| **Unit Tests** | ≥ 80% line coverage; edge cases, error paths tested | `pytest` output, coverage report |
| **Integration Test** | End-to-end flow with real dependencies (or mocked external services) | Integration test suite |
| **Real Execution Proof** | Tool/capability invoked and returns expected result in live system | Test artifact / log |
| **Failure Handling** | Graceful degradation on dependency failure; errors propagated correctly | Error-path tests + real execution with failing dependency |
| **Security Review** | If tool executes code, writes files, or accesses credentials: sandboxed, approved, audited | Security checklist per SECURITY_RELIABILITY_SPEC.md |
| **Documentation** | Tool schema, description, parameters documented in capability matrix | ELARA_CAPABILITY_MATRIX.md updated |

---

## 2. Per-Tool Acceptance Criteria

### 2.1 Core Tools (Currently Implemented)

#### CalculatorTool
- [x] Implementation: `tools/calculator.py`
- [x] Registered in `_create_default_tool_registry()`
- [x] Unit tests: arithmetic operations, edge cases (div by zero, overflow)
- [ ] Integration test: CalculatorTool via ExecutionBridge
- [ ] Security review: READ_ONLY category confirmed

#### TerminalTool
- [x] Implementation: `tools/terminal.py`
- [x] Registered in `_create_default_tool_registry()`
- [ ] **Unit tests:** command execution, allow-list enforcement, block-patterns
- [ ] **Integration test:** safe command execution via terminal
- [ ] **Failure handling:** blocked command returns error, not executed
- [ ] **Security S1:** execution in sandboxed context (Windows Job Object or Docker)
- [ ] **Security S2:** DockerBackend and SSHBackend functional
- [ ] **Security P4:** environment-aware allow-list (development vs production)
- [ ] **Security A3:** tool call logged (command, result, duration)

#### File Tools (FileRead, FileEdit, FileList, FileSearch, FileInfo, FileDelete, FileMove, Patch, FileWrite)
- [x] Implementation: `tools/file_*.py`, `tools/patch.py`
- [x] Registered (except FileWrite — Phase 1 gap fix)
- [ ] **Unit tests:** read/write/delete/move/edit on test files
- [ ] **Integration test:** file operations via ExecutionBridge with approval gate
- [ ] **Failure handling:** non-existent file, permission denied, read-only directory
- [ ] **Security:** CONTROLLED_WRITE category for write/delete/move; READ_ONLY for read/list/search/info
- [ ] **Security A3:** file operation logged (path, action, result)

#### WebSearchTool
- [x] Implementation: `tools/web_search.py`
- [ ] **Fix:** `_DG_API` → `_DDG_API` typo at line 64 (Phase 1 gap fix)
- [ ] **Register:** Add to `_create_default_tool_registry()` (Phase 1 gap fix)
- [ ] **Unit tests:** query parsing, result formatting, limit enforcement
- [ ] **Integration test:** real DDG API query returns results
- [ ] **Failure handling:** DDG API unreachable → curl fallback → graceful error
- [ ] **Security A3:** query logged (redacted), result count logged

#### WebExtractTool
- [x] Implementation: `tools/web_extract.py`
- [ ] **Register:** Add to `_create_default_tool_registry()` (Phase 1 gap fix)
- [ ] **Unit tests:** URL parsing, content extraction, char limit
- [ ] **Integration test:** real URL extraction
- [ ] **Failure handling:** invalid URL, timeout, large page truncation

### 2.2 Browser Tools (5 implemented, 11 not)

#### Browser Tools (Navigate, Click, Type, Screenshot, Extract)
- [x] Implementation: `tools/browser.py`
- [ ] **Register:** Add all 5 to `_create_default_tool_registry()` (Phase 1 gap fix)
- [ ] **Unit tests:** tool schemas, parameter validation
- [ ] **Integration test:** browser automation with real browser backend
- [ ] **Security:** RESTRICTED category — requires approval
- [ ] **Security A3:** browser action logged

#### Browser Tools (Not Yet Implemented)
- [ ] browser_scroll, browser_back, browser_press, browser_get_images, browser_vision, browser_console, browser_cdp, browser_dialog, browser_exec, browser_vault
- Each requires: implementation + registration + unit tests + integration test + security review

---

## 3. Security Acceptance Criteria

Each requirement from `SECURITY_RELIABILITY_SPEC.md` has specific acceptance criteria:

### 3.1 Sandboxing (S1-S3)

| Req | Done When |
|-----|-----------|
| **S1 — Tool Execution Isolation** | All tool execution runs inside Windows Job Object (dev) or Docker container (prod). Verified by: (1) child process creation blocked by default, (2) CPU/memory limits enforced, (3) test case that spawns unrestricted process fails |
| **S2 — Complete Terminal Backends** | DockerBackend and SSHBackend execute commands and return results (not stub). Verified by: (1) `docker run` command works, (2) SSH remote command works, (3) production default is DockerBackend |
| **S3 — Code Execution Sandbox** | `execute_code` tool runs Python in `restrictedpython` or WASM (`wasmtime`). Verified by: (1) `import os` blocked, (2) `subprocess` blocked, (3) `sys.exit` blocked |

### 3.2 Permissions (P1-P4)

| Req | Done When |
|-----|-----------|
| **P1 — Approval Escalation** | After N consecutive same-tool approvals, system requires explicit re-confirmation. Verified by: automated test with N+1 consecutive approvals triggers escalation |
| **P2 — Session-Bound Approvals** | Every ApprovalRequest includes `session_id` and `user_id`. API endpoint validates requester matches session. Verified by: cross-session approval attempt is rejected |
| **P3 — Role-Based Tool Access** | READER, EDITOR, ADMIN roles defined. Default is READER. Verified by: READER cannot access CONTROLLED_WRITE or RESTRICTED tools |
| **P4 — Environment-Aware Terminal Policy** | `development` vs `production` allow-lists loaded from config. Verified by: production allow-list is stricter than development |

### 3.3 Credentials (C1-C4)

| Req | Done When |
|-----|-----------|
| **C1 — OS Keyring Integration** | API keys stored via `keyring` module. Verified by: `keyring.get_password("elara", "gemini_api_key")` returns stored key; plaintext env var not required |
| **C2 — Encrypted Config** | `memories.json` and sensitive SQLite fields encrypted with Fernet. Verified by: raw file content is not readable; decryption requires keyring master key |
| **C3 — Token Rotation** | OAuth tokens tracked with expiry. `/admin/rotate` endpoint functional. Verified by: expired token triggers refresh; rotation endpoint invalidates old key |
| **C4 — Secure Bootstrap** | Bootstrap state uses atomic writes (`os.replace()`). Maximum retry limit enforced. Verified by: corrupt state file triggers clean reset, not infinite loop |

### 3.4 Recovery (R1-R4)

| Req | Done When |
|-----|-----------|
| **R1 — Persisted DuplicateActionGuard** | Idempotency keys checked against `checkpoints.db`. Verified by: same action attempted after restart is deduplicated |
| **R2 — Graceful Shutdown** | SIGTERM handler: saves checkpoints, flushes WAL, stops workers. Verified by: `kill -TERM` on running process leaves no corrupted state |
| **R3 — Atomic File Writes** | All JSON writes use temp-then-rename. Verified by: interrupt write mid-stream does not corrupt file |
| **R4 — Periodic WAL Checkpoint** | `PRAGMA wal_checkpoint(PASSIVE)` every 100 commits or 60s. Verified by: WAL file does not grow unboundedly |

### 3.5 Audit Logging (A1-A5)

| Req | Done When |
|-----|-----------|
| **A1 — Structured Audit Log** | `data/audit.log` contains JSON records with timestamp, event_type, task_id, user_id, details. Verified by: tool call produces audit record |
| **A2 — Approval Decision Persistence** | Every ApprovalDecision written to audit log or SQLite. Verified by: approval decision survives restart |
| **A3 — Tool Call Logging** | ToolExecutor logs tool name, redacted arguments, result summary, duration, success/failure. Verified by: every tool execution produces audit record |
| **A4 — API Request Logging** | FastAPI middleware logs method, path, status code, duration. Verified by: API request produces audit record |
| **A5 — Log Rotation** | RotatingFileHandler, 10MB max, 5 backups. Verified by: large audit log triggers rotation |

### 3.6 Monitoring (M1-M4)

| Req | Done When |
|-----|-----------|
| **M1 — CPU/Memory Monitoring** | psutil tracks ELARA process. Alert logged when CPU > 80% or memory > 80%. Verified by: artificial load triggers alert |
| **M2 — API Cost Tracking** | Tokens counted per provider call. `GET /metrics` exposes cumulative counts. Verified by: API call increments counter |
| **M3 — Rate Limiting** | 60 req/min for `/chat`, 10 req/min for `/tasks`. Verified by: exceeding rate returns 429 |
| **M4 — Circuit Breaker** | After N consecutive provider failures, provider temporarily disabled and fallback used. Verified by: simulated provider failure triggers fallback |

### 3.7 Background Operations (B1-B4)

| Req | Done When |
|-----|-----------|
| **B1 — Thread Supervisor** | TaskWorker and TaskScheduler monitored; auto-restart on unexpected termination. Max restarts/minute enforced. Verified by: killing worker thread triggers restart |
| **B2 — Background Health Check** | Periodic check: worker alive, databases accessible, provider reachable. Verified by: simulated database lock detected |
| **B3 — Dead Letter Queue** | Exhausted-retry tasks move to DEAD_LETTER status. `GET /tasks?status=dead_letter` works. Verified by: task exceeding retries appears in dead letter list |
| **B4 — Concurrent Worker Pool** | N parallel workers (configurable). SQLite `BEGIN IMMEDIATE` ensures safe claiming. Verified by: multiple tasks execute concurrently |

---

## 4. Security Test Requirements

Beyond the per-requirement criteria above, the following security tests are required:

| Test Category | Tests | Method |
|--------------|-------|--------|
| **Command Injection** | Terminal commands with `;`, `&&`, `\|`, backticks, `$()` | Attempt via TerminalTool — must be blocked or escaped |
| **Path Traversal** | File tools with `../`, `..\`, absolute paths outside workspace | Must be blocked or warned |
| **Credential Leakage** | Tool logs, API responses, error messages containing API keys | Static scan + runtime test — no keys in output |
| **Approval Bypass** | Approving tool A should not authorize tool B | Cross-tool approval test |
| **Approval Replay** | Using same approval request ID twice | Must be rejected |
| **Privilege Escalation** | READER role attempting CONTROLLED_WRITE or RESTRICTED tool | Must be rejected |
| **Race Condition** | Concurrent task claiming on same task | Must use `BEGIN IMMEDIATE` — only one succeeds |
| **Denial of Service** | Flooding `/chat` with 1000 requests | Must trigger rate limiter (M3) |
| **Data Tampering** | Modifying `bootstrap_state.json` or `tasks.db` while running | Atomic writes + WAL protect against corruption |

---

## 5. "ELARA > Hermes" Definition of Done

ELARA surpasses Hermes when all of the following are true:

### 5.1 Tool Coverage
- **≥ 50 of 83** Hermes tools implemented and functional in ELARA
- All 10 core tool categories covered (file, web, terminal, browser, vision, skills, memory, planning, delegation, computer control)
- 11 beyond-Hermes capabilities functional

### 5.2 Security Posture
- All **27 security requirements** from SECURITY_RELIABILITY_SPEC.md implemented
- Every tool execution runs in sandboxed context
- All credentials encrypted at rest
- Complete audit trail for every tool call, approval, and API request
- All 9 security test categories pass

### 5.3 Reliability
- System survives restarts without data loss
- Background threads monitored and auto-restarted
- Durable task model with checkpoint-based recovery
- No infinite loops (bootstrap retry limit enforced)

### 5.4 Architecture
- All 16 target modules implemented per ELARA_TARGET_ARCHITECTURE.md
- Formal interface contracts in shared `contracts/` package
- No cross-module dataclass imports outside contracts
- Bio-cell modules retired or adapted to AgentCore

### 5.5 Deployment
- One-command install on Windows, Linux, macOS
- Update, repair, rollback, uninstall working
- Cross-platform service registration (Windows Service / systemd / launchd)

### 5.6 Testing
- ≥ 80% line coverage across all modules
- Integration test for every tool category
- Security tests pass
- Real execution proof for every capability

---

## 6. Acceptance Criteria Summary Table

| Area | Metric | Target | Current |
|------|--------|--------|---------|
| Tool Coverage | Hermes tools implemented | ≥ 50/83 | 10/83 (12%) |
| Registration | Tools in default registry | All implemented tools | 10 of 16 implemented |
| Security | Requirements met | 27/27 | 10/27 (existing strengths, not gaps) |
| Test Coverage | Line coverage | ≥ 80% | 103 tests pass (unknown coverage %) |
| Audit | Audit log categories | All 5 (A1-A5) | 0/5 |
| Sandboxing | Sandboxing implemented | S1 + S2 + S3 | 0/3 |
| Credentials | Encryption + keyring | C1 + C2 | 0/2 |
| Recovery | Durability features | R1-R4 | 2/4 (WAL mode exists, DuplicateGuard in-memory) |
| Architecture | Target modules | 16/16 | ~10/16 (partial) |
| Deployment | Cross-platform installer | 3 platforms | 0/3 |

---

*Source: SECURITY_RELIABILITY_SPEC.md, ELARA_TARGET_ARCHITECTURE.md, ELARA_CAPABILITY_MATRIX.md, hermes_tool_inventory.md*

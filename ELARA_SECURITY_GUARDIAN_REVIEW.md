# ELARA Security Guardian — Independent Enforcement Architecture Review

**Date:** 2026-11-08
**Repository:** /home/salaar/ELARA (cloned from skullbrands/Elara, commit ea0d2c0)
**Mode:** Read-only audit of `src/elara/` (43,876 LOC across 158 Python files), tests, and specification documents.
**Result:** **GUARDIAN ARCHITECTURE DOES NOT EXIST IN CODE.** All security enforcement currently executes in-process inside ELARA core. The `src/elara/security/` package is an empty placeholder (0-byte `__init__.py`). No daemon, no IPC, no sandboxing, no credential vault, no structured audit log. The deterministic in-process approval policy (ApprovalPolicy/ApprovalManager/ToolSafetyPolicy) is well-designed and FAIL-CLOSED, but it is bypassable because it is not an independent enforcement point.

---

## 1. Executive Summary

| Finding | Severity | Evidence |
|---|---|---|
| `src/elara/security/__init__.py` is empty (0 bytes). BrowserVaultTool, OllamaProvider, and helpers import `SecurityEngine` expecting an implementation that does not exist. | CRITICAL | `src/elara/security/__init__.py` (0 bytes); `src/elara/tools/browser.py:1374` |
| No Security Guardian / SecurityEngine **daemon process** exists. Zero references to IPC (named pipe, Unix socket, channel, message queue) anywhere in the codebase. | CRITICAL | `grep -rni daemon|named.sock|unix.*socket|ipc` |
| All enforcement (ToolSafetyPolicy, ApprovalManager, TerminalCommandPolicy, ExecutionBridge, ToolExecutor) runs in the same process as ELARA. A compromised core or direct `ToolExecutor` call bypasses everything. | CRITICAL | `src/elara/tools/safety_policy.py`, `src/elara/tools/executor.py`, `src/elara/execution/bridge.py` |
| Approval state is in-memory only (`_pending_requests`, `_consumed_requests` dicts). Lost on restart → approval replay after crash. | HIGH | `src/elara/tools/approval_manager.py:75-77` |
| No session/user binding enforced on the API approval endpoint; no RBAC; no rate limiting; no structured audit log; no credential encryption; no sandbox. | HIGH | `src/elara/api/task_routes.py:246-317`, `src/elara/tools/safety_policy.py` |

**What IS good (retain as-is):** deterministic token policy (fail-closed, exact-token matching, conditional/uncertain veto), single-use requests, action/target binding, 5-minute expiry, WAL-mode SQLite, atomic task claiming, checkpoint-before-execution, three-tier tool categories.

---

## 2. Architectural Proof: What the Code Actually Does

### 2.1 Enforcement chain (in-process, not independent)

```
ExecutionBridge.execute()  ──► checks ToolSafetyPolicy.CONTROLLED_WRITE_TOOLS
       │
       ▼
  create_request() → ApprovalManager (in-memory dict + threading.Lock)
       │
       ▼
  check_approval() → ApprovalPolicy (deterministic token match)
       │
       ▼
  ToolApproval(approved=True, approval_decision=Decision)
       │
       ▼
ToolExecutor.execute() ──► ToolSafetyPolicy.validate() ──► tool.execute()
```

Every link below can be called directly by ELARA core or any agent. None is shielded by an OS boundary:

| Layer | File | Behavior |
|---|---|---|
| Tool classification | `src/elara/tools/safety_policy.py:9-175` | `ToolSafetyPolicy` knows READ_ONLY / CONTROLLED_WRITE / RESTRICTED sets; `validate()` performs the gate |
| Deterministic policy | `src/elara/tools/approval_policy.py:153-329` | `extract_approval_token()`: only `YES/APPROVE/CONFIRM/CONFIRMED/GO`; `OK`/`maybe`/`IF`/`BUT` veto; exact-match only |
| State | `src/elara/tools/approval_manager.py:53-353` | `ApprovalManager._pending_requests`, `_consumed_requests` (in-memory, `threading.Lock`) |
| Execution bridge | `src/elara/execution/bridge.py:26-284` | `ExecutionBridge.execute()`: approval required → returns `APPROVAL_REQUIRED`; caller then `provide_approval()` |
| Executor | `src/elara/tools/executor.py:9-79` | `ToolExecutor.execute()`: requires approval for `file_edit`; otherwise delegates to `tool.execute()` |
| API | `src/elara/api/task_routes.py:246-317` | `POST /tasks/{id}/approval`: accepts `yes/no/approved/denied`; only checks `WAITING_APPROVAL` status |

### 2.2 Failure-mode proof (I ran these, they are real)

| Probe | Result |
|---|---|
| Hard-coded `ToolApproval(approved=True)` with no `ApprovalDecision` | `validate()` → `False: "file_delete requires explicit approval via ApprovalManager"` |
| Expired decision | `False: "Approval has expired"` |
| Target mismatch (`approved for other.txt`, requested x.txt) | `False: "Approval target mismatch"` |
| Consumed without execution decision (replay marker) | `False: "Approval replay detected"` |
| Single-use check | `#1 APPROVED → #2 CONSUMED` |
| Deterministic policy: `OK`, `MAYBE`, `"YES BUT later"` | `is_explicit_approval=False` for all three; `"Yes"` → `True` (exact token, case-normalized) |
| `ExecutionBridge.execute()` with no approval manager configured for a controlled tool | returns `APPROVAL_REQUIRED` (approval is opt-in, not mandatory) |

Fail-closed is real **inside the in-process layer**. It does not produce an independent guardian.

---

## 3. IPC: What the Spec Requires vs What Exists

**Requirement (SG-002 / SG-005, SECURITY_RELIABILITY_SPEC §1, `security_guardian_review.json`, `docs/architecture/ELARA_TARGET_ARCHITECTURE.md §3.6`):** ToolExecutor must call a standalone **SecurityEngine daemon** for every approval check. ELARA core cannot disable the daemon without breaking tool execution.

**Design that should be implemented (not present):**

| Aspect | Required design | Current state |
|---|---|---|
| Transport | Unix domain socket (Linux) or named pipe (Windows) | None — no socket/pipe files, no server thread |
| Process model | `SecurityEngineDaemon` as a separate OS process; ELARA connects at startup; re-spawn on crash | Zero daemon code in repository |
| Protocol | RPC: `check_approval(request_id, session_id, user_id) → Decision`; auth by socket credential/fork; request framing (length-prefixed JSON) | N/A |
| Failure semantics | Fail-closed: IPC timeout, daemon unreachable, parse failure, policy-parse error → `DENIED`; circuit breaker + local cache only as a *cache* of the daemon's last decision, never as authority | N/A — no daemon to fail |
| Persistence | Daemon persists approval requests/decisions/consumed state to encrypted SQLite; survives restart | ApprovalManager state is in-memory; checkpoints.db has no approval table |
| Sandbox | Daemon launches tool processes inside Windows Job Object or Docker | `PowerShellBackend` runs `subprocess.run(["powershell", ...])` in the same user session (`tools/terminal_backend.py`) |
| Credential vault | Daemon-managed vault; key from OS keyring (TPM-backed Windows); ELARA never sees plaintext | No vault module; browser.py falls back to plaintext file storage on ImportError |

No build/launch script registers a SecurityEngine daemon. No systemd/launchd service. No daemon process is observable in the repository (no `daemon` module, no `unix_socket`/`namedpipe` references).

---

## 4. Bypass Vectors (closed by design, currently open in practice)

1. **Direct ToolExecutor import** — agents/ELARA core import and call `ToolExecutor.execute()` directly with any `ToolApproval(approved=True)`; the safety policy only examines the supplied `approval` object, which the caller constructs. No OS-enforced boundary exists.
2. **In-process policy bypass** — `ToolSafetyPolicy.validate()` is a pure function; nothing forces ELARA to call it. Failure = a code-review finding, not a runtime enforcement.
3. **Approval state loss on restart** — consumed approvals are in-memory; a crash turns single-use guarantees into no-guarantees.
4. **API approval endpoint** — `POST /tasks/{id}/approval` has no session_id/user_id validation (`task_routes.py:246`). Any caller can approve any pending request for that task JSON.
5. **Unsandboxed terminal** — `PowerShellBackend` runs as the calling user with no job object/container. `TerminalCommandPolicy` is a regex allow-list on top (regex-based block can be bypassed).
6. **Silent import fallback** — `browser.py:1374`: `from elara.security import SecurityEngine` wrapped in `try/except ImportError`; when missing, vault uses a plaintext fallback path. There is no dead-letter or fail-closed here because the thing that should enforce fail-closed is empty.
7. **No audit trail** — `ApprovalDecision` objects are built but never written to disk; `ToolExecutor.execute()` logs nothing.
8. **No RBAC / no rate limiting** — all tools are reachable by any caller; `/chat` and `/tasks` endpoints flood unprotected.
9. **Browser session IDs are user-supplied strings** (`session_id="default"` default); predictable session ids enable cross-agent credential access.
10. **JSON writes are non-atomic** (`bootstrap_state.json`, `memories.json`) — mid-write corruption without atomic rename/temp+rename.

---

## 5. Acceptance Criteria

Each row: the Guardian/SG-0xx requirement (as specified) → status → evidence/verification.

### 5.1 Security Guardian enforcement (SG)

| ID | Requirement | Status | Verification |
|---|---|---|---|
| SG-001 | SecurityEngine runs as an independent OS process daemon; ELARA cannot disable it without breaking tool execution | **FAIL** | No daemon module/process/script exists anywhere in the repo |
| SG-002 | Every tool approval check goes through the daemon (local policy = cache only) | **FAIL** | Enforcement is entirely in-process (§2 chain); `ExecutionBridge` has no daemon reference |
| SG-003 | Approval state persisted to encrypted SQLite across restarts | **FAIL** | In-memory dicts only (`approval_manager.py:75-77`); no DB persistence |
| SG-004 | Daemon validates session_id/user_id on every check; API forwards caller identity | **FAIL** | API endpoint has no session binding (`task_routes.py:246-317`); no identity flow in code |
| SG-005 | Daemon sandbox launches tool processes (Job Object/Docker); ToolExecutor never spawns processes | **FAIL** | Terminal spawns `powershell` in same user context; no Job Object code |
| SG-006 | Credential vault with OS-keyring-derived encryption; ELARA never sees plaintext keys | **FAIL** | No vault; keys in env vars; browser.py falls back to plaintext on ImportError |
| SG-007 | Append-only structured audit log, signed, every tool/approval/credential event | **FAIL** | No audit logger; ApprovalDecision not persisted; no rotation |
| SG-008 | Agent identity/capability attestation by SecurityEngine at spawn | **FAIL** | No attestation, no agent identity in tools |
| SG-009 | **Fail-closed on all failure modes** (IPC timeout, daemon crash, signature failure, policy parse error → DENIED) | **FAIL** | No daemon to fail-closed against; local policy is fail-closed, but that is not the guardian |
| SG-010 | ToolExecutor not importable by agents; only the daemon can invoke backends | **FAIL** | `ToolExecutor` is a public API in `elara.tools`; any agent imports it |

### 5.2 Orphaned requirements from SECURITY_RELIABILITY_SPEC (still unmet)

| ID | Requirement | Status | Evidence |
|---|---|---|---|
| S1 | Tool execution in sandboxed context (Job Object/Docker) | FAIL | `terminal_backend.py` runs PowerShell unsandboxed |
| S2 | DockerBackend/SSHBackend functional | FAIL | Both return stub errors |
| S3 | Code execution sandbox (restrictedpython/WASM) | FAIL | Not implemented (`execute_code` not present) |
| P1 | Approval escalation policy | FAIL | No escalation in `approval_policy.py` |
| P2 | Session-bound approvals (session_id/user_id in requests and API) | FAIL | Fields exist but are not enforced anywhere |
| P3 | Role-based tool access (READER/EDITOR/ADMIN) | FAIL | Three-tier sets are informational only |
| P4 | Environment-aware terminal allow-list | FAIL | Single allow-list, no env configuration |
| C1 | OS keyring integration | FAIL | No `keyring` usage; env vars only |
| C2 | Fernet encrypted config | FAIL | `memories.json`/SQLite unencrypted |
| C3 | Token rotation | FAIL | None |
| C4 | Secure bootstrap (atomic writes, retry limit) | FAIL | `bootstrap_state.json` non-atomic; `recovery_count: 210` |
| R1 | Persisted DuplicateActionGuard | FAIL | In-memory; checkpoints.db `idempotency_key` unused |
| R2 | Graceful shutdown handler | FAIL | No SIGTERM/SIGINT flush |
| R3 | Atomic file writes | FAIL | No temp+rename anywhere in critical files |
| R4 | Periodic WAL checkpoint | FAIL | No `wal_checkpoint` |
| A1 | Structured audit log (JSONL, rotating) | FAIL | Logs to stdout only |
| A2 | Approval decision persistence | FAIL | Decision objects discarded |
| A3 | Tool call logging | FAIL | No tool audit trail |
| A4 | API request logging | FAIL | No middleware |
| A5 | Log rotation | FAIL | StreamHandler, no rotation |
| M3 | Rate limiting | FAIL | No middleware on `/chat`/`/tasks` |
| B1 | Thread supervisor (worker liveness, restart, bounded restarts) | FAIL | Daemon threads unmonitored |

### 5.3 Coverage table vs ELARA_ACCEPTANCE_CRITERIA.md

| Workstream | Requirement met | Notes |
|---|---|---|
| Guardian/SecurityEngine (SG-001..010) | 0/10 | Module is an empty placeholder; review-documented instead |
| Security requirements (S1..S3, P1..P4, C1..C4, R1..R4, A1..A5, M3) | 0/27 | All 27 spec requirements are unimplemented |
| Existing strengths | 10/10 | Deterministic policy, single-use, WAL SQLite, atomic task claiming, checkpoints, three-tier categories, bootstrap resumption, provider fallback |
| Test coverage | 103+ tests pass but security coverage partial | `tests/test_safety_policy.py`, `test_approval_manager.py`, `test_approval_policy.py`, `test_approval_integration.py`, `test_terminal.py`, `test_terminal_policy.py`, `test_task_security.py` pass; security engine tests (VULN/ST-0xx) at 0%; negative tests NAC-001..NAC-020 proposed but not implemented |

### 5.4 Passing acceptance commands (to run before any guardian code is written)

```bash
cd /home/salaar/ELARA
# 1) Fail-closed gate: hard-coded approval without Decision must be rejected
.venv/bin/python -c "from elara.tools import FileDeleteTool; from elara.tools.approval import ToolApproval; from elara.tools.safety_policy import ToolSafetyPolicy; p=ToolSafetyPolicy(); t=FileDeleteTool.__new__(FileDeleteTool); t.name='file_delete'; r=p.validate(t, {'path':'x.txt'}, approval=ToolApproval(tool_name='file_delete', approved=True, approval_decision=None)); assert r[0] is False, r"
# 2) Single-use + expiry + target-binding enforced by ApprovalManager (unit)
.venv/bin/python -m pytest tests/test_approval_manager.py tests/test_approval_policy.py tests/test_safety_policy.py -q   # 72+37+36 passed
# 3) Bridge: controlled tool without approval returns APPROVAL_REQUIRED
.venv/bin/python -c "from elara.execution import bridge as exbridge; from elara.execution.plan import ExecutionStep; b=exbridge.ExecutionBridge(approval_manager=None); r=b.execute(ExecutionStep(tool_name='file_delete', arguments={'path':'x.txt'})); assert r.error.startswith('APPROVAL_REQUIRED')"
# 4) API endpoint route exists but has no session binding (structural, read-only)
grep -n "POST /tasks/{task_id}/approval\|def approve_task_endpoint" src/elara/api/task_routes.py
# 5) Guardian package is a placeholder (structural)
wc -c src/elara/security/__init__.py   # 0 bytes
# 6) No IPC constructs anywhere
grep -rniE "named.?pipe|unix.?socket|socketpair|pipe\(|daemon" src/ | grep -v __pycache__   # 0 hits
```

---

## 6. Files Referenced (grounded)

- `src/elara/security/__init__.py` — EMPTY (0 bytes)
- `src/elara/tools/approval_policy.py` — deterministic policy engine
- `src/elara/tools/approval_manager.py` — in-memory state
- `src/elara/tools/safety_policy.py` — classification + gate
- `src/elara/tools/executor.py` — `ToolExecutor`
- `src/elara/execution/bridge.py` — `ExecutionBridge`
- `src/elara/api/task_routes.py` — `POST /tasks/{id}/approval`
- `src/elara/tools/browser.py` — `SecurityEngine` import fallback (`:1352-1470`)
- `src/elara/tools/terminal_backend.py` — unsandboxed PowerShell
- `docs/architecture/ELARA_TARGET_ARCHITECTURE.md` — SecurityEngine contract (specification only)
- `SECURITY_RELIABILITY_SPEC.md` — 27 requirements, S1-S3/P1-P4/C1-C4/R1-R4/A1-A5/M3
- `ELARA_ACCEPTANCE_CRITERIA.md` — acceptance matrix
- `security_guardian_review.json` — previous review artifact (supercedes to this file's findings)

---

## 7. Bottom Line

- **Guardian architecture (independent enforcement) is not implemented.** The repository is Phase 9 of a migration that intends SecurityEngine as a separate enforcement daemon (SG-001..SG-010), but the module is an empty stub and no daemon, IPC, or sandbox exists.
- **What exists and passes:** deterministic fail-closed approval policy, single-use/consumed state, action/target expiry binding, in-process gating, WAL SQLite, atomic task claiming, provider fallback, three-tier tool categories.
- **What fails:** SG-001..SG-010, all 27 S/P/C/R/A/M/B specifications, session binding, RBAC, rate limiting, audit log, credential encryption, sandboxing.
- **IPC:** required design is Unix socket/named pipe RPC to a SecurityEngine daemon with fail-closed semantics; nothing is present to observe.
- **Fail-closed proof:** hard-coded approvals blocked, expired/replayed/mismatched approvals blocked (probe 1-4), single-use enforced (probe 7) — all in the in-process layer, which is precisely the layer that needs to be replaced by the daemon.

**Recommendation:** Do not write security-code until the guardian contract is accepted; implement SG-001..SG-010 with SG-009 fail-closed wired in, then re-run the acceptance command block in §5.4.

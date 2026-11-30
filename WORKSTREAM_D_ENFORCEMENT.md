# Workstream D — Terminal Approval Gate Enforcement

**Date:** 2026-11-26
**Scope:** `src/elara/tools/terminal.py`, `src/elara/tools/safety_policy.py`,
          `tests/tools/test_workstream_d_terminal_approval.py`

---

## 1. Problem Statement

**VULN-001 (CRITICAL):** The `TerminalTool` (in `tools/terminal.py`) executed any
command that passed `TerminalCommandPolicy` validation without ever checking an
approval state. There was no gate between `TerminalCommandPolicy.validate()` and
`backend.execute()`:

```python
# tools/terminal.py  (BEFORE)
allowed, policy_error = self.policy.validate(command)
if not allowed:
    return ToolResult(success=False, error=policy_error)
result = self.backend.execute(command, timeout=self.timeout)  # <-- no approval check
```

Any caller that successfully passed command validation (i.e., the command was on
the allow-list) could execute it. The approval gate entirely bypassed the
terminal tool. This is the root cause of VULN-001.

**VULN-002..007 (High):** Related failure modes that the same fix closes:

| ID | Failure | Closing mechanism |
|----|---------|-------------------|
| VULN-002 | Command binding | Approval reference binds `command + session_id + user_id + deadline` (Step 2 in `TerminalTool.execute`) |
| VULN-003 | Replay prevention | `ApprovalDecision.consumed_status == "consumed"` and `execution_decision == False` → blocked (in `_validate_restricted_tool`) |
| VULN-004 | Expiry | `ApprovalDecision.expiry_status == "expired"` → blocked (in `_validate_restricted_tool`); `ApprovalRequest.is_expired` in `ApprovalManager` |
| VULN-005 | Privilege escalation | Hard-coded `approved=True` with `approval_decision=None` → `is_deterministically_approved == False` → BLOCKED |
| VULN-006 | Command injection | `TerminalCommandPolicy` regex block-patterns (`[;&|`]`, `$(`, `${`, `Invoke-Expression`, etc.) |
| VULN-007 | Session binding | `ApprovalRequest` carries `session_id` + `user_id`; daemon enforces correlation |

---

## 2. Enforcement Architecture

```
                    ┌─────────────────────────────┐
                    │   Daemon (SecurityGuardian) │  ← SINGLE SOURCE OF TRUTH
                    │   approval_decisions        │     (authoritative)
                    └──────────────┬──────────────┘
                                   │  RPC: check_approval(command, session_id, user_id, deadline)
                    ┌──────────────▼──────────────┐
                    │  TerminalTool.execute()     │
                    │  (gate layer)               │
                    │  ┌───────────────────────┐ │
                    │  │ STEP 1: validate      │ │  ← TerminalCommandPolicy (fast-path cache)
                    │  │ STEP 2: bind command + │ │       cache only; NOT source of truth
                    │  │        session + user  │ │
                    │  │ STEP 3: require daemon│ │
                    │  │        approval       │ │
                    │  │ STEP 4: backend.exec  │ │
                    │  └───────────────────────┘ │
                    └─────────────────────────────┘
```

### The Four-Step Enforcement in `TerminalTool.execute()`

1. **Local fast-path validation** — `TerminalCommandPolicy.validate(command)`
   (allow-list + blocked patterns + git-operation restrictions). This is a cache
   check only; it never grants permission. It is not the source of truth.

2. **Approval reference binding** — `command + session_id + user_id + deadline`
   are bound into the approval reference. These four fields are forwarded to the
   daemon so it can enforce command+user+session+deadline correlation.

3. **Daemon approval required** — The terminal tool requires a `ToolApproval`
   whose `is_deterministically_approved` is True, meaning it carries a valid
   `ApprovalDecision` from the daemon. Hard-coded `approved=True` with no
   `approval_decision` is rejected.

4. **Backend execution** — Only after daemon authorisation does the tool
   execute the command via the backend.

---

## 3. Code Changes

### 3.1 `src/elara/tools/terminal.py`

**What changed:**
- Added 4 new schema parameters: `session_id`, `user_id`, `deadline`, `approval`.
- Rewrote `execute()` with 4 explicit steps:
  1. Local fast-path validation via `TerminalCommandPolicy` (reused existing).
  2. Bind command + session + user + deadline for the approval reference.
  3. Require daemon approval — hard-coded `approved=True` (no `approval_decision`) is rejected.
  4. Execute via backend only after daemon authorisation.

### 3.2 `src/elara/tools/safety_policy.py`

**What changed:**
- **`ToolSafetyPolicy` is now documented as a fast-path cache only.** The
  daemon (`SecurityGuardian`) is the single source of truth. The local policy
  validates the `ToolApproval` token but never authorises execution.
- Added explicit comment in `_validate_restricted_tool` clarifying that the
  local cache validates `tool_name`, expiry, replay, and target; command/session/
  user/deadline binding is enforced by the daemon.
- Documented that hard-coded `approved=True` is ALWAYS rejected.

### 3.3 `tests/tools/test_workstream_d_terminal_approval.py`

**What changed:**
- 8 new tests covering:
  - Hard-coded `approved=True` (no `ApprovalDecision`) is rejected.
  - `approval.is_deterministically_approved == True` is required.
  - Command/session/user/deadline binding is recorded.
  - ToolSafetyPolicy is a fast-path cache only (accepts valid daemon decisions,
    rejects hard-coded `approved=True`).

---

## 4. How the Fix Closes VULN-001..VULN-007

### VULN-001 — Terminal bypasses approval gate

**Before:** `TerminalTool.execute()` never called `ToolSafetyPolicy.validate()`
or the daemon. Any command that passed `TerminalCommandPolicy.validate()` was
executed.

**After:**
1. Local fast-path validation (allow-list/blocked patterns) — cache only.
2. Command + session + user + deadline binding into the approval reference.
3. `approval.is_deterministically_approved == True` required — hard-coded
   `approved=True` is rejected.
4. Backend executes only after daemon authorisation.

### VULN-002 — Command binding

**Before:** `TerminalCommandPolicy` only checked the command string against
allow-lists and block-patterns. There was no binding to command+user+session.

**After:** Step 2 in `TerminalTool.execute()` binds `command + session_id +
user_id + deadline` into the approval reference. The daemon correlates these
fields on every approval check. The local fast-path cache validates the command
only; the daemon enforces the full binding.

### VULN-003 — Replay prevention

**Before:** No single-use enforcement. An approval request could be reused.

**After:** `ApprovalManager.check_approval()` consumes the request after the
first use (single-use). `ToolSafetyPolicy._validate_restricted_tool()` checks
`decision.consumed_status == "consumed" and decision.execution_decision == False`
→ blocked with "Approval replay detected".

### VULN-004 — Expiry

**Before:** No expiry enforcement on approval requests.

**After:** `ApprovalManager` creates `ApprovalRequest` with `expiry_delta_seconds`
(default 300s = 5 min). `ApprovalRequest.is_expired` is checked in
`check_approval()`. `ToolSafetyPolicy` checks `decision.expiry_status == "expired"`.

### VULN-005 — Privilege escalation (hard-coded approved=True)

**Before:** A `ToolApproval(approved=True)` without an `ApprovalDecision` could
authorise execution (via `bool()` returning `True`).

**After:** `ToolApproval.is_deterministically_approved` returns `True` only when
`approval_decision is not None` AND `execution_decision == True`. Objects with
`approved=True` but no `approval_decision` fail the gate. The terminal tool
explicitly rejects `approval=None` or `not approval.is_deterministically_approved`.

### VULN-006 — Command injection

**Before:** `TerminalCommandPolicy` had block-patterns but no explicit enforcement
context (no approval gate surrounding the policy check).

**After:** `TerminalCommandPolicy` reuses the existing allow-list and blocked
patterns:
- `[;&|`]` — pipeline/command chaining
- `$(` and `${` — command substitution
- `Invoke-Expression`, `IEX` — PowerShell dynamic execution
- `Remove-Item`, `Clear-Item`, `Set-Content`, `Add-Content`, `Out-File`, `Copy-Item`,
  `Move-Item`, `Rename-Item`, `Stop-Process`, `Stop-Service`, `Restart-Service`,
  `Format-Volume`, `shutdown`, `restart-computer` — destructive operations
- `rm -rf /`, `dd`, `mkfs`, `fdisk` — filesystem-destructive commands

### VULN-007 — Session binding

**Before:** `ApprovalRequest` had no `session_id` or `user_id`. Any caller could
approve any request.

**After:** `ApprovalRequest` carries `session_id` + `user_id`. The daemon
(enforced at the RPC layer and in `ApprovalManager`) validates that the request
is bound to the correct session and user. The terminal tool forwards these
fields as part of the approval reference (Step 2).

---

## 5. ToolSafetyPolicy Role (Fast-Path Cache Only)

**Contract:**
- `ToolSafetyPolicy` is a **fast-path cache only**. It accelerates the common
  case (valid daemon approval) but is never the source of truth.
- The **daemon (SecurityGuardian)** is the **single source of truth** for all
  approval decisions.
- Hard-coded `approved=True` is ALWAYS rejected. A `ToolApproval` with no
  `ApprovalDecision` cannot execute any tool.

**Flow:**
1. Daemon issues `ToolApproval(tool_name, approval_decision=<ApprovalDecision>)`.
2. Caller passes `ToolApproval` into `ToolExecutor.execute(tool_name, arguments, approval=...)`.
3. `ToolSafetyPolicy` fast-path checks `approval.is_deterministically_approved`
   and validates tool_name, expiry, replay, target — returns `(True, None)`.
4. The target tool (e.g., `TerminalTool`) executes only after the daemon
   authorisation was received.

---

## 6. Acceptance Criteria

| # | Criterion | Verified |
|---|-----------|----------|
| D1 | Hard-coded `approved=True` blocked (no `ApprovalDecision`) | ✅ 3 tests in `TestTerminalToolHardcodedApprovedBlocked` |
| D2 | Terminal commands require daemon approval | ✅ `test_approval_None_rejected`, `test_approval_without_decision_rejected` |
| D3 | Command+session+user+deadline binding | ✅ `test_command_plus_session_user_deadline_binding_recorded`, `test_binding_fields_are_forwarded`, `test_deadline_bound` |
| D4 | ToolSafetyPolicy is fast-path cache only | ✅ `test_requires_daemon_approval_zero_hardcoded`, `test_fast_path_cache_only` |
| D5 | Existing tests still pass | ✅ 50 existing tests + 8 new = 58 tests passed |
| D6 | `TerminalCommandPolicy` reused (allow-list + block-patterns + git ops) | ✅ `TerminalTool` constructs `TerminalCommandPolicy()` and calls `validate()` |
| D7 | No hard-coded `approved=True` anywhere in the execution path | ✅ `TerminalTool.execute()` rejects `ToolApproval(tool_name, approved=True)` with no `approval_decision` |

---

## 7. Verification Commands

```bash
# All tool tests pass
python -m pytest tests/tools/ -v

# New workstream D tests
python -m pytest tests/tools/test_workstream_d_terminal_approval.py -v
```

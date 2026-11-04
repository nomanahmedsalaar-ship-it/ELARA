📁 PHASE 6 — SECURITY + HARDENING

## Objective
Write comprehensive security tests and harden the task engine against common
vulnerabilities. Verify no regressions in existing test suite.

## Architecture Decisions (LOCKED)
1. All security tests must pass
2. No SQL injection possible (parameterized queries verified)
3. Approval cannot be bypassed via API manipulation
4. Triggers cannot create infinite loops (loop protection verified)
5. Rate limiting works (rate limit tests verify)
6. Full test suite: 847+ tests pass (plus new task tests)

## Files to Create
- tests/tasks/test_task_security.py (NEW)

## Implementation Steps

### Step 1: SQL Injection Tests
- Attempt SQL injection in task creation (goal field with SQL metacharacters)
- Attempt SQL injection in schedule creation (cron_expression, task_template)
- Attempt SQL injection in trigger config
- Verify all queries use parameterized SQL (code review + injection tests)
- Test: single quotes, double quotes, semicolons, UNION, DROP, INSERT, etc.

### Step 2: Approval Bypass Tests
- Attempt to approve a task that is not WAITING_APPROVAL (should fail)
- Attempt to approve a task with invalid request_id (should fail)
- Attempt to manipulate task status directly to skip WAITING_APPROVAL
- Attempt to approve with "YES" response for denied approval
- Verify: only real ApprovalManager.check_approval() can resume tasks
- Verify: API cannot directly set task to RUNNING

### Step 3: Unauthorized Access Tests (if applicable)
- For single-user: these may be N/A initially
- Note: if auth is added later, tests should verify:
  * Cannot cancel another user's task
  * Cannot approve another user's task
  * Cannot view another user's tasks

### Step 4: Input Validation Tests
- Create task with empty goal (should fail)
- Create task with extremely long goal (should fail or truncate)
- Create task with invalid priority (should fail)
- Create schedule with invalid cron (should fail)
- Create schedule with duplicate ID (should fail)
- Create trigger with invalid config (should fail)
- Create trigger with duplicate name (should fail)
- Attempt to cancel non-existent task (should fail with 404)
- Attempt to get non-existent task (should fail with 404)

### Step 5: Loop Protection Tests
- Create trigger T that creates task that fires event that matches T
- Verify: second firing is suppressed
- Create chain: T1 → task → event → T2 → task → event → T1
- Verify: no infinite loop, max depth enforced
- Test: rapid repeated triggering (rate limit should kick in)

### Step 6: Rate Limiting Tests
- Fire trigger rapidly (more than rate_limit_per_minute)
- Verify: excess firings are suppressed
- Verify: counter resets after window expires
- Test: cooldown blocks firing within cooldown period

### Step 7: Duplicate Suppression Tests
- Fire same event twice within suppression window
- Verify: second firing is suppressed
- Verify: suppression reason logged
- Test: different events are not suppressed

### Step 8: Task State Integrity Tests
- Verify: task status transitions follow valid state machine
- Verify: timestamps are set correctly (created_at, updated_at, started_at, completed_at)
- Verify: task metadata is preserved across transitions
- Verify: cancelled tasks cannot be resumed
- Verify: completed tasks cannot be modified

### Step 9: Worker Concurrency Tests
- Attempt to claim same task from two workers (if multi-worker)
- Verify: only one worker succeeds (atomic claim)
- Test: worker crash during execution → recovery
- Test: worker crash during approval pause → recovery

### Step 10: Scheduler Security Tests
- Verify: disabled schedule never creates tasks
- Verify: schedule with invalid cron never creates tasks
- Verify: no duplicate task creation for same occurrence
- Verify: scheduler survives restart (persistent state)

### Step 11: Full Suite Verification
- Run pytest -q
- Verify: existing 847 tests still pass (no regressions)
- Verify: all new task tests pass
- Fix any failures

## Tests Required (test_task_security.py)

### SQL Injection
- test_sqli_task_goal: SQL metacharacters in goal
- test_sqli_task_metadata: SQL in metadata values
- test_sqli_schedule_template: SQL in task_template
- test_sqli_cron_expression: SQL in cron_expression
- test_sqli_trigger_config: SQL in trigger config JSON

### Approval Bypass
- test_approval_bypass_wrong_status: approve non-WAITING_APPROVAL task
- test_approval_bypass_invalid_request_id: approve with fake request_id
- test_approval_bypass_direct_status_manipulation: set RUNNING directly
- test_approval_bypass_api_without_manager: API cannot bypass ApprovalManager

### Input Validation
- test_invalid_task_goal_empty: empty goal rejected
- test_invalid_task_goal_too_long: long goal rejected
- test_invalid_task_priority: invalid priority rejected
- test_invalid_schedule_cron: invalid cron rejected
- test_invalid_schedule_duplicate_id: duplicate ID rejected
- test_invalid_trigger_config: invalid config rejected
- test_invalid_trigger_duplicate_name: duplicate name rejected

### Loop Protection
- test_loop_detection_simple: trigger → task → event → same trigger
- test_loop_detection_chain: multi-trigger chain
- test_loop_detection_max_depth: depth limit enforced

### Rate Limiting
- test_rate_limit_blocks_excess: excess firings blocked
- test_rate_limit_resets: counter resets after window
- test_cooldown_blocks_rapid: cooldown period enforced

### Duplicate Suppression
- test_duplicate_suppression_same_event: same event suppressed
- test_duplicate_suppression_different_event: different events not suppressed
- test_duplicate_suppression_logging: suppression reason logged

### Task State Integrity
- test_status_transition_valid: valid transitions allowed
- test_status_transition_invalid: invalid transitions rejected
- test_timestamps_set_correctly: timestamps verified
- test_metadata_preserved: metadata across transitions
- test_cancelled_task_not_resumable: cancelled → cannot resume
- test_completed_task_not_modifiable: completed → cannot modify

### Scheduler Security
- test_disabled_schedule_no_execution: disabled → no tasks
- test_invalid_cron_no_execution: invalid cron → no tasks
- test_no_duplicate_occurrence: same occurrence → one task

## Security Checklist

- [ ] All SQL queries use parameterized queries (no string formatting)
- [ ] Approval cannot be bypassed via API
- [ ] Task status cannot be manipulated to skip WAITING_APPROVAL
- [ ] Triggers have loop protection
- [ ] Triggers have rate limiting
- [ ] Triggers have cooldown
- [ ] Triggers have duplicate suppression
- [ ] Input validation on all API endpoints
- [ ] Error messages don't leak sensitive information
- [ ] Task IDs are UUIDs (not sequential/intrusive)
- [ ] Scheduler doesn't execute tools directly (creates tasks)
- [ ] Triggers don't execute tools directly (create tasks)

## What NOT to Change

1. C3 ApprovalManager — untouched
2. ToolApproval, ToolSafetyPolicy — untouched
3. ToolDecisionRunner approval flow — untouched
4. ExecutionBridge approval flow — untouched
5. Existing production code — only add hardening, fix security issues
6. Existing tests — must continue to pass

## Regression Verification

After all security tests pass:
1. Run pytest -q (full suite)
2. Verify: 847 existing tests + all new task tests pass
3. If any existing test fails: investigate, fix, re-run
4. Do NOT weaken assertions to make tests pass
5. Do NOT modify C3 code unless security issue found (then report first)

## Final Verification Steps

1. pytest -q — full suite green
2. pytest tests/tasks/ -v — all task tests pass
3. pytest tests/ -k "approval" -v — C3 approval tests pass
4. git diff — verify only expected changes
5. git status — verify no unexpected files
6. Remove any temporary/debug files

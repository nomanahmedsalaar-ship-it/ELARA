📁 PHASE 4 — BACKGROUND WORKER

## Objective
Implement a single background worker that polls pending tasks and executes
them through the existing execution pipeline, with full C3 approval integration.

## Architecture Decisions (LOCKED)
1. Threading-based worker (single worker thread)
2. Priority-aware task claiming (HIGH > MEDIUM > LOW)
3. Atomic claim via SQLite (BEGIN IMMEDIATE + UPDATE ... WHERE status='PENDING')
4. Execution pipeline: Task → ExecutionPlanningService → ExecutionService →
   ToolCallingLoop → ApprovalManager (if needed) → Tool execution
5. WAITING_APPROVAL: persist everything needed to resume
6. Resume: use existing ApprovalManager.check_approval() — NO bypass
7. Graceful shutdown via threading.Event
8. Restart recovery: recover RUNNING and WAITING_APPROVAL tasks

## Files to Create/Modify
- src/elara/tasks/worker.py (NEW)
- src/elara/tasks/service.py (MODIFY — add resume_approved_task, recover_tasks)
- tests/tasks/test_task_worker.py (NEW)
- tests/tasks/test_task_recovery.py (NEW)

## Implementation Steps

### Step 1: TaskWorker class skeleton
- Fields:
  * task_store: TaskStore (from repository)
  * task_service: TaskService (from service)
  * execution_planner: ExecutionPlanningService (from execution)
  * execution_service: ExecutionService (from execution)
  * approval_manager: ApprovalManager (from tools — C3)
  * tool_registry: ToolRegistry (from tools)
  * logger: logging.Logger
  * poll_interval: float (seconds, default 5.0)
  * running: threading.Event
  * worker_thread: threading.Thread | None
  * current_task: Task | None

- Methods:
  * start(): start background thread
  * stop(): signal stop, wait for thread
  * run(): main worker loop (called by thread)
  * poll_and_execute(): claim + execute one task
  * execute_task(task): run task through execution pipeline
  * handle_approval_pause(task, approval_request_id): mark WAITING_APPROVAL
  * resume_approved_task(task_id, user_response): resume from paused state
  * handle_task_error(task, error): mark FAILED
  * cancel_task(task): mark CANCELLED

### Step 2: Task claiming (priority-aware, atomic)
- Use TaskStore.claim_pending_task() — already implemented
- Priority ordering: HIGH first, then MEDIUM, then LOW
- Atomic UPDATE with BEGIN IMMEDIATE
- Returns claimed task or None if no pending tasks

### Step 3: Task execution via existing pipeline
- Calls execution_planner.plan_goal(goal) → ExecutionPlan
- Calls execution_service.execute_plan(plan) → list of ExecutionResult
- Catches exceptions → marks task FAILED
- On success → marks task COMPLETED with result

### Step 4: WAITING_APPROVAL handling (C3 integration)
When ExecutionBridge encounters a controlled tool (file_edit, file_move):

1. ExecutionBridge.execute(step) calls approval_manager.create_request()
2. Returns APPROVAL_REQUIRED error (not a result)
3. Worker catches APPROVAL_REQUIRED:
   - Extract approval_request_id from error context
   - Mark task WAITING_APPROVAL
   - Store in task.metadata: {approval_request_id, current_step_index, step_data}
   - Persist task to SQLite (durable)
   - Log: "Task {id} paused for approval (request {request_id})"
   - Return from execute_task() — don't block worker

### Step 5: Approval resume via API
POST /tasks/{id}/approval with {response: "YES" | "NO"}:

1. API handler calls task_service.resume_approved_task(task_id, response)
2. task_service retrieves task, gets approval_request_id from metadata
3. Calls approval_manager.check_approval(request_id, response)
4. If approved (execution_decision=True):
   - Restore step_index and step_data from metadata
   - Call execution_bridge.provide_approval(response) → ToolApproval
   - Continue execution from saved step
   - Mark task RUNNING
5. If denied (execution_decision=False):
   - Mark task FAILED with error "Approval denied"
6. If request_id not found:
   - Mark task FAILED with error "Approval request not found"

### Step 6: Error handling
- ExecutionPlan creation fails → mark task FAILED
- ExecutionPlan execution fails (exception) → mark task FAILED
- Individual step fails → continue to next step? Or fail task?
  * Decision: fail the task (simpler, safer)
- Approval denied → mark task FAILED
- Task cancelled during execution → mark task CANCELLED

### Step 7: Cancellation
- Before each step, check if task.status == CANCELLED
- If cancelled: stop execution, mark CANCELLED
- API DELETE /tasks/{id} sets status=CANCELLED
- Worker checks status before claiming AND before each step

### Step 8: Graceful shutdown
- stop() sets running.clear()
- Worker loop exits after current task completes (or immediately if no task)
- join() the worker thread with timeout
- On shutdown: any WAITING_APPROVAL tasks remain WAITING_APPROVAL (recoverable)
- On shutdown: any RUNNING tasks... mark as FAILED? Or leave as RUNNING for recovery?

Decision: Leave RUNNING tasks as RUNNING. Recovery logic will handle them.
If a task was truly interrupted mid-execution, it will be marked FAILED on next
recovery attempt (execution will fail).

### Step 9: Restart recovery
- On worker start (or separate recovery function):
  * Query tasks with status='RUNNING' (crashed mid-execution)
  * Query tasks with status='WAITING_APPROVAL' (paused for approval)
  * For RUNNING tasks: attempt to re-execute from last known step
    - If execution fails: mark FAILED
    - If execution succeeds: mark COMPLETED
  * For WAITING_APPROVAL tasks: leave as-is (awaiting approval)
    - They will be resumed when approval is provided via API

### Step 10: Logging
- INFO: task claimed, task started, task completed, task failed
- WARNING: task cancelled, approval paused, recovery attempt
- ERROR: execution exception, approval request not found

## Tests Required

### Unit Tests (test_task_worker.py)
- test_worker_start_stop: lifecycle
- test_worker_no_tasks: when no pending tasks, poll returns None
- test_worker_executes_pending_task: claims + executes + marks COMPLETED
- test_worker_priority_order: HIGH before MEDIUM before LOW
- test_worker_marks_failed_on_exception: execution raises → FAILED
- test_worker_handles_approval_pause: controlled tool → WAITING_APPROVAL
- test_worker_resume_approved_task: approval → task continues → COMPLETED
- test_worker_denied_approval: approval denied → FAILED
- test_worker_cancels_task: cancel → CANCELLED, worker stops executing
- test_worker_graceful_shutdown: stop during execution → completes or stops
- test_worker_recovery_running_tasks: recover crashed RUNNING tasks
- test_worker_recovery_waiting_approval: WAITING_APPROVAL tasks preserved

### Integration Tests (test_task_recovery.py)
- test_crash_recovery_scenario: simulate crash, verify recovery
- test_approval_pause_resume_full_flow: end-to-end approval flow
- test_worker_restart_preserves_state: restart doesn't lose tasks

## Integration Point with C3 ApprovalManager

The worker MUST use the same ApprovalManager instance as the rest of ELARA.
This is critical for security consistency.

Flow:
1. TaskWorker.execute_task(task) calls execution_planner.plan_goal(task.goal)
2. Gets ExecutionPlan with steps
3. Calls execution_service.execute_plan(plan)
4. ExecutionService calls ExecutionBridge.execute(step) for each step
5. ExecutionBridge detects controlled tool → creates ApprovalRequest
6. Returns APPROVAL_REQUIRED error ← WORKER CATCHES THIS
7. Worker stores approval_request_id + step info in task.metadata
8. Worker marks task WAITING_APPROVAL, persists, returns
9. API receives approval → task_service.resume_approved_task()
10. resume_approved_task() calls approval_manager.check_approval()
11. If approved: gets ToolApproval, calls execution_bridge.provide_approval()
12. Continues execution from saved step

**Critical:** The worker does NOT call approval_manager directly for tool execution.
It uses the existing ExecutionBridge flow. The only new integration is:
- Catching APPROVAL_REQUIRED and persisting
- Resuming via approval_manager.check_approval() + execution_bridge.provide_approval()

## Security Considerations

1. **Approval bypass prevention**: Worker cannot skip WAITING_APPROVAL state.
   The only way to resume is through the API approval endpoint, which uses
   the real ApprovalManager.check_approval() flow.

2. **Task injection**: Task goals are passed to ExecutionPlanningService.
   The planner may use LLM to generate steps. Must validate steps before
   execution (already done by ExecutionPlanValidator).

3. **Priority manipulation**: Task priority is set at creation. Worker respects
   it. API must validate priority values.

4. **Cancellation race condition**: Worker checks status before each step.
   If cancelled mid-step, the step may complete but task is marked CANCELLED.
   Acceptable for initial implementation.

5. **Recovery safety**: Recovered RUNNING tasks re-execute from scratch.
   If a step has side effects (file operations), this could cause duplicates.
   For initial implementation: re-execute from scratch. Future: checkpointing.

## What NOT to Change

1. C3 ApprovalManager, ToolApproval, ToolSafetyPolicy — untouched
2. ToolDecisionRunner approval flow — untouched
3. ExecutionBridge approval flow — untouched (only consume its APPROVAL_REQUIRED error)
4. Tool definitions — untouched
5. Existing execution pipeline — reused, not modified
6. Existing API endpoints — only add new ones

## Error Handling Decision Matrix

| Scenario | Action |
|---|---|
| No pending tasks | Sleep poll_interval, loop |
| Task claimed, execution succeeds | Mark COMPLETED |
| Task claimed, execution raises exception | Mark FAILED with error |
| ExecutionBridge returns APPROVAL_REQUIRED | Mark WAITING_APPROVAL, persist, return |
| Approval provided, check_approval succeeds | Resume execution from saved step |
| Approval provided, check_approval fails | Mark FAILED |
| Task cancelled during execution | Stop, mark CANCELLED |
| Worker stopping during execution | Finish current step, then stop |
| Recovery: RUNNING task re-executes and fails | Mark FAILED |
| Recovery: RUNNING task re-executes and succeeds | Mark COMPLETED |
| Recovery: WAITING_APPROVAL task | Leave as-is (awaiting approval) |

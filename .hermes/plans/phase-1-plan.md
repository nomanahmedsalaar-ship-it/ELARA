📁 1. INSPECT CURRENT REPOSITORY ARCHITECTURE

## Project Root: C:\ELARA

### Directory Structure
- src/elara/ — Main source code
  - agents/ — Agent runtime, orchestrator, signal bus
  - api/ — FastAPI server (server.py)
  - bootstrap/ — Bootstrap system
  - brain/ — Brain provider, tool loop, response normalizer
  - config/ — ElaraSettings
  - context/ — Context engine
  - core/ — ElaraCore (main orchestrator)
  - execution/ — Execution planning, service, bridge, plans
  - memory/ — Memory store, retriever, writer
  - personality/ — Personality module
  - providers/ — Provider router
  - security/ — Security module
  - state/ — State manager
  - tasks/ — NEW: Task Engine
  - tools/ — Tool system (C3 approval wiring)

### Key Existing Components (to reuse)

#### ElaraCore (src/elara/core/core.py)
- Main orchestrator — initializes tool_registry, tool_executor, execution_bridge,
  execution_planner, execution_service, execution_planning_service, tool_loop,
  state_manager, bootstrap_startup, logger

#### Execution Components (src/elara/execution/)
- ExecutionGoal, ExecutionPlan, ExecutionStep
- ExecutionPlanValidator, ExecutionService, ExecutionBridge
- ExecutionPlanningService — plans + executes goals
- BrainExecutionPlanner — plans via LLM brain

#### Tool Components (src/elara/tools/)
- ToolRegistry, ToolExecutor, ToolDecisionRunner, ToolDecisionService
- ToolCallingLoop, ToolCatalog, ToolProtocol
- C3: ApprovalManager, ToolApproval, ToolSafetyPolicy

#### API Server (src/elara/api/server.py)
- FastAPI app: /health, /status, /chat, /ws/live
- Uses ElaraCore via get_core() lru_cache
- Pydantic models for request/response

---

📁 2. IDENTIFY EXISTING ABSTRACTIONS TO REUSE

| Component | Reuse Strategy |
|---|---|
| ExecutionPlanningService | Reuse directly — task worker calls plan() then execute() |
| ExecutionService | Reuse directly — executes the plan |
| ExecutionBridge | Reuse for step execution — handles approval flow |
| ToolExecutor | Reuse for direct tool execution |
| ToolDecisionRunner | Reuse for tool decision execution with approval |
| ApprovalManager | Reuse for WAITING_APPROVAL → approval → resume flow |
| ToolCallingLoop | Reuse pattern for tool execution loop |
| ToolRegistry/ToolCatalog | Reuse for tool discovery and description |
| StateManager | Reuse pattern for state management |
| FastAPI app | Extend existing server.py with new endpoints |

**Do NOT duplicate:** Execution planning logic, Approval logic, Tool execution,
API patterns — extend existing server.py.

---

📁 3. REUSE EXISTING SERVICES

- ExecutionPlanningService — task worker calls plan() then execute()
- ExecutionService — executes the plan
- ExecutionBridge — step execution, handles approval flow
- ToolExecutor — direct tool execution
- ToolDecisionRunner — tool decision execution with approval
- ApprovalManager — WAITING_APPROVAL → approval → resume flow
- ToolCallingLoop — tool execution loop pattern
- ToolRegistry/ToolCatalog — tool discovery and description
- StateManager — state management pattern
- FastAPI app — extend existing server.py

---

📁 4. CORRECT INTEGRATION POINT WITH C3 APPROVALMANAGER

When a task executes a step that requires approval:

1. TaskWorker executes step via ExecutionBridge.execute(step)
2. ExecutionBridge detects controlled tool → creates ApprovalRequest
3. Returns APPROVAL_REQUIRED error
4. TaskWorker catches APPROVAL_REQUIRED, marks task WAITING_APPROVAL
5. Stores: task_id, step_index, approval_request_id, step_details
6. Persists task state to SQLite
7. Stops waiting for approval

When approval is provided via API:

1. POST /tasks/{id}/approval with {response: "YES"} or {response: "NO"}
2. API handler looks up task, gets approval_request_id from metadata
3. Calls approval_manager.check_approval(request_id, response)
4. If approved: returns ApprovalDecision with execution_decision=True
5. Calls execution_bridge.provide_approval(response) → ToolApproval
6. Resumes task execution from saved step
7. Task progresses to next step or completes

**Critical:** The ApprovalManager is owned by ToolDecisionRunner (in ElaraCore).
The ExecutionBridge also has an ApprovalManager (injected separately).
For task execution, use the ExecutionBridge's approval flow.
The bridge's provide_approval() calls check_approval() on its ApprovalManager.
The worker must use the SAME ApprovalManager instance as the rest of ELARA.

---

📁 5. FILES LIKELY TO CHANGE

### New Files (Phase 1-4)
- src/elara/tasks/__init__.py
- src/elara/tasks/models.py — Task dataclass, TaskStatus enum
- src/elara/tasks/repository.py — SQLite TaskStore, ScheduleStore, TriggerStore
- src/elara/tasks/service.py — TaskService (business logic)
- src/elara/tasks/scheduler.py — TaskScheduler (cron-based)
- src/elara/tasks/triggers.py — TriggerRegistry, TriggerEngine
- src/elara/tasks/worker.py — TaskWorker (background execution)

### Modified Files (Phase 5)
- src/elara/api/server.py — Add /tasks and /schedules endpoints

### New Test Files (Phase 6)
- tests/tasks/test_task_model.py
- tests/tasks/test_task_repository.py
- tests/tasks/test_task_service.py
- tests/tasks/test_task_scheduler.py
- tests/tasks/test_task_triggers.py
- tests/tasks/test_task_worker.py
- tests/tasks/test_task_api.py
- tests/tasks/test_task_security.py
- tests/tasks/test_task_recovery.py

### Possibly Modified
- src/elara/core/core.py — If task system needs initialization there
- src/elara/execution/bridge.py — If approval flow needs adjustment

---

📁 6. NEW TESTS REQUIRED

- test_task_model.py — Task creation, status transitions, timestamps
- test_task_repository.py — SQLite CRUD, parameterized queries, atomic claiming
- test_task_service.py — Business logic, status transitions
- test_task_scheduler.py — Schedule creation, cron parsing, due detection
- test_task_triggers.py — Registration, validation, cooldown, rate limiting, loop protection
- test_task_worker.py — Execution, approval pause/resume, error handling, cancellation
- test_task_api.py — CRUD endpoints, approval endpoint, authorization
- test_task_security.py — Unauthorized access, SQL injection, approval bypass, loop protection
- test_task_recovery.py — Crash recovery, restart recovery

**Total new tests: ~80-110 tests**

---

📁 7. SECURITY IMPLICATIONS

1. **SQL Injection**: All SQL must use parameterized queries
2. **Unauthorized task submission**: API must validate input
3. **Unauthorized cancellation**: Only task owner or admin can cancel
4. **Unauthorized approval**: Only task owner or admin can approve
5. **Approval bypass**: Must NOT allow API caller to directly execute controlled tools
6. **Task injection**: Validate task goals/templates
7. **Loop protection**: Prevent trigger→task→event→trigger loops
8. **Rate limiting**: Triggers must have cooldown and rate limiting

For single-user desktop app, main concerns:
- SQL injection prevention (parameterized queries)
- Input validation on all API endpoints
- Approval cannot be bypassed by manipulating task status
- Triggers cannot create infinite loops

---

📁 8. DEPENDENCIES / BLOCKERS

### Blockers: None — All dependencies are in place

### Dependencies
- SQLite3 (stdlib) — available
- FastAPI (already in project) — available
- Pydantic (already in project) — available
- C3 ApprovalManager (already implemented) — available

### Optional (not required)
- croniter — can implement simple cron parsing ourselves
- APScheduler — can implement simple polling scheduler

---

📁 9. WHAT WILL NOT BE CHANGED

1. C3 Approval/Security implementation — remains authoritative
2. Tool definitions — unchanged
3. Bootstrap behavior — unchanged
4. Agent runtime architecture — unchanged
5. API server core endpoints — /health, /status, /chat, /ws/live unchanged
6. Memory system internals — unchanged
7. Provider/LLM integration — unchanged
8. Existing tests — must continue to pass (847 passed, 2 skipped baseline)
9. ElaraCore initialization — unless task system needs initialization there
10. JARVIS terminology — not reintroduced

---

📁 10. PROPOSED IMPLEMENTATION PHASES

### Phase 1: Task Engine (Domain Model + Repository) — 2-3 hours
1. Create src/elara/tasks/__init__.py
2. Create src/elara/tasks/models.py — Task dataclass, TaskStatus enum, valid transitions
3. Create src/elara/tasks/repository.py — TaskStore with SQLite, CRUD, atomic claiming
4. Create src/elara/tasks/service.py — TaskService with status transition validation
5. Write tests: test_task_model.py, test_task_repository.py

**Acceptance:** Task CRUD works, SQLite persists, atomic claiming, parameterized SQL

### Phase 2: Task Scheduler — 2-3 hours
1. Create src/elara/tasks/scheduler.py — TaskScheduler with cron parsing, background thread
2. Add schedule persistence to repository.py
3. Write tests: test_task_scheduler.py

**Acceptance:** Schedule creation, no duplicates, invalid cron rejected, survives restart

### Phase 3: Event Triggers — 2-3 hours
1. Extend repository.py with trigger tables
2. Create src/elara/tasks/triggers.py — TriggerRegistry, TriggerEngine
3. Implement memory/health/file trigger types
4. Write tests: test_task_triggers.py

**Acceptance:** Triggers fire correctly, cooldown/rate-limit work, loop protection active

### Phase 4: Background Worker — 3-4 hours
1. Create src/elara/tasks/worker.py — TaskWorker with threading
2. Poll pending tasks, execute via ExecutionPlanningService → ExecutionService
3. Handle WAITING_APPROVAL with C3 ApprovalManager
4. Handle resume after approval, errors, cancellation, shutdown, recovery
5. Write tests: test_task_worker.py, test_task_recovery.py

**Acceptance:** Worker executes tasks, approval pause/resume works, crash recovery works

### Phase 5: API Endpoints — 2-3 hours
1. Extend src/elara/api/server.py with /tasks and /schedules endpoints
2. Add Pydantic models for request/response
3. Write tests: test_task_api.py

**Acceptance:** All endpoints functional, input validated, approval resumes tasks

### Phase 6: Security + Hardening — 2-3 hours
1. Write comprehensive security tests
2. Test: unauthorized access, SQL injection, approval bypass, loop protection, rate limiting
3. Run full test suite: pytest -q
4. Verify no regressions in existing 847 tests
5. Fix any failures

**Acceptance:** Security tests pass, no SQL injection, approval cannot be bypassed,
triggers cannot create infinite loops, rate limiting works, full suite green

---

📋 TOTAL ESTIMATED TIME: 13-18 hours

📋 Implementation Order
1. Phase 1 (Task Engine) — foundation
2. Phase 2 (Scheduler) — depends on Phase 1
3. Phase 3 (Triggers) — depends on Phase 1
4. Phase 4 (Worker) — depends on Phase 1, integrates with C3
5. Phase 5 (API) — depends on Phases 1-4
6. Phase 6 (Security) — depends on all previous phases

📋 Risk Areas
- Approval integration: Most complex — must ensure C3 flow works for background tasks
- Crash recovery: Must handle all edge cases
- Loop protection: Must be robust against creative loop scenarios
- Concurrency: Single worker simplifies, but approval pause/resume must be thread-safe

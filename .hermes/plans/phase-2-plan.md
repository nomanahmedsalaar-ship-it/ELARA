📁 PHASE 2 — TASK SCHEDULER

## Objective
Implement a cron-based task scheduler that periodically creates tasks from
scheduled templates.

## Architecture Decisions (LOCKED)
1. Threading-based background scheduler (single thread)
2. SQLite persistence for schedules
3. Simple cron parsing (no external dependencies)
4. No duplicate execution for same occurrence
5. Disabled schedules never execute
6. Invalid cron expressions rejected
7. Scheduler creates normal persistent tasks (not direct tool execution)
8. Scheduled execution survives restart

## Files to Create/Modify
- src/elara/tasks/scheduler.py (NEW)
- src/elara/tasks/repository.py (MODIFY — add schedules table)
- tests/tasks/test_task_scheduler.py (NEW)

## Implementation Steps

### Step 1: Add schedules table to repository.py
- schedules table: id, task_template, cron_expression, enabled,
  created_at, updated_at, last_run_at, next_run_at
- CRUD operations for schedules
- Parameterized SQL throughout

### Step 2: Simple cron parser (no external deps)
- Parse 5-field cron: minute hour dom month dow
- Support: * (any), N (specific), N-M (range), N,M (list), N/M (step)
- Validate: reject invalid expressions
- Compute next N run times from a given datetime

### Step 3: TaskScheduler class
- inject: task_store, execution_planning_service
- background_thread: polling loop
- poll_interval: configurable (default 60s)
- check_due_schedules(): query schedules where next_run_at <= now
- for each due schedule:
  * parse cron, compute next_run_at
  * create task from task_template
  * update schedule.last_run_at + next_run_at
  * mark schedule as executed for this occurrence (no duplicates)
- disabled schedules: skip
- error handling: log but don't crash scheduler

### Step 4: No-duplicate enforcement
- store scheduled_occurrence_log table
- before creating task, check if (schedule_id, occurrence_time) already logged
- if logged: skip (already executed)
- if not logged: create task, log occurrence

### Step 5: Start/stop lifecycle
- start(): start background thread
- stop(): stop thread, cleanup
- is_running: threading.Event

## Tests Required
- test_schedule_crud: create, get, list, update, delete schedules
- test_cron_parser: valid expressions, invalid expressions, edge cases
- test_next_run_computation: various cron patterns
- test_scheduler_start_stop: lifecycle
- test_scheduler_creates_task: when schedule is due
- test_scheduler_no_duplicate: same occurrence not executed twice
- test_disabled_schedule: doesn't execute when disabled
- test_invalid_cron: rejected at creation
- test_scheduler_survives_restart: persistent state

## Integration Point
- TaskScheduler creates tasks via task_service.create_task()
- Tasks are normal Task objects, executed by TaskWorker (Phase 4)
- Scheduler does NOT directly execute tools

## Security Considerations
- task_template is user-provided text — validate it's a valid task goal
- cron_expression must be validated before storage
- No SQL injection via parameterized queries
- Scheduler cannot bypass approval (creates normal tasks)

## What NOT to Change
- Existing execution pipeline (ExecutionPlanningService, ExecutionService)
- Existing tool definitions
- Existing C3 approval flow
- Existing API endpoints

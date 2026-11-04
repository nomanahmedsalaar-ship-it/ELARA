📁 PHASE 5 — API ENDPOINTS

## Objective
Add REST API endpoints for task management, schedule management, and approval
handling to the existing FastAPI server.

## Architecture Decisions (LOCKED)
1. Extend existing src/elara/api/server.py — do NOT create new server
2. Follow existing API conventions: Pydantic models, JSON responses, proper status codes
3. Use dependency injection via get_core() pattern (already established)
4. No authentication initially (single-user desktop app) — but validate all input
5. Approval endpoint uses existing C3 ApprovalManager flow — NO bypass

## Files to Modify
- src/elara/api/server.py (MODIFY — add endpoints)
- src/elara/api/__init__.py (possibly — if new imports needed)
- tests/tasks/test_task_api.py (NEW)

## Existing API Patterns to Follow

### Current Endpoints (from server.py)
- POST /chat — chat endpoint with ChatRequest/ChatResponse
- GET /health — health check
- GET /status — server status
- GET /ws/live — SSE endpoint

### Pydantic Model Pattern
```python
class ChatRequest(BaseModel):
    message: str
    model: str | None = None
    ...

class ChatResponse(BaseModel):
    reply: str
    model: str
    ...
```

### Error Response Pattern
```python
@app.exception_handler(HTTPException)
async def http_exception_handler(request, exc):
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": exc.detail}
    )
```

## New Endpoints to Add

### Task Endpoints

#### POST /tasks
Create a new task.

Request body:
```json
{
  "goal": "string (required, non-empty)",
  "priority": "LOW|MEDIUM|HIGH (optional, default MEDIUM)",
  "metadata": {} // optional dict
}
```

Response (201 Created):
```json
{
  "id": "uuid-string",
  "goal": "string",
  "status": "PENDING",
  "priority": "MEDIUM",
  "created_at": "ISO8601",
  "updated_at": "ISO8601",
  "started_at": null,
  "completed_at": null,
  "result": null,
  "error": null,
  "metadata": {}
}
```

Error responses:
- 400: goal is empty or missing
- 400: invalid priority value
- 409: task with same goal already exists (optional — TBD)

#### GET /tasks
List tasks with optional filters.

Query parameters:
- status: filter by status (optional)
- priority: filter by priority (optional)
- limit: max results (optional, default 50, max 100)
- offset: pagination offset (optional, default 0)

Response (200 OK):
```json
{
  "tasks": [...],
  "total": 123,
  "limit": 50,
  "offset": 0
}
```

#### GET /tasks/{id}
Get a single task by ID.

Response (200 OK): single task object
Error: 404 if not found

#### DELETE /tasks/{id}
Cancel a pending/running task.

Response (200 OK):
```json
{
  "id": "uuid",
  "status": "CANCELLED",
  "message": "Task cancelled"
}
```

Error responses:
- 404: task not found
- 409: task already completed/failed/cancelled (cannot cancel)

#### POST /tasks/{id}/approval
Provide approval for a WAITING_APPROVAL task.

Request body:
```json
{
  "response": "YES|NO (required)"
}
```

Response (200 OK):
```json
{
  "id": "uuid",
  "status": "RUNNING|FAILED",
  "message": "Task resumed" | "Approval denied"
}
```

Error responses:
- 404: task not found
- 409: task not in WAITING_APPROVAL status
- 400: invalid response value

### Schedule Endpoints

#### POST /schedules
Create a new schedule.

Request body:
```json
{
  "id": "string (required, unique)",
  "task_template": "string (required, non-empty)",
  "cron_expression": "string (required, valid cron)",
  "enabled": "bool (optional, default true)"
}
```

Response (201 Created): schedule object
Error: 400 if invalid cron, 409 if id exists

#### GET /schedules
List all schedules.

Response (200 OK):
```json
{
  "schedules": [...]
}
```

#### GET /schedules/{id}
Get a single schedule.

Response (200 OK): schedule object
Error: 404 if not found

#### DELETE /schedules/{id}
Delete a schedule.

Response (200 OK): {"message": "Schedule deleted"}
Error: 404 if not found

#### PATCH /schedules/{id}
Update a schedule (enable/disable, update cron/template).

Request body (partial):
```json
{
  "task_template": "string (optional)",
  "cron_expression": "string (optional)",
  "enabled": "bool (optional)"
}
```

Response (200 OK): updated schedule object
Error: 404 if not found, 400 if invalid cron

## Dependency Injection Pattern

The existing server.py uses:
```python
@lru_cache()
def get_core() -> ElaraCore:
    return _get_or_create_core()
```

For task endpoints, we need access to:
- task_store: TaskStore (SQLite)
- task_service: TaskService
- scheduler: TaskScheduler (for schedules CRUD)
- trigger_registry: TriggerRegistry (optional, for trigger management)

Options:
1. Add task_engine to ElaraCore (initialize in __init__)
2. Create separate dependency functions (get_task_store, get_task_service, etc.)
3. Use a TaskEngine facade that wraps all components

Recommendation: Option 3 — create a TaskEngine class that encapsulates
task_store, task_service, scheduler, triggers. Initialize it alongside ElaraCore.
Add a get_task_engine() dependency.

## Implementation Steps

### Step 1: Create TaskEngine facade (optional but recommended)
- Wraps task_store, task_service, scheduler, trigger_registry
- Provides unified interface for API layer
- Initialized in ElaraCore.__init__ or separately

### Step 2: Add Pydantic models to server.py
- TaskCreateRequest, TaskListResponse, TaskResponse
- ScheduleCreateRequest, ScheduleUpdateRequest, ScheduleResponse
- ApprovalRequest, ApprovalResponse
- Error models if needed

### Step 3: Add task endpoints
- POST /tasks
- GET /tasks
- GET /tasks/{id}
- DELETE /tasks/{id}
- POST /tasks/{id}/approval

### Step 4: Add schedule endpoints
- POST /schedules
- GET /schedules
- GET /schedules/{id}
- DELETE /schedules/{id}
- PATCH /schedules/{id}

### Step 5: Input validation
- goal: required, non-empty string, max length (e.g., 5000 chars)
- priority: must be valid TaskPriority value
- metadata: optional, must be dict if provided
- cron_expression: must be valid (use scheduler's parser to validate)
- task_template: required, non-empty
- response: must be "YES" or "NO"

### Step 6: Error handling
- Use FastAPI's HTTPException for 400/404/409
- Consistent error response format: {"error": "message"}
- Log errors appropriately

## Tests Required (test_task_api.py)

### Task Endpoints
- test_create_task: valid request → 201 with task object
- test_create_task_missing_goal: 400 error
- test_create_task_empty_goal: 400 error
- test_create_task_invalid_priority: 400 error
- test_create_task_with_metadata: metadata stored correctly
- test_list_tasks_empty: returns empty list
- test_list_tasks_after_create: returns created task
- test_list_tasks_filter_status: filters by status
- test_list_tasks_filter_priority: filters by priority
- test_list_tasks_limit: respects limit parameter
- test_get_task_found: returns task
- test_get_task_not_found: 404
- test_cancel_task_pending: marks CANCELLED
- test_cancel_task_not_found: 404
- test_cancel_task_completed: 409 (cannot cancel)
- test_approval_resume_task: WAITING_APPROVAL → RUNNING → COMPLETED
- test_approval_task_not_waiting: 409 error
- test_approval_invalid_response: 400 error

### Schedule Endpoints
- test_create_schedule: valid request → 201
- test_create_schedule_invalid_cron: 400
- test_create_schedule_duplicate_id: 409
- test_list_schedules: returns schedules
- test_get_schedule_found: returns schedule
- test_get_schedule_not_found: 404
- test_delete_schedule: deletes schedule
- test_delete_schedule_not_found: 404
- test_update_schedule: updates fields

## Security Considerations

1. **Input validation**: All inputs validated before processing
2. **No authorization bypass**: Approval endpoint uses real ApprovalManager
3. **No task injection**: Task goals are strings, not executable code
4. **Rate limiting**: Consider adding rate limits on task creation (future)
5. **SQL injection**: All database queries use parameterized SQL (already done)
6. **IDOR**: Task IDs are UUIDs, not sequential — hard to enumerate

For initial single-user implementation, these are acceptable. Future multi-user:
- Add authentication
- Add task ownership
- Add per-user task isolation

## What NOT to Change

1. Existing endpoints (/health, /status, /chat, /ws/live) — untouched
2. Existing Pydantic models — only add new ones
3. ElaraCore interface — only add task_engine if needed
4. Error handling patterns — follow existing patterns

## CORS Note

The existing server may or may not have CORS configured. For desktop app
with local API, CORS is not critical. But if the API is accessed from a
web frontend, add CORS middleware.

For now: no CORS changes unless needed.

"""Task API — REST endpoints for task management."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import FastAPI, HTTPException, Query, status, Request
from pydantic import BaseModel, Field

from elara.tasks import (
    Task,
    TaskPriority,
    TaskStatus,
    create_task,
    get_task,
    list_tasks,
    cancel_task,
    resume_task,
    get_pending_tasks,
    get_recoverable_tasks,
    update_task,
)
from elara.tasks.repository import TaskStore
from elara.tasks.service import _TaskNotFoundError, _InvalidTransitionError, fail_task

from elara.api.auth_routes import rate_limit, has_permission, _decode_access_token, get_current_user, JWTError

# â”€â”€ Pydantic Models â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

class TaskCreateRequest(BaseModel):
    goal: str = Field(min_length=1, max_length=10000)
    priority: TaskPriority = Field(default=TaskPriority.MEDIUM)
    metadata: dict[str, Any] | None = Field(default=None)


class TaskUpdateRequest(BaseModel):
    goal: str | None = Field(default=None, max_length=10000)
    priority: TaskPriority | None = None
    metadata: dict[str, Any] | None = None


class TaskResponse(BaseModel):
    id: str
    goal: str
    status: TaskStatus
    priority: TaskPriority
    created_at: str
    updated_at: str
    started_at: str | None
    completed_at: str | None
    result: str | None
    error: str | None
    metadata: dict[str, Any]


class TaskListResponse(BaseModel):
    tasks: list[TaskResponse]
    total: int
    page: int = 1
    page_size: int = 50


class ScheduleCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    cron: str = Field(min_length=1, max_length=500)
    task_goal: str = Field(min_length=1, max_length=10000)
    enabled: bool = Field(default=True)
    proactive: bool = Field(default=False)
    chat_id: str | None = Field(default=None, max_length=100)


class ScheduleUpdateRequest(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    cron: str | None = Field(default=None, max_length=500)
    task_goal: str | None = Field(default=None, max_length=10000)
    enabled: bool | None = None
    proactive: bool | None = None
    chat_id: str | None = Field(default=None, max_length=100)


class TaskTemplateResponse(BaseModel):
    id: str
    name: str
    goal_template: str
    priority: str
    created_at: str


class TaskTemplateCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    goal_template: str = Field(min_length=1, max_length=10000)
    priority: str = Field(default="medium", pattern="^(low|medium|high)$")


class TaskDependencyResponse(BaseModel):
    task_id: str
    depends_on: list[str] | None = None


# ---------------------------------------------------------------------------
# In-memory task templates (replace with TaskStore in prod)
# ---------------------------------------------------------------------------

_task_templates: dict[str, dict[str, Any]] = {}


def _generate_template_id(name: str) -> str:
    import hashlib, re
    safe = re.sub(r"[^a-zA-Z0-9_-]", "_", name.strip())[:60]
    return f"tmpl_{safe}_{hashlib.sha256(name.encode()).hexdigest()[:8]}"


class ScheduleResponse(BaseModel):
    id: str
    name: str
    cron: str
    task_goal: str
    enabled: bool
    proactive: bool = False
    chat_id: str | None = None
    last_run_at: str | None
    next_run_at: str | None
    created_at: str
    updated_at: str


class ApprovalRequest(BaseModel):
    response: str = Field(min_length=1, max_length=100)
    session_id: str | None = Field(default=None, description="Session ID for approval")
    user_id: str | None = Field(default=None, description="User ID (email) for approval")


class ApprovalResponse(BaseModel):
    task_id: str
    status: TaskStatus
    message: str


class ErrorResponse(BaseModel):
    error: str
    detail: str | None = None


# â”€â”€ Priority conversion helpers â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
# TaskPriority is a StrEnum ("low"/"medium"/"high").
# The service/repository layer uses int (0/1/2).
# These helpers bridge the two representations at the API boundary.


def priority_to_int(p: TaskPriority) -> int:
    """Convert a TaskPriority StrEnum to the int used by the service layer."""
    return {"low": 0, "medium": 1, "high": 2}.get(p.value, 0)


def int_to_priority(v: int) -> TaskPriority:
    """Convert an int (0/1/2) to the corresponding TaskPriority StrEnum."""
    return TaskPriority("low") if v == 0 else TaskPriority("medium") if v == 1 else TaskPriority("high")


# â”€â”€ Route Registration â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€


def register_routes(app: FastAPI, get_store: callable, get_worker: callable | None = None) -> None:
    """Register all task-related routes on the given FastAPI app.

    Args:
        app: The FastAPI application instance.
        get_store: A callable that returns the TaskStore instance.
        get_worker: Optional callable that returns the TaskWorker instance.
    """

    # â”€â”€ Health (registered FIRST to avoid being captured by /tasks/{task_id})
    @app.get("/tasks/health")
    def task_health(user_request: Request) -> dict[str, Any]:
        """Get task health counts scoped to the authenticated account."""
        store = get_store()
        owner_id = str(get_current_user(user_request)["sub"])
        return {
            "status": "ok",
            "pending_tasks": store.count_for_owner(owner_id, TaskStatus.PENDING),
            "recoverable_tasks": store.count_recoverable_for_owner(owner_id),
        }

    # â”€â”€ Task Endpoints â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    @app.post("/tasks", response_model=TaskResponse, status_code=status.HTTP_201_CREATED)
    def create_new_task(request: TaskCreateRequest, user_request: Request) -> TaskResponse:
        """Create a task owned by the authenticated account."""
        store = get_store()
        owner_id = str(get_current_user(user_request)["sub"])
        try:
            metadata = dict(request.metadata or {})
            metadata.pop("owner_id", None)
            task = create_task(
                store,
                goal=request.goal.strip(),
                priority=priority_to_int(request.priority),
                metadata=metadata,
                owner_id=owner_id,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return _task_to_response(task)

    @app.get("/tasks", response_model=TaskListResponse)
    def list_tasks_endpoint(
        user_request: Request,
        status_filter: TaskStatus | None = Query(default=None, alias="status"),
        priority: TaskPriority | None = Query(default=None),
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=50, ge=1, le=200),
    ) -> TaskListResponse:
        """List only tasks owned by the authenticated account."""
        store = get_store()
        owner_id = str(get_current_user(user_request)["sub"])
        tasks = store.list_for_owner(
            owner_id=owner_id,
            status=status_filter,
            priority_min=0 if priority is None else priority_to_int(priority),
            priority_max=2 if priority is None else priority_to_int(priority),
            limit=page_size,
            offset=(page - 1) * page_size,
        )
        total = store.count_for_owner(
            owner_id,
            status_filter,
            priority_min=0 if priority is None else priority_to_int(priority),
            priority_max=2 if priority is None else priority_to_int(priority),
        )
        return TaskListResponse(
            tasks=[_task_to_response(t) for t in tasks],
            total=total,
            page=page,
            page_size=page_size,
        )

    @app.get("/tasks/{task_id}", response_model=TaskResponse)
    def get_task_endpoint(task_id: str, user_request: Request) -> TaskResponse:
        """Get a task only when it belongs to the authenticated account."""
        store = get_store()
        owner_id = str(get_current_user(user_request)["sub"])
        task = store.get_for_owner(task_id, owner_id)
        if task is None:
            raise HTTPException(status_code=404, detail="Task not found")
        return _task_to_response(task)

    @app.delete("/tasks/{task_id}", response_model=dict[str, Any])
    def cancel_task_endpoint(task_id: str, user_request: Request) -> dict[str, Any]:
        """Cancel only a task owned by the authenticated account."""
        store = get_store()
        owner_id = str(get_current_user(user_request)["sub"])
        if store.get_for_owner(task_id, owner_id) is None:
            raise HTTPException(status_code=404, detail="Task not found")
        try:
            task = cancel_task(store, task_id)
        except _InvalidTransitionError:
            raise HTTPException(
                status_code=409,
                detail="Task cannot be cancelled in its current state",
            ) from None
        except _TaskNotFoundError:
            raise HTTPException(status_code=404, detail="Task not found") from None
        if task is None:
            raise HTTPException(status_code=404, detail="Task not found")
        return {"id": task.id, "status": task.status, "message": "Task cancelled"}

    @app.post("/tasks/{task_id}/approval", response_model=ApprovalResponse)
    @rate_limit()
    def approve_task_endpoint(
        task_id: str,
        request: ApprovalRequest,
        user_request: Request,
    ) -> ApprovalResponse:
        """Provide approval for a WAITING_APPROVAL task and resume it.

        Validates that the request carries a valid session_id and user_id,
        and that the session belongs to the user (claims in the JWT). Requires
        at least ``editor`` role on the JWT.

        The endpoint enforces:
        - session_id + user_id must both be supplied (if either is missing,
          400 is raised).
        - The session_id must correspond to a real session owned by user_id
          (i.e. the JWT's sub claim must equal user_id).
        - The JWT role must have at least the ``editor`` role.
        - A sliding-window rate limit is applied per-IP and per-session.
        """
        store = get_store()

        # --- 1. Validate session_id + user_id (approval validation) ----------
        if request.session_id is None or request.user_id is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Approval requires both session_id and user_id (user_id = account email).",
            )

        # --- 2. Validate the JWT session matches user_id -----------------------
        # get_current_user accepts both the browser HttpOnly cookie and API
        # bearer tokens, and validates token revocation/account status.
        claims = get_current_user(user_request)
        session_user_id = claims.get("sub")
        if session_user_id != request.user_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    f"Session user_id mismatch: token subject '{session_user_id}' "
                    f"does not match request user_id '{request.user_id}'"
                ),
            )

        # --- 3. Check role -----------------------------------------------------
        role = claims.get("role")
        if not has_permission(role, "editor"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Editor role required to approve tasks",
            )

        # --- 4. Validate task state -------------------------------------------
        task = store.get_for_owner(task_id, str(session_user_id))
        if task is None:
            raise HTTPException(status_code=404, detail="Task not found")

        if task.status != TaskStatus.WAITING_APPROVAL:
            raise HTTPException(
                status_code=409,
                detail="Task is not waiting for approval",
            )

        resp = request.response.strip().lower()
        if resp not in ("yes", "no", "approved", "denied"):
            raise HTTPException(
                status_code=400,
                detail="Approval response must be 'yes' or 'no'",
            )

        approved = resp in ("yes", "approved")

        if approved:
            # Positive task approvals must use the signed Guardian protocol.
            # This endpoint only receives plain text and cannot verify an
            # enrolled approver signature bound to the exact action.
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=(
                    "Signed Guardian approval is not configured. "
                    "The task remains waiting for approval."
                ),
            )

        if not approved:
            try:
                worker = None
                if get_worker is not None:
                    try:
                        worker = get_worker()
                    except RuntimeError:
                        worker = None
                if worker is not None and task.metadata.get("current_step_id"):
                    worker.resume_approved_task(task_id, resp)
                else:
                    cancel_task(store, task_id)
            except _InvalidTransitionError:
                raise HTTPException(
                    status_code=409,
                    detail="Cannot cancel task in its current state",
                ) from None

            updated = get_task(store, task_id)
            return ApprovalResponse(
                task_id=task_id,
                status=updated.status,
                message="Approval denied. Task cancelled.",
            )
        try:
            worker = None
            if get_worker is not None:
                try:
                    worker = get_worker()
                except RuntimeError:
                    worker = None
            if worker is not None and task.metadata.get("current_step_id"):
                worker.resume_approved_task(task_id, resp)
            else:
                resume_task(store, task_id)
            updated = get_task(store, task_id)
            return ApprovalResponse(
                task_id=task_id,
                status=updated.status,
                message="Approval granted. Task resumed.",
            )
        except _InvalidTransitionError:
            raise HTTPException(
                status_code=409,
                detail="Cannot resume task in its current state",
            ) from None

    # â”€â”€ Schedule Endpoints â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    @app.post("/schedules", response_model=ScheduleResponse, status_code=status.HTTP_201_CREATED)
    def create_schedule_endpoint(request: ScheduleCreateRequest, user_request: Request) -> ScheduleResponse:
        """Create a schedule owned by the authenticated account."""
        store = get_store()
        owner_id = str(get_current_user(user_request)["sub"])
        try:
            schedule_id = _generate_schedule_id(request.name, owner_id)
            store.create_schedule(
                schedule_id=schedule_id,
                name=request.name,
                task_template=request.task_goal.strip(),
                cron_expression=request.cron.strip(),
                proactive=request.proactive,
                chat_id=request.chat_id,
                owner_id=owner_id,
            )
            sched = store.get_schedule(schedule_id)
            if sched is None:
                raise RuntimeError("Failed to create schedule")
            return _schedule_to_response(sched)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/schedules", response_model=list[ScheduleResponse])
    def list_schedules_endpoint(
        user_request: Request, enabled_only: bool = Query(default=True)
    ) -> list[ScheduleResponse]:
        """List schedules owned by the authenticated account."""
        store = get_store()
        owner_id = str(get_current_user(user_request)["sub"])
        schedules = store.list_schedules_for_owner(owner_id, enabled_only=enabled_only)
        return [_schedule_to_response(s) for s in schedules]

    @app.get("/schedules/{schedule_id}", response_model=ScheduleResponse)
    def get_schedule_endpoint(schedule_id: str, user_request: Request) -> ScheduleResponse:
        """Get a schedule only when owned by the authenticated account."""
        store = get_store()
        owner_id = str(get_current_user(user_request)["sub"])
        sched = store.get_schedule_for_owner(schedule_id, owner_id)
        if sched is None:
            raise HTTPException(status_code=404, detail="Schedule not found")
        return _schedule_to_response(sched)

    @app.delete("/schedules/{schedule_id}", response_model=dict[str, Any])
    def delete_schedule_endpoint(schedule_id: str, user_request: Request) -> dict[str, Any]:
        """Delete only a schedule owned by the authenticated account."""
        store = get_store()
        owner_id = str(get_current_user(user_request)["sub"])
        deleted = store.delete_schedule_for_owner(schedule_id, owner_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Schedule not found")
        return {"id": schedule_id, "message": "Schedule deleted"}

    @app.patch("/schedules/{schedule_id}", response_model=ScheduleResponse)
    def update_schedule_endpoint(
        schedule_id: str,
        request: ScheduleUpdateRequest,
        user_request: Request,
    ) -> ScheduleResponse:
        """Update only a schedule owned by the authenticated account."""
        store = get_store()
        owner_id = str(get_current_user(user_request)["sub"])
        sched = store.update_schedule_for_owner(
            schedule_id=schedule_id,
            owner_id=owner_id,
            name=request.name,
            task_template=request.task_goal.strip() if request.task_goal else None,
            cron_expression=request.cron.strip() if request.cron else None,
            enabled=request.enabled,
            proactive=request.proactive,
            chat_id=request.chat_id,
        )
        if sched is None:
            raise HTTPException(status_code=404, detail="Schedule not found")
        return _schedule_to_response(sched)

    # â”€â”€ Task Template Endpoints â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    @app.post("/v1/tasks/templates", response_model=TaskTemplateResponse, status_code=status.HTTP_201_CREATED)
    def create_task_template(
        request: TaskTemplateCreateRequest, user_request: Request
    ) -> TaskTemplateResponse:
        """Create a reusable template owned by the authenticated account."""
        owner_id = str(get_current_user(user_request)["sub"])
        tpl_id = _generate_template_id(request.name)
        key = f"{owner_id}:{tpl_id}"
        _task_templates[key] = {
            "id": tpl_id,
            "owner_id": owner_id,
            "name": request.name,
            "goal_template": request.goal_template,
            "priority": request.priority,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        return TaskTemplateResponse(**{
            key: value for key, value in _task_templates[key].items()
            if key != "owner_id"
        })

    @app.get("/v1/tasks/templates", response_model=list[TaskTemplateResponse])
    def list_task_templates(user_request: Request) -> list[TaskTemplateResponse]:
        """Return templates owned by the authenticated account only."""
        owner_id = str(get_current_user(user_request)["sub"])
        return [
            TaskTemplateResponse(**{
                key: value for key, value in template.items()
                if key != "owner_id"
            })
            for template in _task_templates.values()
            if template.get("owner_id") == owner_id
        ]

    @app.post("/v1/tasks/{task_id}/dependencies", response_model=TaskDependencyResponse, status_code=status.HTTP_201_CREATED)
    def set_task_dependencies(task_id: str, depends_on: list[str], user_request: Request) -> TaskDependencyResponse:
        """Set dependencies for a task."""
        store = get_store()
        owner_id = str(get_current_user(user_request)["sub"])
        task = store.get_for_owner(task_id, owner_id)
        if task is None:
            raise HTTPException(status_code=404, detail="Task not found")
        # Validate all dependency IDs exist
        for dep_id in depends_on:
            dep = store.get_for_owner(dep_id, owner_id)
            if dep is None:
                raise HTTPException(
                    status_code=400, detail=f"Dependency task not found: {dep_id}"
                )
        # Store in metadata (Task model allows attribute assignment)
        meta = dict(task.metadata or {})
        meta["depends_on"] = depends_on
        task.metadata = meta
        update_task(store, task)
        return TaskDependencyResponse(task_id=task_id, depends_on=depends_on)

    @app.get("/v1/tasks/{task_id}/dependencies", response_model=TaskDependencyResponse)
    def get_task_dependencies(task_id: str, user_request: Request) -> TaskDependencyResponse:
        """Return dependencies for an owned task only."""
        store = get_store()
        owner_id = str(get_current_user(user_request)["sub"])
        task = store.get_for_owner(task_id, owner_id)
        if task is None:
            raise HTTPException(status_code=404, detail="Task not found")
        meta = task.metadata or {}
        return TaskDependencyResponse(task_id=task_id, depends_on=meta.get("depends_on"))


# â”€â”€ Helpers â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€


def _task_to_response(task: Task) -> TaskResponse:
    return TaskResponse(
        id=task.id,
        goal=task.goal,
        status=task.status,
        priority=int_to_priority(task.priority),
        created_at=_fmt_iso(task.created_at),
        updated_at=_fmt_iso(task.updated_at),
        started_at=_fmt_iso(task.started_at),
        completed_at=_fmt_iso(task.completed_at),
        result=task.result,
        error=task.error,
        metadata=task.metadata,
    )


def _schedule_to_response(sched: dict[str, Any]) -> ScheduleResponse:
    return ScheduleResponse(
        id=sched["id"],
        name=sched.get("name", sched["id"]),
        cron=sched["cron_expression"],
        task_goal=sched["task_template"],
        enabled=sched["enabled"],
        proactive=sched.get("proactive", False),
        chat_id=sched.get("chat_id"),
        last_run_at=_fmt_iso(sched.get("last_run_at")),
        next_run_at=_fmt_iso(sched.get("next_run_at")),
        created_at=_fmt_iso(sched["created_at"]),
        updated_at=_fmt_iso(sched["updated_at"]),
    )


def _fmt_iso(dt: Any) -> str | None:
    if dt is None:
        return None
    if isinstance(dt, str):
        return dt
    return dt.isoformat()


def _generate_schedule_id(name: str, owner_id: str | None = None) -> str:
    import hashlib
    import re
    safe = re.sub(r"[^a-zA-Z0-9_-]", "_", name.strip())
    short = safe[:60]
    identity = f"{owner_id or 'system'}:{name}"
    hash_suffix = hashlib.sha256(identity.encode()).hexdigest()[:8]
    return f"sched_{short}_{hash_suffix}"

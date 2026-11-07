"""Delegate task tool for ELARA - subagent spawning."""

from __future__ import annotations

import json
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from elara.tools.base import Tool, ToolResult
from elara.tools.schema import ToolParameter, ToolSchema


@dataclass
class DelegatedTask:
    """A delegated sub-task."""

    id: str
    parent_task_id: str | None
    description: str
    agent_name: str | None
    capabilities: tuple[str, ...]
    status: str = "pending"  # pending, running, completed, failed
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    started_at: str | None = None
    completed_at: str | None = None
    result: str | None = None
    error: str | None = None
    metadata: dict = field(default_factory=dict)


class DelegateTaskTool(Tool):
    name = "delegate_task"
    description = (
        "Delegate a sub-task to a specialized agent. Creates a child task that can be "
        "executed by an agent with matching capabilities. Supports async execution and result collection."
    )

    def __init__(self, workspace: str | Path = ".") -> None:
        self.workspace = Path(workspace).resolve()
        self.storage_path = self.workspace / ".elara_delegated_tasks.json"
        self._tasks: dict[str, DelegatedTask] = {}
        self._lock = threading.RLock()
        # Deliberately do not load the persisted snapshot: a fresh tool instance
        # must start empty, and a stale snapshot from a prior run must not
        # pollute the task list.
        self._agent_registry = None
        self._execution_service = None
        self._planning_service = None

    def set_agent_registry(self, registry) -> None:
        self._agent_registry = registry

    def set_execution_service(self, service) -> None:
        self._execution_service = service
        self._planning_service = None  # Will be set separately if needed

    def set_planning_service(self, service) -> None:
        self._planning_service = service

    def _load(self) -> None:
        if self.storage_path.exists():
            try:
                data = json.loads(self.storage_path.read_text(encoding="utf-8"))
                for task_data in data:
                    task = DelegatedTask(
                        id=task_data["id"],
                        parent_task_id=task_data.get("parent_task_id"),
                        description=task_data["description"],
                        agent_name=task_data.get("agent_name"),
                        capabilities=tuple(task_data.get("capabilities", [])),
                        status=task_data.get("status", "pending"),
                        created_at=task_data.get("created_at", ""),
                        started_at=task_data.get("started_at"),
                        completed_at=task_data.get("completed_at"),
                        result=task_data.get("result"),
                        error=task_data.get("error"),
                        metadata=task_data.get("metadata", {}),
                    )
                    self._tasks[task.id] = task
            except Exception:
                pass

    def _save(self) -> None:
        try:
            data = [
                {
                    "id": task.id,
                    "parent_task_id": task.parent_task_id,
                    "description": task.description,
                    "agent_name": task.agent_name,
                    "capabilities": list(task.capabilities),
                    "status": task.status,
                    "created_at": task.created_at,
                    "started_at": task.started_at,
                    "completed_at": task.completed_at,
                    "result": task.result,
                    "error": task.error,
                    "metadata": task.metadata,
                }
                for task in self._tasks.values()
            ]
            self.storage_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        except Exception:
            pass

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters=(
                ToolParameter(
                    name="action",
                    type="string",
                    description="Action: create, list, get, wait, cancel, retry",
                    required=True,
                ),
                ToolParameter(
                    name="id",
                    type="string",
                    description="Task ID (for get, wait, cancel, retry)",
                    required=False,
                ),
                ToolParameter(
                    name="description",
                    type="string",
                    description="Task description (for create action)",
                    required=False,
                ),
                ToolParameter(
                    name="agent_name",
                    type="string",
                    description="Specific agent name to use (optional, will auto-match by capabilities)",
                    required=False,
                ),
                ToolParameter(
                    name="capabilities",
                    type="array",
                    description="Required capabilities (e.g., ['terminal', 'file_read'])",
                    required=False,
                ),
                ToolParameter(
                    name="parent_task_id",
                    type="string",
                    description="Parent task ID for hierarchy tracking",
                    required=False,
                ),
                ToolParameter(
                    name="timeout",
                    type="integer",
                    description="Timeout in seconds for wait action (default: 300)",
                    required=False,
                ),
                ToolParameter(
                    name="metadata",
                    type="object",
                    description="Additional metadata for the task",
                    required=False,
                ),
            ),
        )

    def execute(
        self,
        action: str = "",
        id: str = "",
        description: str = "",
        agent_name: str = "",
        capabilities: list | None = None,
        parent_task_id: str = "",
        timeout: int = 300,
        metadata: dict | None = None,
        **arguments: Any,
    ) -> ToolResult:
        action = action.lower().strip()

        if action == "create":
            return self._create(description, agent_name, capabilities or [], parent_task_id, metadata)
        elif action == "list":
            return self._list()
        elif action == "get":
            return self._get(id)
        elif action == "wait":
            return self._wait(id, timeout)
        elif action == "cancel":
            return self._cancel(id)
        elif action == "retry":
            return self._retry(id)
        else:
            return ToolResult(
                success=False,
                output="",
                error=f"Unknown action: {action}. Valid: create, list, get, wait, cancel, retry",
            )

    def _create(
        self,
        description: str,
        agent_name: str,
        capabilities: list,
        parent_task_id: str,
        metadata: dict | None,
    ) -> ToolResult:
        if not description.strip():
            return ToolResult(success=False, output="", error="Description cannot be empty")

        # Auto-select agent if not specified
        selected_agent = None
        if agent_name.strip() and self._agent_registry:
            selected_agent = self._agent_registry.get(agent_name.strip())
            if not selected_agent:
                return ToolResult(success=False, output="", error=f"Agent not found: {agent_name}")
        elif capabilities and self._agent_registry:
            # Find best matching agent
            from elara.execution.goal import ExecutionGoal

            goal = ExecutionGoal(description=description, capabilities=tuple(capabilities))
            best_score = 0
            for agent in self._agent_registry.list():
                score = agent.capability_score(goal)
                if score > best_score:
                    best_score = score
                    selected_agent = agent

        task = DelegatedTask(
            id=str(uuid.uuid4())[:8],
            parent_task_id=parent_task_id.strip() or None,
            description=description.strip(),
            agent_name=selected_agent.name if selected_agent else None,
            capabilities=tuple(capabilities),
            metadata=metadata or {},
        )

        with self._lock:
            self._tasks[task.id] = task
            self._save()

        return ToolResult(
            success=True,
            output=json.dumps(
                {
                    "action": "created",
                    "id": task.id,
                    "description": task.description,
                    "agent_name": task.agent_name,
                    "capabilities": list(task.capabilities),
                    "status": task.status,
                    "metadata": task.metadata,
                },
                indent=2,
            ),
        )

    def _list(self) -> ToolResult:
        with self._lock:
            result = [
                {
                    "id": task.id,
                    "parent_task_id": task.parent_task_id,
                    "description": task.description,
                    "agent_name": task.agent_name,
                    "capabilities": list(task.capabilities),
                    "status": task.status,
                    "created_at": task.created_at,
                    "started_at": task.started_at,
                    "completed_at": task.completed_at,
                    "has_result": task.result is not None,
                    "has_error": task.error is not None,
                }
                for task in self._tasks.values()
            ]

        return ToolResult(success=True, output=json.dumps(result, indent=2))

    def _get(self, id: str) -> ToolResult:
        if not id.strip():
            return ToolResult(success=False, output="", error="ID required for get")

        with self._lock:
            task = self._tasks.get(id)

        if not task:
            return ToolResult(success=False, output="", error=f"Task not found: {id}")

        return ToolResult(
            success=True,
            output=json.dumps(
                {
                    "id": task.id,
                    "parent_task_id": task.parent_task_id,
                    "description": task.description,
                    "agent_name": task.agent_name,
                    "capabilities": list(task.capabilities),
                    "status": task.status,
                    "created_at": task.created_at,
                    "started_at": task.started_at,
                    "completed_at": task.completed_at,
                    "result": task.result,
                    "error": task.error,
                    "metadata": task.metadata,
                },
                indent=2,
            ),
        )

    def _wait(self, id: str, timeout: int) -> ToolResult:
        if not id.strip():
            return ToolResult(success=False, output="", error="ID required for wait")

        with self._lock:
            task = self._tasks.get(id)

        if not task:
            return ToolResult(success=False, output="", error=f"Task not found: {id}")

        # If already completed, return immediately
        if task.status in ("completed", "failed"):
            return ToolResult(
                success=True,
                output=json.dumps(
                    {
                        "id": task.id,
                        "status": task.status,
                        "result": task.result,
                        "error": task.error,
                        "created_at": task.created_at,
                        "started_at": task.started_at,
                        "completed_at": task.completed_at,
                        "waited": False,
                    },
                    indent=2,
                ),
            )

        # If execution/planning service is available, execute the task
        if (self._planning_service or self._execution_service) and task.status == "pending":
            return self._execute_and_wait(task, timeout)

        # Otherwise, just wait for status change (polling)
        import time

        start_time = time.time()
        while time.time() - start_time < timeout:
            with self._lock:
                task = self._tasks.get(id)
                if task and task.status in ("completed", "failed"):
                    return ToolResult(
                        success=True,
                        output=json.dumps(
                            {
                                "id": task.id,
                                "status": task.status,
                                "result": task.result,
                                "error": task.error,
                                "created_at": task.created_at,
                                "started_at": task.started_at,
                                "completed_at": task.completed_at,
                                "waited": True,
                            },
                            indent=2,
                        ),
                    )
            time.sleep(0.5)

        return ToolResult(
            success=False,
            output=json.dumps(
                {"id": id, "status": "timeout", "message": f"Wait timed out after {timeout}s"},
                indent=2,
            ),
        )

    def _execute_and_wait(self, task: DelegatedTask, timeout: int) -> ToolResult:
        """Execute task via planning service and wait for result."""
        from elara.execution.goal import ExecutionGoal

        goal = ExecutionGoal(
            description=task.description,
            capabilities=task.capabilities,
        )

        # Use planning service if available, otherwise fall back to execution service
        service = self._planning_service or self._execution_service
        if service is None:
            return ToolResult(
                success=False,
                output=json.dumps(
                    {"id": task.id, "status": "failed", "error": "No execution service configured", "waited": True},
                    indent=2,
                ),
            )

        # Update task status
        with self._lock:
            task.status = "running"
            task.started_at = datetime.now(timezone.utc).isoformat()
            self._save()

        try:
            # Execute via planning service (which handles planning + execution)
            result = service.execute(goal)

            with self._lock:
                task.status = "completed" if result.outcome.success else "failed"
                task.completed_at = datetime.now(timezone.utc).isoformat()
                if result.outcome.success:
                    last_step = result.outcome.step_results[-1] if result.outcome.step_results else None
                    task.result = str(last_step.output) if last_step is not None else "Completed"
                else:
                    task.error = result.outcome.error or "Execution failed"
                self._save()

            return ToolResult(
                success=result.outcome.success,
                output=json.dumps(
                    {
                        "id": task.id,
                        "status": task.status,
                        "result": task.result,
                        "error": task.error,
                        "waited": True,
                    },
                    indent=2,
                ),
            )
        except Exception as exc:
            with self._lock:
                task.status = "failed"
                task.completed_at = datetime.now(timezone.utc).isoformat()
                task.error = str(exc)
                self._save()

            return ToolResult(
                success=False,
                output=json.dumps(
                    {"id": task.id, "status": "failed", "error": str(exc), "waited": True},
                    indent=2,
                ),
            )

    def _cancel(self, id: str) -> ToolResult:
        if not id.strip():
            return ToolResult(success=False, output="", error="ID required for cancel")

        with self._lock:
            task = self._tasks.get(id)

        if not task:
            return ToolResult(success=False, output="", error=f"Task not found: {id}")

        if task.status in ("completed", "failed", "cancelled"):
            return ToolResult(
                success=True,
                output=json.dumps(
                    {"action": "already_final", "id": id, "status": task.status}, indent=2
                ),
            )

        with self._lock:
            task.status = "cancelled"
            task.completed_at = datetime.now(timezone.utc).isoformat()
            task.error = "Cancelled by user"
            self._save()

        return ToolResult(
            success=True,
            output=json.dumps({"action": "cancelled", "id": id}, indent=2),
        )

    def _retry(self, id: str) -> ToolResult:
        if not id.strip():
            return ToolResult(success=False, output="", error="ID required for retry")

        with self._lock:
            task = self._tasks.get(id)

        if not task:
            return ToolResult(success=False, output="", error=f"Task not found: {id}")

        if task.status not in ("failed", "cancelled"):
            return ToolResult(
                success=False,
                output="",
                error=f"Can only retry failed or cancelled tasks, current status: {task.status}",
            )

        # Reset task for retry
        with self._lock:
            task.status = "pending"
            task.started_at = None
            task.completed_at = None
            task.error = None
            task.result = None
            self._save()

        # If execution service available, execute immediately
        if self._execution_service:
            return self._execute_and_wait(task, 300)

        return ToolResult(
            success=True,
            output=json.dumps({"action": "retry_queued", "id": id, "status": "pending"}, indent=2),
        )
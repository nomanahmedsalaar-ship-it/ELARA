"""Background task worker — executes tasks asynchronously."""

from __future__ import annotations

import threading
from datetime import datetime, timezone
from typing import Any

from elara.tasks.models import Task, TaskStatus
from elara.tasks.repository import TaskStore
from elara.tasks.service import (
    complete_task,
    fail_task,
    get_task,
    set_waiting_approval,
    update_task,
)


class TaskWorker:
    """Single background worker that executes tasks from the queue.

    Flow:
        Task Queue → ExecutionPlanningService → ExecutionService →
        ToolCallingLoop → ApprovalManager (when required) → Tool execution
        → result → Task status update

    When a controlled tool requires approval, the task enters
    WAITING_APPROVAL and persists all necessary state to resume.
    """

    def __init__(
        self,
        store: TaskStore,
        planning_service: Any,  # ExecutionPlanningService
        execution_service: Any,  # ExecutionService
        bridge: Any,  # ExecutionBridge
        tool_decision_service: Any,  # ToolDecisionService
        tool_loop: Any,  # ToolCallingLoop
        poll_interval_seconds: float = 2.0,
    ) -> None:
        self.store = store
        self.planning_service = planning_service
        self.execution_service = execution_service
        self.bridge = bridge
        self.tool_decision_service = tool_decision_service
        self.tool_loop = tool_loop
        self.poll_interval = poll_interval_seconds
        self._running = False
        self._thread: threading.Thread | None = None
        self._current_task: Task | None = None
        self._task_lock = threading.Lock()

    def start(self) -> None:
        """Start the worker background thread."""
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.name = "elara-task-worker"
        self._thread.start()

    def stop(self) -> None:
        """Signal the worker to stop gracefully."""
        self._running = False
        if self._thread is not None:
            self._thread.join(timeout=10.0)

    def _run_loop(self) -> None:
        """Main worker loop — poll and execute tasks."""
        while self._running:
            task = self._claim_next_task()
            if task is None:
                self._sleep()
                continue

            with self._task_lock:
                self._current_task = task

            try:
                self._execute_task(task)
            except Exception as exc:
                self._task_failed(task, f"Worker exception: {exc}")
            finally:
                with self._task_lock:
                    self._current_task = None

    def _sleep(self) -> None:
        import time
        for _ in range(int(self.poll_interval * 10)):
            if not self._running:
                return
            time.sleep(0.1)

    def _claim_next_task(self) -> Task | None:
        """Claim the highest-priority pending task."""
        return self.store.claim_pending_task()

    def _execute_task(self, task: Task) -> None:
        """Execute a single task from start to finish."""
        from elara.execution.goal import ExecutionGoal
        from elara.execution.context import ExecutionContext

        try:
            # Create execution goal from task goal
            goal = ExecutionGoal(description=task.goal)

            # Plan the execution
            plan = self.planning_service.plan(goal)

            # Execute the plan step by step, handling approval pauses
            result = self._execute_plan_with_approval(
                plan, task
            )

            if result.outcome.success:
                self._task_completed(task, result)
            else:
                self._task_failed(task, result.outcome.error or "Execution failed")

        except Exception as exc:
            self._task_failed(task, f"Execution exception: {exc}")

    def _execute_plan_with_approval(
        self, plan: Any, task: Task
    ) -> Any:
        """Execute a plan, pausing for approval when required.

        This is the core integration point with C3 ApprovalManager.
        When a controlled tool requires approval, the task enters
        WAITING_APPROVAL and the worker waits for external approval.
        """
        from elara.execution.context import ExecutionContext
        from elara.execution.state import ExecutionStatus

        context = ExecutionContext()
        orchestrator = plan.orchestrator if hasattr(plan, "orchestrator") else None

        # Use the execution service but with approval-aware step execution
        current_step_index = 0
        results: list[Any] = []

        while current_step_index < len(plan.steps):
            step = plan.steps[current_step_index]

            # Update task metadata with current step
            task.metadata["current_step"] = current_step_index
            task.metadata["current_step_id"] = step.id
            self.store.update(task)

            # Execute the step via the bridge
            result = self.bridge.execute(step)

            if result.success:
                results.append(result)
                current_step_index += 1
                continue

            # Check if this is an approval requirement
            if result.error and result.error.startswith("APPROVAL_REQUIRED:"):
                request_id = result.error.split("request_id=")[1].split(":")[0]

                # Mark task as waiting for approval
                set_waiting_approval(
                    self.store, task.id, approval_request_id=request_id
                )

                # Store the approval request ID and current step for resumption
                task.metadata["approval_request_id"] = request_id
                task.metadata["current_step"] = current_step_index
                task.metadata["current_step_id"] = step.id
                self.store.update(task)

                # Wait for approval — the worker will pick up the resumed task
                # when the approval endpoint is called
                return self._wait_for_approval(plan, task, current_step_index)

            # Other errors — fail the task
            self._task_failed(
                task,
                result.error or f"Step {step.id} failed",
            )
            return result

        # All steps completed
        return type("ExecutionResult", (), {
            "state": type("ExecutionState", (), {
                "status": ExecutionStatus.COMPLETED,
                "completed_steps": [s.id for s in plan.steps],
                "error": None,
            })(),
            "results": tuple(results),
            "outcome": type("ExecutionOutcome", (), {
                "success": True,
                "error": None,
            })(),
        })()

    def _wait_for_approval(
        self, plan: Any, task: Task, current_step_index: int
    ) -> Any:
        """Wait for approval and resume execution.

        This method returns immediately — the worker will re-claim
        the task when it's resumed via the approval API endpoint.
        The task remains in WAITING_APPROVAL status in the database.
        """
        # The task is now in WAITING_APPROVAL status
        # When approval is provided via the API, the task will be
        # resumed by calling _resume_approved_task
        return None

    def resume_approved_task(self, task_id: str) -> None:
        """Resume a task that was waiting for approval.

        Called by the API approval endpoint after approval is granted.
        """
        task = self.store.get(task_id)
        if task is None or task.status != TaskStatus.WAITING_APPROVAL:
            return

        # Clear the approval metadata
        if "approval_request_id" in task.metadata:
            del task.metadata["approval_request_id"]
        if "step_tool_name" in task.metadata:
            del task.metadata["step_tool_name"]
        if "step_arguments" in task.metadata:
            del task.metadata["step_arguments"]

        # Mark as running again
        task.mark_started()
        self.store.update(task)

        # Re-execute the plan from the saved step
        try:
            from elara.execution.goal import ExecutionGoal
            from elara.execution.context import ExecutionContext

            goal = ExecutionGoal(description=task.goal)
            plan = self.planning_service.plan(goal)

            current_step_index = task.metadata.get("current_step", 0)
            results: list[Any] = []

            while current_step_index < len(plan.steps):
                step = plan.steps[current_step_index]
                task.metadata["current_step"] = current_step_index
                task.metadata["current_step_id"] = step.id
                self.store.update(task)

                result = self.bridge.execute(step)

                if result.success:
                    results.append(result)
                    current_step_index += 1
                    continue

                if result.error and result.error.startswith(
                    "APPROVAL_REQUIRED:"
                ):
                    request_id = result.error.split("request_id=")[1].split(
                        ":"
                    )[0]
                    set_waiting_approval(
                        self.store, task.id,
                        approval_request_id=request_id,
                    )
                    task.metadata["approval_request_id"] = request_id
                    task.metadata["current_step"] = current_step_index
                    task.metadata["current_step_id"] = step.id
                    self.store.update(task)
                    return

                self._task_failed(
                    task,
                    result.error or f"Step {step.id} failed",
                )
                return

            self._task_completed(task)

        except Exception as exc:
            self._task_failed(task, f"Resume exception: {exc}")

    def _task_completed(self, task: Task, result: Any = None) -> None:
        """Mark a task as completed."""
        result_text = result.outcome.error or "Task completed successfully"
        if hasattr(result, "results") and result.results:
            outputs = [
                r.output for r in result.results
                if r.success and r.output
            ]
            if outputs:
                result_text = "\n".join(outputs)
        complete_task(self.store, task.id, result=result_text)

    def _task_failed(self, task: Task, error: str) -> None:
        """Mark a task as failed."""
        fail_task(self.store, task.id, error=error)

    def _is_controlled_tool(self, tool_name: str) -> bool:
        """Check if a tool requires approval."""
        if self.bridge is None or not hasattr(self.bridge, "_is_controlled_tool"):
            return False
        return self.bridge._is_controlled_tool(tool_name)

"""Background task worker – executes tasks asynchronously."""

from __future__ import annotations

import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any
import aiohttp

from elara.tasks.models import Task, TaskStatus
from elara.tasks.repository import TaskStore
from elara.tasks.service import (
    complete_task,
    fail_task,
    get_task,
    set_waiting_approval,
    update_task,
)
from elara.tasks.checkpoint import (
    CheckpointStore,
    ExecutionCheckpoint,
    RetryPolicy,
    ExecutionMonitor,
    DuplicateActionGuard,
)


class TaskWorker:
    """Single background worker that executes tasks from the queue.

    Flow:
        Task Queue → ExecutionPlanningService → ExecutionService → ExecutionBridge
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
        agent_orchestrator: Any = None,  # AgentOrchestrator
        poll_interval_seconds: float = 2.0,
        checkpoint_store: CheckpointStore | None = None,
        retry_policy: RetryPolicy | None = None,
        core_resolver: Any = None,
    ) -> None:
        self.store = store
        self.planning_service = planning_service
        self.execution_service = execution_service
        self.bridge = bridge
        self.tool_decision_service = tool_decision_service
        self.tool_loop = tool_loop
        self.agent_orchestrator = agent_orchestrator
        self.core_resolver = core_resolver
        from elara.events import get_event_bus
        self.event_bus = get_event_bus()
        self._active_owner_id: str | None = None
        self._runtime_lock = threading.RLock()
        self.poll_interval = poll_interval_seconds
        self.checkpoint_store = checkpoint_store or CheckpointStore()
        self.retry_policy = retry_policy or RetryPolicy()
        self.monitor = ExecutionMonitor()
        self.duplicate_guard = DuplicateActionGuard()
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
        """Main worker loop – poll and execute tasks."""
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

    def _prepare_agent_runtime(
        self,
        goal: Any,
        task: Task | None = None,
        start_runtime: bool = True,
    ) -> Any:
        if self.agent_orchestrator is None:
            return None

        agent = self.agent_orchestrator.select_agent(goal)
        agent_context = self.agent_orchestrator.build_agent_context(agent)
        runtime = self.agent_orchestrator._get_runtime(agent)
        if start_runtime:
            runtime.start()

        if task is not None:
            task.metadata["agent_name"] = agent.name
            task.metadata["agent_role"] = agent.role
            task.metadata["agent_capabilities"] = list(agent.capabilities)
            self.store.update(task)

        return agent_context, runtime

    @contextmanager
    def _task_runtime(self, task: Task):
        """Bind execution services to an owned task's isolated Core."""
        owner_id = getattr(task, "owner_id", None)
        with self._runtime_lock:
            if not owner_id:
                yield
                return
            if self.core_resolver is None:
                raise RuntimeError("Owned task cannot run without an account Core resolver")
            core = self.core_resolver(owner_id)
            names = ("planning_service", "execution_service", "bridge",
                     "tool_decision_service", "tool_loop", "agent_orchestrator")
            previous = {name: getattr(self, name) for name in names}
            previous_event_bus = self.event_bus
            previous_owner_id = self._active_owner_id
            resolved = {
                "planning_service": getattr(core, "execution_planning_service", None),
                "execution_service": getattr(core, "execution_service", None),
                "bridge": getattr(core, "execution_bridge", None),
                "tool_decision_service": getattr(core, "tool_decision_service", None),
                "tool_loop": getattr(core, "tool_loop", None),
                "agent_orchestrator": getattr(core, "agent_orchestrator", None),
            }
            required = ("planning_service", "execution_service", "bridge", "tool_decision_service")
            if any(resolved[name] is None for name in required):
                raise RuntimeError("Account Core is missing required task execution services")
            try:
                for name, value in resolved.items():
                    setattr(self, name, value)
                self.event_bus = core.event_bus
                self._active_owner_id = owner_id.strip().lower()
                yield
            finally:
                self._active_owner_id = previous_owner_id
                self.event_bus = previous_event_bus
                for name, value in previous.items():
                    setattr(self, name, value)

    def _execute_task(self, task: Task) -> None:
        """Execute a task using its owner's Core when it has an owner."""
        try:
            with self._task_runtime(task):
                self._execute_task_in_runtime(task)
        except Exception as exc:
            self._task_failed(task, f"Worker runtime resolution failed: {exc}")

    def _execute_task_in_runtime(self, task: Task) -> None:
        """Execute a single task from start to finish with checkpointing."""
        from elara.execution.goal import ExecutionGoal
        from elara.execution.context import ExecutionContext

        agent_runtime = None

        self._publish_task_event(task, "task.created", "Task accepted")
        self._publish_task_event(task, "task.started", "Task started")

        # Proactive WhatsApp push: skip the planning/execution pipeline
        # and call the WhatsApp worker /send endpoint directly.
        if task.metadata.get("action_type") == "push_message":
            self._execute_push_message(task)
            return

        # Check for existing checkpoint (restart recovery)
        checkpoint = self.checkpoint_store.get_latest(task.id)
        start_step_index = 0
        if checkpoint is not None:
            start_step_index = checkpoint.current_step_index
            task.metadata["recovered_from_checkpoint"] = checkpoint.id
            task.metadata["recovery_attempt"] = checkpoint.attempt_count

        try:
            # Create execution goal from task goal
            goal = ExecutionGoal(
                description=task.goal,
                capabilities=tuple(
                    task.metadata.get("capabilities", ())
                ),
            )

            agent_context = None
            runtime_result = self._prepare_agent_runtime(goal, task)

            if runtime_result is not None:
                agent_context, agent_runtime = runtime_result

            # Plan the execution
            plan = self.planning_service.plan(goal, agent_context=agent_context)

            # Execute the plan step by step, handling approval pauses
            result = self._execute_plan_with_approval(
                plan, task, start_step_index=start_step_index
            )

            if result is None:
                return
            if result.outcome.success:
                self._task_completed(task, result)
                # Clean up checkpoint on success
                self.checkpoint_store.delete(task.id)
                if agent_runtime is not None:
                    agent_runtime.complete("Background task completed")
            else:
                error = result.outcome.error or "Execution failed"
                self._task_failed(task, error)
                if agent_runtime is not None:
                    agent_runtime.fail(error)

        except Exception as exc:
            error = f"Execution exception: {exc}"
            self._task_failed(task, error)

            if agent_runtime is not None:
                agent_runtime.fail(error)

    # ------------------------------------------------------------------
    # Proactive WhatsApp push
    # ------------------------------------------------------------------

    def _execute_push_message(self, task: Task) -> None:
        """Execute a push_message action – send WhatsApp message via /send.

        The message payload is embedded in the task goal as
        ``push_message:{chat_id}:{message}`` and the target chat is
        duplicated in ``task.metadata["chat_id"]``.
        """
        chat_id = task.metadata.get("chat_id")
        if not chat_id:
            self._task_failed(task, "push_message requires chat_id in metadata")
            return

        # Extract message from goal (format: push_message:{chat_id}:{message})
        goal = task.goal
        if goal.startswith("push_message:"):
            parts = goal.split(":", 2)
            if len(parts) >= 3 and parts[2].strip():
                message = parts[2]
            else:
                message = task.metadata.get(
                    "message", "Scheduled message from ELARA"
                )
        else:
            message = task.metadata.get("message", goal)

        whatsapp_url = "http://127.0.0.1:8081/send"
        access_token = self._get_whatsapp_access_token()

        try:
            import asyncio

            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                result = loop.run_until_complete(
                    self._send_whatsapp_message(
                        whatsapp_url, access_token, chat_id, message
                    )
                )
            finally:
                loop.close()

            if result.get("status") == "sent" or "error" not in result:
                self._task_completed(
                    task, f"WhatsApp message sent to {chat_id}"
                )
            else:
                self._task_failed(
                    task,
                    f"WhatsApp send failed: {result.get('error', 'Unknown error')}",
                )
        except Exception as exc:
            self._task_failed(task, f"WhatsApp push failed: {exc}")

    async def _send_whatsapp_message(
        self, url: str, access_token: str, chat_id: str, message: str
    ) -> dict[str, Any]:
        """POST {chatId, message} to the WhatsApp worker /send endpoint."""
        headers = {"Content-Type": "application/json"}
        if access_token:
            headers["Authorization"] = f"Bearer {access_token}"
        payload = {"chatId": chat_id, "message": message}

        import asyncio

        try:
            timeout = aiohttp.ClientTimeout(total=10)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.post(
                    url, json=payload, headers=headers
                ) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        return data if isinstance(data, dict) else {"status": "sent"}
                    text = await resp.text()
                    return {"error": f"HTTP {resp.status}: {text}"}
        except aiohttp.ClientConnectorError:
            return {"error": "Connection refused - WhatsApp worker not running"}
        except asyncio.TimeoutError:
            return {"error": "Timeout connecting to WhatsApp worker"}
        except Exception as exc:
            return {"error": str(exc)}

    def _get_whatsapp_access_token(self) -> str:
        """Best-effort lookup of the WhatsApp access token from settings."""
        try:
            from elara.config import ElaraSettings

            settings = ElaraSettings.from_environment()
            return getattr(
                getattr(settings, "whatsapp", None), "access_token", None
            ) or ""
        except Exception:
            return ""

    def _publish_execution_step_event(
        self, task: Task, step: Any, event_kind: str
    ) -> None:
        """Publish safe step lifecycle metadata to the task owner's EventBus."""
        from elara.events import StepStarted, StepCompleted, StepFailed

        task_owner = getattr(task, "owner_id", None)
        if task_owner and self._active_owner_id != str(task_owner).strip().lower():
            return
        source = str(task_owner or "system")
        tool = str(getattr(step, "tool_name", "unknown"))[:80]
        step_id = str(getattr(step, "id", ""))[:120]
        common = {
            "source": source,
            "message": f"Execution step {event_kind}",
            "agent": None,
            "tool": tool,
            "plan_id": None,
            "step_id": step_id,
        }
        if event_kind == "started":
            event = StepStarted(**common)
        elif event_kind == "completed":
            event = StepCompleted(**common, success=True)
        elif event_kind == "failed":
            # Do not put raw tool errors or arguments on the visual event feed.
            event = StepFailed(**common, error="Execution step failed")
        else:
            return
        try:
            self.event_bus.publish(event)
        except Exception:
            return

    def _execute_plan_with_approval(
        self, plan: Any, task: Task, start_step_index: int = 0
    ) -> Any:
        """Execute a plan, pausing for approval when required.

        This is the core integration point with C3 ApprovalManager.
        When a controlled tool requires approval, the task enters
        WAITING_APPROVAL and the worker waits for external approval.
        """
        from elara.execution.context import ExecutionContext
        from elara.execution.state import ExecutionStatus

        current_step_index = start_step_index
        results: list[Any] = []

        while current_step_index < len(plan.steps):
            step = plan.steps[current_step_index]

            # Heartbeat and progress monitoring
            self.monitor.heartbeat(task.id)
            self.monitor.update_progress(
                task.id,
                current_step=current_step_index,
                total_steps=len(plan.steps),
                status="running",
            )

            # Update task metadata with current step
            task.metadata["current_step"] = current_step_index
            task.metadata["current_step_id"] = step.id
            self.store.update(task)

            # Save checkpoint before executing step
            checkpoint = ExecutionCheckpoint(
                task_id=task.id,
                current_step_index=current_step_index,
                current_step_id=step.id,
                completed_step_ids=[s.id for s in plan.steps[:current_step_index]],
                metadata=dict(task.metadata),
                attempt_count=task.metadata.get("recovery_attempt", 0),
            )
            self.checkpoint_store.save(checkpoint)

            # Execute the step via the bridge
            self._publish_execution_step_event(task, step, "started")
            result = self.bridge.execute(step)

            if result.success:
                self._publish_execution_step_event(task, step, "completed")
                results.append(result)
                current_step_index += 1
                continue

            # Check if this is an approval requirement
            if result.error and result.error.startswith("APPROVAL_REQUIRED:"):
                request_id = result.error.split("request_id=")[1].split(":")[0]

                # Mark task as waiting for approval
                updated_task = set_waiting_approval(
                    self.store, task.id, approval_request_id=request_id
                )
                if updated_task is not None:
                    task = updated_task

                # Store the approval request ID and current step for resumption
                task.metadata["approval_request_id"] = request_id
                task.metadata["approval_managed"] = True
                task.metadata["current_step"] = current_step_index
                task.metadata["current_step_id"] = step.id
                task.metadata["step_tool_name"] = getattr(step, "tool_name", None)
                task.metadata["step_arguments"] = dict(getattr(step, "arguments", ()))
                self.store.update(task)
                return self._wait_for_approval(plan, task, current_step_index)

            # Check duplicate action guard
            if hasattr(step, "tool_name") and hasattr(step, "arguments"):
                action_key = self.duplicate_guard.generate_key(
                    "tool_execution",
                    step.tool_name,
                    dict(step.arguments),
                )
                if self.duplicate_guard.is_duplicate(action_key):
                    # Skip duplicate action
                    results.append(result)
                    current_step_index += 1
                    continue
                self.duplicate_guard.mark_executed(action_key)

            # Retry with backoff on failure
            attempt = task.metadata.get("recovery_attempt", 0)
            if self.retry_policy.should_retry(attempt):
                delay = self.retry_policy.get_delay(attempt)
                import time
                time.sleep(delay)
                task.metadata["recovery_attempt"] = attempt + 1
                self.store.update(task)
                # Retry the same step
                continue

            self._publish_execution_step_event(task, step, "failed")
            self._task_failed(
                task,
                result.error or f"Step {step.id} failed",
            )
            return None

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

        The task remains in WAITING_APPROVAL status until it's resumed via the approval API endpoint.
        The task remains in WAITING_APPROVAL status in the database.
        """
        # The task is now in WAITING_APPROVAL status
        # When approval is provided via the API, the task will be
        # resumed by calling _resume_approved_task
        return None

    def resume_approved_task(self, task_id: str, user_response: str) -> None:
        """Resume approval using the task owner's isolated Core."""
        task = self.store.get(task_id)
        if task is None or task.status != TaskStatus.WAITING_APPROVAL:
            return
        try:
            with self._task_runtime(task):
                self._resume_approved_task_in_runtime(task_id, user_response)
        except Exception as exc:
            self._resume_task_failed(task, f"Resume runtime resolution failed: {exc}")

    def _resume_approved_task_in_runtime(self, task_id: str, user_response: str) -> None:
        """Consume the pending approval and resume task execution."""
        task = self.store.get(task_id)
        if task is None or task.status != TaskStatus.WAITING_APPROVAL:
            return

        agent_runtime = None

        try:
            # Approval is consumed only after the persisted request and
            # regenerated execution step have been validated.
            # The durable approval path is inserted below after plan validation.

            current_step_index = task.metadata.get("current_step", 0)

            from elara.execution.goal import ExecutionGoal

            goal = ExecutionGoal(
                description=task.goal,
                capabilities=tuple(
                    task.metadata.get("capabilities", ())
                ),
            )

            agent_context = None
            runtime_result = self._prepare_agent_runtime(
                goal,
                task,
                start_runtime=False,
            )

            if runtime_result is not None:
                agent_context, agent_runtime = runtime_result

            plan = self.planning_service.plan(
                goal,
                agent_context=agent_context,
            )

            if current_step_index >= len(plan.steps):
                error = "Saved task step is outside the resumed plan"
                self._resume_task_failed(task, error)
                if agent_runtime is not None:
                    agent_runtime.fail(error)
                return

            saved_step_id = task.metadata.get("current_step_id")
            resumed_step = plan.steps[current_step_index]

            saved_tool_name = task.metadata.get("step_tool_name")
            saved_arguments = task.metadata.get("step_arguments")

            if saved_step_id and resumed_step.id != saved_step_id:
                if not (saved_tool_name and saved_arguments is not None):
                    error = "Resumed plan does not match the saved approval step"
                    self._resume_task_failed(task, error)
                    if agent_runtime is not None:
                        agent_runtime.fail(error)
                    return

            if saved_tool_name and resumed_step.tool_name != saved_tool_name:
                error = "Resumed plan tool does not match the saved approval step"
                self._resume_task_failed(task, error)
                if agent_runtime is not None:
                    agent_runtime.fail(error)
                return

            saved_arguments = task.metadata.get("step_arguments")
            if saved_arguments is not None:
                from dataclasses import replace

                resumed_step = replace(
                    resumed_step,
                    arguments=tuple(saved_arguments.items()),
                )

            approval_request_id = task.metadata.get("approval_request_id")
            if not approval_request_id:
                error = "Saved approval request ID is missing"
                self._resume_task_failed(task, error)
                if agent_runtime is not None:
                    agent_runtime.fail(error)
                return

            if not hasattr(self.bridge, "provide_approval_for_step"):
                self._resume_task_failed(task, "Approval resume is unavailable")
                return

            approval_result = self.bridge.provide_approval_for_step(
                approval_request_id,
                resumed_step,
                user_response,
            )

            if not approval_result.success:
                from elara.tasks.service import cancel_task

                cancel_task(
                    self.store,
                    task.id,
                )
                return

            # Approval was granted and the exact saved step was executed.
            if agent_runtime is not None:
                agent_runtime.start()
            task.mark_started()
            self.store.update(task)

            task.metadata.pop("approval_request_id", None)
            task.metadata.pop("approval_managed", None)
            task.metadata.pop("step_tool_name", None)
            task.metadata.pop("step_arguments", None)
            self.store.update(task)

            current_step_index += 1

            while current_step_index < len(plan.steps):
                step = plan.steps[current_step_index]
                task.metadata["current_step"] = current_step_index
                task.metadata["current_step_id"] = step.id
                self.store.update(task)

                result = self.bridge.execute(step)

                if result.success:
                    current_step_index += 1
                    continue

                if result.error and result.error.startswith("APPROVAL_REQUIRED:"):
                    request_id = result.error.split("request_id=")[1].split(":")[0]

                    set_waiting_approval(
                        self.store,
                        task.id,
                        approval_request_id=request_id,
                    )

                    task.metadata["approval_request_id"] = request_id
                    task.metadata["approval_managed"] = True
                    task.metadata["current_step"] = current_step_index
                    task.metadata["current_step_id"] = step.id
                    task.metadata["step_tool_name"] = step.tool_name
                    task.metadata["step_arguments"] = dict(step.arguments)
                    self.store.update(task)
                    return

                error = result.error or f"Step {step.id} failed"
                self._resume_task_failed(task, error)

                if agent_runtime is not None:
                    agent_runtime.fail(error)

                return

            self._task_completed(task)

            if agent_runtime is not None:
                agent_runtime.complete("Approved task resumed and completed")

        except Exception as exc:
            error = f"Resume exception: {exc}"
            self._resume_task_failed(task, error)

            if agent_runtime is not None:
                agent_runtime.fail(error)

    def _resume_task_failed(self, task: Task, error: str) -> None:
        """Fail a resumed task through a valid WAITING_APPROVAL lifecycle."""
        if task.status == TaskStatus.WAITING_APPROVAL:
            task.mark_started()
            self.store.update(task)

        self._task_failed(task, error)

    def _publish_task_event(self, task: Task, event_type: str, message: str, **metadata: Any) -> None:
        """Publish lifecycle events only to the task owner's active EventBus."""
        from elara.events import DomainEvent, TaskCreated, TaskStarted, TaskCompleted, TaskFailed

        task_owner = getattr(task, "owner_id", None)
        if task_owner and self._active_owner_id != str(task_owner).strip().lower():
            # Never publish an owned task's failure to the process-wide bus
            # when account runtime resolution did not complete.
            return
        owner_id = task_owner or "system"
        try:
            common = {
                "source": str(owner_id),
                "message": message,
                "task_id": task.id,
                "goal": task.goal,
            }
            if event_type == "task.created":
                event = TaskCreated(**common)
            elif event_type == "task.started":
                event = TaskStarted(**common)
            elif event_type == "task.completed":
                event = TaskCompleted(**common, result=metadata.get("result"))
            elif event_type == "task.failed":
                event = TaskFailed(**common, error=metadata.get("error"))
            else:
                event = DomainEvent(
                    event_type=event_type,
                    source=str(owner_id),
                    message=message,
                    metadata={"task_id": task.id, **metadata},
                )
            self.event_bus.publish(event)
        except Exception:
            # Observability must never break task execution.
            return

    def _task_completed(self, task: Task, result: Any = None) -> None:
        """Mark a task as completed."""
        result_text = "Task completed successfully"
        if result is not None and getattr(result, "outcome", None) is not None:
            result_text = result.outcome.error or result_text
        if hasattr(result, "results") and result.results:
            outputs = [
                r.output for r in result.results
                if r.success and r.output
            ]
            if outputs:
                result_text = "\n".join(outputs)
        complete_task(self.store, task.id, result=result_text)
        self._publish_task_event(task, "task.completed", "Task completed")

    def _task_failed(self, task: Task, error: str) -> None:
        """Mark a task as failed."""
        fail_task(self.store, task.id, error=error)
        self._publish_task_event(task, "task.failed", "Task failed", error=error[:240])

    def _is_controlled_tool(self, tool_name: str) -> bool:
        """Check if a tool requires approval."""
        if self.bridge is None or not hasattr(self.bridge, "_is_controlled_tool"):
            return False
        return self.bridge._is_controlled_tool(tool_name)

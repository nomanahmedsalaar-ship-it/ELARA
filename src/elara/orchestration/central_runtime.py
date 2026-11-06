"""Central Intelligence & Orchestration runtime.

``CentralRuntime`` is the orchestration hub of the Core Intelligence &
Orchestration layer. It composes the intent / context pipeline, planner,
task lifecycle manager, event system, error handling, and result verification
into a single, testable runtime that drives the goal-to-task execution
pipeline.

The runtime is deliberately dependency-injected so it can be unit-tested
without a live LLM provider, and it is wired into ``ElaraCore`` (see the
``ElaraCore.central_runtime`` attribute) so existing production paths keep
working.

Pipeline shape (goal -> task execution):
    intent detection -> context build -> planner.decompose(goal)
    -> task lifecycle (create/start/complete) -> executor.execute(plan)
    -> verifier.verify(result) -> verification report + events
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from elara.contracts import (
    IExecutionService,
    IExecutionPlanner,
    IMemoryRetriever,
    IMemoryStore,
)
from elara.events import (
    EventBus,
    DomainEvent,
    ExecutionError,
    PlanBuilt,
    StepCompleted,
    StepFailed,
    StepStarted,
    TaskCompleted,
    TaskCreated,
    TaskFailed,
    TaskStarted,
    TaskWaitingApproval,
    VerificationFailed,
    get_event_bus,
)
from elara.execution import (
    ExecutionContext,
    ExecutionGoal,
    ExecutionPlan,
    ExecutionResult,
    ExecutionState,
    ExecutionStatus,
    ExecutionVerifier,
)
from elara.tasks.repository import TaskStore
from elara.tasks.service import (
    cancel_task,
    create_task,
    list_tasks,
    resume_task,
)

__all__ = [
    "CentralRuntime",
    "CentralRuntimeConfig",
    "AgentContext",
    "TaskLifecycleManager",
]


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class CentralRuntimeConfig:
    default_planner: IExecutionPlanner | None = None
    default_service: IExecutionService | None = None
    source: str = "central_runtime"
    audit_limit: int = 50
    max_replan_attempts: int = 0
    fail_fast: bool = False


# ---------------------------------------------------------------------------
# Agent context
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class AgentContext:
    """Aggregated context for a single execution goal."""

    goal: str
    task_type: str = "normal_chat"
    identity: Any = None
    personality: Any = None
    state: Any = None
    memory_context: str = ""
    tool_context: str = ""
    tool_protocol: str = ""
    session_id: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "goal": self.goal,
            "task_type": self.task_type,
            "session_id": self.session_id,
            "metadata": dict(self.metadata),
        }


# ---------------------------------------------------------------------------
# Task lifecycle manager
# ---------------------------------------------------------------------------

class TaskLifecycleManager:
    """Owns long-lived task state, status transitions, and recovery."""

    def __init__(self, store: TaskStore | None = None) -> None:
        self._store = store or TaskStore(db_path="data/tasks.db")
        self._store._init_schema()

    def create(self, goal: str, priority: int = 0, metadata: dict | None = None):
        return create_task(self._store, goal=goal, priority=priority, metadata=metadata)

    def get(self, task_id: str):
        return self._store.get(task_id)

    def list(self, status=None, priority_min=None, priority_max=None, limit=100):
        return list_tasks(
            self._store,
            status=status,
            priority_min=priority_min,
            priority_max=priority_max,
            limit=limit,
        )

    def cancel(self, task_id: str):
        from elara.tasks.service import cancel_task

        return cancel_task(self._store, task_id)

    def resume(self, task_id: str):
        from elara.tasks.service import resume_task

        return resume_task(self._store, task_id)

    def recoverable(self):
        return self._store.get_recoverable_tasks()


# ---------------------------------------------------------------------------
# CentralRuntime
# ---------------------------------------------------------------------------

class CentralRuntime:
    """Orchestrates a single request end-to-end."""

    def __init__(
        self,
        *,
        memory_store: IMemoryStore | None = None,
        memory_retriever: IMemoryRetriever | None = None,
        event_bus: EventBus | None = None,
        planner: IExecutionPlanner | None = None,
        service: IExecutionService | None = None,
        task_lifecycle: TaskLifecycleManager | None = None,
        verifier: ExecutionVerifier | None = None,
        config: CentralRuntimeConfig | None = None,
    ) -> None:
        self.config = config or CentralRuntimeConfig()
        self.event_bus = event_bus or get_event_bus()
        self.memory_store = memory_store
        self.memory_retriever = memory_retriever
        self.planner = planner if planner is not None else self.config.default_planner
        self.service = service if service is not None else self.config.default_service
        self._verifier = verifier if verifier is not None else ExecutionVerifier()
        self.task_lifecycle = task_lifecycle or TaskLifecycleManager()
        self._plan_id_counter = 0

        if self.planner is None:
            raise ValueError("CentralRuntime requires a planner")
        if self.service is None:
            raise ValueError("CentralRuntime requires an execution service")

    # -- lifecycle ---------------------------------------------------------

    def start(self) -> None:
        self._emit(
            DomainEvent(
                event_type="runtime.started", source=self.config.source, message="CentralRuntime started"
            )
        )

    def stop(self) -> None:
        self._emit(
            DomainEvent(
                event_type="runtime.stopped", source=self.config.source, message="CentralRuntime stopped"
            )
        )

    # -- public pipeline ---------------------------------------------------

    def process(self, message: str, task_type: str = "normal_chat", session_id: str | None = None) -> ExecutionResult:
        if not message.strip():
            raise ValueError("Message cannot be empty")

        goal = self._route_intent(message)
        if goal is None:
            return self._direct_response(message, task_type=task_type)

        context = self._build_context(message, task_type, session_id)
        plan = self.plan(goal=goal, context=context)
        self._emit(
                        PlanBuilt(
                            source=self.config.source,
                            message=f"Plan built with {len(plan.steps)} steps",
                            goal=plan.goal.description,
                            step_count=len(plan.steps),
                        )
                    )
        return self.execute(plan=plan, context=context)

    def plan(self, goal: ExecutionGoal, context: AgentContext | None = None) -> ExecutionPlan:
        context = context or AgentContext(goal=goal.description)
        plan = self.planner.plan(goal, agent_context=context)
        if not isinstance(plan, ExecutionPlan):
            raise TypeError("Planner must return an ExecutionPlan")
        return plan

    def execute(  # noqa: N802
        self,
        plan: ExecutionPlan,
        context: AgentContext | None = None,
        agent_context: Any = None,
    ) -> ExecutionResult:
        context = context or AgentContext(goal=plan.goal.description)
        self._register_plan_task(plan)
        try:
            result = self.service.execute(plan, context=ExecutionContext(), agent_context=agent_context)
        except Exception as exc:
            self._emit(
                ExecutionError(
                    source=self.config.source,
                    message=f"Execution failed: {exc}",
                    error=str(exc),
                    retry_count=0,
                    recovery_attempted=False,
                )
            )
            raise
        self._verify_and_record(result, goal=plan.goal)
        return result

    # -- sub-behaviours ---------------------------------------------------

    def _route_intent(self, message: str) -> ExecutionGoal | None:
        return ExecutionGoal(description=message.strip())

    def _build_context(self, message: str, task_type: str, session_id: str | None) -> AgentContext:
        return AgentContext(goal=message, task_type=task_type, session_id=session_id)

    def _direct_response(self, message: str, task_type: str) -> ExecutionResult:
        return ExecutionResult(
            state=ExecutionState(status=ExecutionStatus.COMPLETED),
            results=(),
            context=ExecutionContext(),
        )

    def _register_plan_task(self, plan: ExecutionPlan) -> None:
        task_id = f"plan:{self._plan_id_counter}"
        self._plan_id_counter += 1
        task = create_task(self.task_lifecycle._store, goal=plan.goal.description, priority=0)
        self._emit(
            TaskCreated(
                source=self.config.source,
                message=f"Task created for plan: {plan.goal.description}",
                task_id=task.id,
                goal=task.goal,
            )
        )

    def _verify_and_record(self, result: ExecutionResult, goal: ExecutionGoal | None = None) -> None:
        verification = self._verifier.verify(goal or result.state, result.outcome)
        if verification.verified:
            self._emit(
                StepCompleted(
                    source=self.config.source,
                    message="step verified",
                    tool="runtime",
                    success=True,
                )
            )
        else:
            self._emit(
                VerificationFailed(
                    source=self.config.source,
                    message=verification.reason or "verification failed",
                    reason=verification.reason or "verification failed",
                )
            )

    def _emit(self, event: DomainEvent) -> None:
        try:
            self.event_bus.publish(event)
        except Exception as exc:  # pragma: no cover - event bus must not break pipeline
            raise RuntimeError(f"Event bus publish failed: {exc}") from exc

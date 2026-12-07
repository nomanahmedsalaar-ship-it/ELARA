from __future__ import annotations

from dataclasses import dataclass
from types import SimpleNamespace

from elara.tasks.models import Task, TaskStatus
from elara.tasks.worker import TaskWorker


class FakeStore:
    def __init__(self, task):
        self.task = task

    def update(self, task):
        self.task = task

    def get(self, task_id):
        if self.task.id == task_id:
            return self.task
        return None


class FakePlanningService:
    def plan(self, goal, agent_context=None):
        raise RuntimeError("planning exploded")


class FakeAgentRuntime:
    def __init__(self):
        self.started = False
        self.completed = False
        self.failed = None

    def start(self):
        self.started = True

    def complete(self, message):
        self.completed = True

    def fail(self, message):
        self.failed = message


class FakeAgentOrchestrator:
    def __init__(self, runtime):
        self.runtime = runtime

    def select_agent(self, goal):
        return SimpleNamespace(
            name="test_agent",
            role="Test agent",
            capabilities=("test",),
        )

    def build_agent_context(self, agent):
        return SimpleNamespace(
            agent_name=agent.name,
            agent_role=agent.role,
            capabilities=agent.capabilities,
        )

    def _get_runtime(self, agent):
        return self.runtime


def test_execute_task_marks_agent_runtime_failed_on_unexpected_exception():
    task = Task(
        id="task-runtime-failure",
        goal="trigger planning failure",
    )

    store = FakeStore(task)
    runtime = FakeAgentRuntime()
    orchestrator = FakeAgentOrchestrator(runtime)

    worker = TaskWorker(
        store=store,
        planning_service=FakePlanningService(),
        execution_service=object(),
        bridge=object(),
        tool_decision_service=object(),
        tool_loop=object(),
        agent_orchestrator=orchestrator,
    )

    worker._execute_task(task)

    assert task.status == TaskStatus.FAILED
    assert runtime.started is True
    assert runtime.failed == "Execution exception: planning exploded"
    assert runtime.completed is False

@dataclass(frozen=True)
class FakePlanningStep:
    id: str
    tool_name: str = "controlled"
    arguments: tuple = ()


class FakePlan:
    def __init__(self, *steps):
        self.steps = list(steps)


class FakeApprovalPlanningService:
    def __init__(self, *plans):
        self.plans = list(plans)
        self.calls = 0

    def plan(self, goal, agent_context=None):
        plan = self.plans[min(self.calls, len(self.plans) - 1)]
        self.calls += 1
        return plan


class FakeExecutionResult:
    def __init__(self, success, error=None):
        self.success = success
        self.error = error


class FakeApprovalBridge:
    def __init__(self, results, approval_success=True):
        self.results = list(results)
        self.approval_success = approval_success
        self.execute_calls = []
        self.approval_calls = []

    def execute(self, step):
        self.execute_calls.append(step.id)
        return self.results.pop(0)

    def provide_approval_for_step(
        self,
        request_id,
        step,
        user_response,
    ):
        self.approval_calls.append(user_response)
        return FakeExecutionResult(self.approval_success)


def _build_approval_worker(task, planning_service, bridge, runtime):
    return TaskWorker(
        store=FakeStore(task),
        planning_service=planning_service,
        execution_service=object(),
        bridge=bridge,
        tool_decision_service=object(),
        tool_loop=object(),
        agent_orchestrator=FakeAgentOrchestrator(runtime),
    )


def test_approval_required_moves_task_to_waiting_approval():
    task = Task(
        id="task-approval-wait",
        goal="run controlled action",
    )
    task.mark_started()

    plan = FakePlan(FakePlanningStep("step-approval"))
    bridge = FakeApprovalBridge([
        FakeExecutionResult(
            False,
            "APPROVAL_REQUIRED: request_id=req-123:tool=controlled",
        )
    ])

    worker = _build_approval_worker(
        task,
        FakeApprovalPlanningService(plan),
        bridge,
        FakeAgentRuntime(),
    )

    result = worker._execute_plan_with_approval(plan, task)

    assert result is None
    assert task.status == TaskStatus.WAITING_APPROVAL
    assert task.metadata["approval_request_id"] == "req-123"
    assert task.metadata["approval_managed"] is True
    assert task.metadata["current_step"] == 0
    assert task.metadata["current_step_id"] == "step-approval"


def test_approved_task_resumes_and_completes():
    task = Task(
        id="task-approval-complete",
        goal="run controlled action",
    )
    task.mark_started()
    task.mark_waiting_approval("req-123")
    task.metadata["approval_request_id"] = "req-123"
    task.metadata["approval_managed"] = True
    task.metadata["current_step"] = 0
    task.metadata["current_step_id"] = "step-approval"

    plan = FakePlan(
        FakePlanningStep("step-approval"),
        FakePlanningStep("step-after-approval"),
    )
    planning = FakeApprovalPlanningService(plan)
    bridge = FakeApprovalBridge([
        FakeExecutionResult(True),
    ])
    runtime = FakeAgentRuntime()

    worker = _build_approval_worker(
        task,
        planning,
        bridge,
        runtime,
    )

    worker.resume_approved_task(task.id, "approved")

    assert task.status == TaskStatus.COMPLETED
    assert bridge.approval_calls == ["approved"]
    assert bridge.execute_calls == ["step-after-approval"]
    assert task.metadata.get("approval_request_id") is None
    assert task.metadata.get("approval_managed") is None
    assert runtime.started is True
    assert runtime.completed is True
    assert runtime.failed is None


def test_approved_task_step_failure_marks_agent_runtime_failed():
    task = Task(
        id="task-approval-failure",
        goal="run controlled action",
    )
    task.mark_started()
    task.mark_waiting_approval("req-456")
    task.metadata["approval_request_id"] = "req-456"
    task.metadata["approval_managed"] = True
    task.metadata["current_step"] = 0
    task.metadata["current_step_id"] = "step-approval"

    plan = FakePlan(
        FakePlanningStep("step-approval"),
        FakePlanningStep("step-after-approval"),
    )
    planning = FakeApprovalPlanningService(plan)
    bridge = FakeApprovalBridge([
        FakeExecutionResult(False, "controlled step failed"),
    ])
    runtime = FakeAgentRuntime()

    worker = _build_approval_worker(
        task,
        planning,
        bridge,
        runtime,
    )

    worker.resume_approved_task(task.id, "approved")

    assert task.status == TaskStatus.FAILED
    assert task.error == "controlled step failed"
    assert runtime.started is True
    assert runtime.completed is False
    assert runtime.failed == "controlled step failed"

def test_approval_denial_cancels_waiting_task_without_worker_exception():
    task = Task(
        id="task-approval-denied",
        goal="run controlled action",
    )
    task.mark_started()
    task.mark_waiting_approval("req-denied")

    runtime = FakeAgentRuntime()
    bridge = FakeApprovalBridge(
        [],
        approval_success=False,
    )

    worker = _build_approval_worker(
        task,
        FakeApprovalPlanningService(
            FakePlan(FakePlanningStep("unused"))
        ),
        bridge,
        runtime,
    )

    worker.resume_approved_task(task.id, "denied")

    assert task.status == TaskStatus.CANCELLED
    assert bridge.approval_calls == ["denied"]
    assert runtime.started is False
    assert runtime.failed is None



def test_approved_task_rejects_saved_step_mismatch_and_fails_runtime():
    task = Task(
        id="task-approval-step-mismatch",
        goal="run controlled action",
    )
    task.mark_started()
    task.mark_waiting_approval("req-mismatch")
    task.metadata["approval_request_id"] = "req-mismatch"
    task.metadata["approval_managed"] = True
    task.metadata["current_step"] = 0
    task.metadata["current_step_id"] = "saved-step"

    plan = FakePlan(
        FakePlanningStep("different-step"),
    )
    planning = FakeApprovalPlanningService(plan)
    bridge = FakeApprovalBridge([])
    runtime = FakeAgentRuntime()

    worker = _build_approval_worker(
        task,
        planning,
        bridge,
        runtime,
    )

    worker.resume_approved_task(task.id, "approved")

    assert task.status == TaskStatus.FAILED
    assert task.error == "Resumed plan does not match the saved approval step"
    assert runtime.started is False
    assert runtime.completed is False
    assert runtime.failed == "Resumed plan does not match the saved approval step"



def test_approved_task_fails_when_saved_approval_request_id_is_missing():
    task = Task(
        id="task-approval-missing-request",
        goal="run controlled action",
    )
    task.mark_started()
    task.mark_waiting_approval("req-missing")
    task.metadata.pop("approval_request_id", None)
    task.metadata["approval_managed"] = True
    task.metadata["current_step"] = 0
    task.metadata["current_step_id"] = "step-approval"

    runtime = FakeAgentRuntime()
    bridge = FakeApprovalBridge([])

    worker = _build_approval_worker(
        task,
        FakeApprovalPlanningService(
            FakePlan(FakePlanningStep("step-approval"))
        ),
        bridge,
        runtime,
    )

    worker.resume_approved_task(task.id, "approved")

    assert task.status == TaskStatus.FAILED
    assert task.error == "Saved approval request ID is missing"
    assert bridge.approval_calls == []
    assert runtime.started is False
    assert runtime.failed == "Saved approval request ID is missing"

def test_approved_task_fails_when_saved_step_is_out_of_range():
    task = Task(
        id="task-approval-step-range",
        goal="run controlled action",
    )
    task.mark_started()
    task.mark_waiting_approval("req-range")
    task.metadata["approval_managed"] = True
    task.metadata["current_step"] = 1
    task.metadata["current_step_id"] = "step-missing"

    runtime = FakeAgentRuntime()
    bridge = FakeApprovalBridge([])

    worker = _build_approval_worker(
        task,
        FakeApprovalPlanningService(
            FakePlan(FakePlanningStep("step-only"))
        ),
        bridge,
        runtime,
    )

    worker.resume_approved_task(task.id, "approved")

    assert task.status == TaskStatus.FAILED
    assert task.error == "Saved task step is outside the resumed plan"
    assert bridge.approval_calls == []
    assert runtime.started is False
    assert runtime.failed == "Saved task step is outside the resumed plan"

def test_repeated_approval_persists_exact_step_metadata():
    task = Task(
        id="task-repeated-approval",
        goal="run multiple controlled actions",
    )
    task.mark_started()
    task.mark_waiting_approval("req-first")
    task.metadata["approval_request_id"] = "req-first"
    task.metadata["approval_managed"] = True
    task.metadata["current_step"] = 0
    task.metadata["current_step_id"] = "step-first"
    task.metadata["step_tool_name"] = "controlled"
    task.metadata["step_arguments"] = {"value": "first"}

    plan = FakePlan(
        FakePlanningStep(
            "step-first",
            tool_name="controlled",
            arguments=(("value", "first"),),
        ),
        FakePlanningStep(
            "step-second",
            tool_name="controlled",
            arguments=(("value", "second"),),
        ),
    )

    planning = FakeApprovalPlanningService(plan)
    bridge = FakeApprovalBridge([
        FakeExecutionResult(
            False,
            "APPROVAL_REQUIRED: request_id=req-second:tool=controlled",
        ),
    ])
    runtime = FakeAgentRuntime()

    worker = _build_approval_worker(
        task,
        planning,
        bridge,
        runtime,
    )

    worker.resume_approved_task(task.id, "approved")

    assert task.status == TaskStatus.WAITING_APPROVAL
    assert task.metadata["approval_request_id"] == "req-second"
    assert task.metadata["approval_managed"] is True
    assert task.metadata["current_step"] == 1
    assert task.metadata["current_step_id"] == "step-second"
    assert task.metadata["step_tool_name"] == "controlled"
    assert task.metadata["step_arguments"] == {"value": "second"}
    assert bridge.approval_calls == ["approved"]
    assert bridge.execute_calls == ["step-second"]




class OwnerPlanningService:
    def __init__(self, owner):
        self.owner = owner
        self.calls = 0

    def plan(self, goal, agent_context=None):
        self.calls += 1
        raise RuntimeError(f"planned for {self.owner}")


def _account_core(owner):
    return SimpleNamespace(
        execution_planning_service=OwnerPlanningService(owner),
        execution_service=object(),
        execution_bridge=object(),
        tool_decision_service=object(),
        tool_loop=object(),
        agent_orchestrator=None,
        event_bus=SimpleNamespace(publish=lambda event: None),
    )


def test_owned_tasks_resolve_distinct_account_cores_and_restore_worker_services():
    task_a = Task(id="owned-a", goal="task A", owner_id="account-a")
    task_b = Task(id="owned-b", goal="task B", owner_id="account-b")
    original_planner = FakePlanningService()
    cores = {"account-a": _account_core("account-a"),
             "account-b": _account_core("account-b")}
    worker = TaskWorker(
        store=FakeStore(task_a),
        planning_service=original_planner,
        execution_service=object(),
        bridge=object(),
        tool_decision_service=object(),
        tool_loop=object(),
        core_resolver=cores.__getitem__,
    )

    with worker._task_runtime(task_a):
        assert worker.planning_service is cores["account-a"].execution_planning_service
        try:
            worker.planning_service.plan(None)
        except RuntimeError as exc:
            assert str(exc) == "planned for account-a"
        else:
            raise AssertionError("account-a planner was not invoked")
    with worker._task_runtime(task_b):
        assert worker.planning_service is cores["account-b"].execution_planning_service
        try:
            worker.planning_service.plan(None)
        except RuntimeError as exc:
            assert str(exc) == "planned for account-b"
        else:
            raise AssertionError("account-b planner was not invoked")

    assert cores["account-a"].execution_planning_service.calls == 1
    assert cores["account-b"].execution_planning_service.calls == 1
    assert worker.planning_service is original_planner


def test_owned_task_fails_closed_without_account_core_resolver():
    task = Task(id="owned-no-resolver", goal="private task", owner_id="account-a")
    original_planner = FakePlanningService()
    worker = TaskWorker(
        store=FakeStore(task),
        planning_service=original_planner,
        execution_service=object(),
        bridge=object(),
        tool_decision_service=object(),
        tool_loop=object(),
    )

    class RecordingBus:
        def __init__(self):
            self.events = []

        def publish(self, event):
            self.events.append(event)

    recording_bus = RecordingBus()
    worker.event_bus = recording_bus
    worker._execute_task(task)

    assert original_planner is not None
    assert task.status == TaskStatus.FAILED
    assert "without an account Core resolver" in task.error
    assert recording_bus.events == []


def test_owned_task_lifecycle_event_uses_resolved_account_event_bus():
    class RecordingBus:
        def __init__(self):
            self.events = []

        def publish(self, event):
            self.events.append(event)

    task = Task(id="owned-event", goal="private goal", owner_id="member-a")
    account_bus = RecordingBus()
    core = SimpleNamespace(
        execution_planning_service=object(),
        execution_service=object(),
        execution_bridge=object(),
        tool_decision_service=object(),
        tool_loop=None,
        agent_orchestrator=None,
        event_bus=account_bus,
    )
    worker = TaskWorker(
        store=FakeStore(task),
        planning_service=object(),
        execution_service=object(),
        bridge=object(),
        tool_decision_service=object(),
        tool_loop=None,
        core_resolver=lambda owner_id: core,
    )

    with worker._task_runtime(task):
        worker._publish_task_event(task, "task.created", "Task accepted")

    assert len(account_bus.events) == 1
    assert account_bus.events[0].event_type == "task.created"
    assert account_bus.events[0].source == "member-a"
    assert account_bus.events[0].goal == "private goal"


def test_execution_step_events_are_published_to_owner_bus_without_raw_errors():
    class RecordingBus:
        def __init__(self):
            self.events = []

        def publish(self, event):
            self.events.append(event)

    task = Task(id="owned-step", goal="private task", owner_id="member-a")
    account_bus = RecordingBus()
    core = SimpleNamespace(
        execution_planning_service=object(),
        execution_service=object(),
        execution_bridge=object(),
        tool_decision_service=object(),
        tool_loop=None,
        agent_orchestrator=None,
        event_bus=account_bus,
    )
    worker = TaskWorker(
        store=FakeStore(task),
        planning_service=object(),
        execution_service=object(),
        bridge=object(),
        tool_decision_service=object(),
        tool_loop=None,
        core_resolver=lambda owner_id: core,
    )

    with worker._task_runtime(task):
        step = SimpleNamespace(id="step-1", tool_name="file_read")
        worker._publish_execution_step_event(task, step, "started")
        worker._publish_execution_step_event(task, step, "completed")
        worker._publish_execution_step_event(task, step, "failed")

    assert [event.event_type for event in account_bus.events] == [
        "execution.step_started",
        "execution.step_completed",
        "execution.step_failed",
    ]
    assert all(event.source == "member-a" for event in account_bus.events)
    assert account_bus.events[-1].error == "Execution step failed"
    assert "private task" not in str(account_bus.events[-1])

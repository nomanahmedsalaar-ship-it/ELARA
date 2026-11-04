from elara.execution.bridge import ExecutionBridge
from elara.execution.context import ExecutionContext
from elara.execution.feedback import ExecutionFeedback
from elara.execution.plan import ExecutionGoal, ExecutionPlan, ExecutionStep
from elara.execution.plan_validator import ExecutionPlanValidator
from elara.execution.replanning_service import ExecutionReplanningService
from elara.execution.service import ExecutionService
from elara.tools import CalculatorTool, ToolRegistry, ToolExecutor


def make_service(
    replanning_service=None,
    max_replan_attempts=0,
) -> ExecutionService:
    registry = ToolRegistry()
    registry.register(CalculatorTool())

    executor = ToolExecutor(registry)
    bridge = ExecutionBridge(executor)

    return ExecutionService(
        bridge=bridge,
        replanning_service=replanning_service,
        max_replan_attempts=max_replan_attempts,
    )


def test_execution_service_executes_plan():
    service = make_service()

    plan = ExecutionPlan(
        goal=ExecutionGoal(
            description="Calculate 2 + 2",
        ),
        steps=(
            ExecutionStep(
                id="calculate",
                description="Run calculator",
                tool_name="calculator",
                arguments=(("expression", "2 + 2"),),
            ),
        ),
    )

    result = service.execute(plan)

    assert result.state.status.value == "completed"
    assert result.state.completed_steps == ("calculate",)
    assert len(result.results) == 1
    assert result.results[0].success is True
    assert result.results[0].output == "4"
    assert result.context.require("calculate") == result.results[0]


def test_execution_result_exposes_consistent_outcome():
    service = make_service()
    plan = ExecutionPlan(
        goal=ExecutionGoal(description="Calculate"),
        steps=(
            ExecutionStep(
                id="calculate",
                description="Run calculator",
                tool_name="calculator",
                arguments=(("expression", "2 + 2"),),
            ),
        ),
    )

    result = service.execute(plan)
    outcome = result.outcome

    assert outcome.success is True
    assert outcome.status == result.state.status
    assert outcome.completed_steps == result.state.completed_steps
    assert outcome.current_step_id == result.state.current_step_id
    assert outcome.error == result.state.error
    assert outcome.step_results == result.results


def test_execution_service_creates_fresh_context_for_execution():
    service = make_service()

    result = service.execute(
        ExecutionPlan(
            goal=ExecutionGoal(description="Calculate"),
            steps=(
                ExecutionStep(
                    id="calculate",
                    description="Run calculator",
                    tool_name="calculator",
                    arguments=(("expression", "2 + 2"),),
                ),
            ),
        )
    )

    assert isinstance(result.context, ExecutionContext)
    assert result.context.require("calculate") == result.results[0]


def test_execution_service_uses_independent_contexts_for_each_execution():
    service = make_service()

    plan = ExecutionPlan(
        goal=ExecutionGoal(description="Calculate"),
        steps=(
            ExecutionStep(
                id="calculate",
                description="Run calculator",
                tool_name="calculator",
                arguments=(("expression", "2 + 2"),),
            ),
        ),
    )

    first = service.execute(plan)
    second = service.execute(plan)

    assert first.context is not second.context
    assert first.context.require("calculate") == first.results[0]
    assert second.context.require("calculate") == second.results[0]


def test_execution_service_uses_execute_time_context():
    context = ExecutionContext()
    service = make_service()

    result = service.execute(
        ExecutionPlan(
            goal=ExecutionGoal(description="Calculate"),
            steps=(
                ExecutionStep(
                    id="calculate",
                    description="Run calculator",
                    tool_name="calculator",
                    arguments=(("expression", "2 + 2"),),
                ),
            ),
        ),
        context=context,
    )

    assert result.context is context
    assert context.require("calculate") == result.results[0]


def test_execution_service_executes_multiple_steps():
    service = make_service()

    plan = ExecutionPlan(
        goal=ExecutionGoal(
            description="Perform two calculations",
        ),
        steps=(
            ExecutionStep(
                id="first",
                description="First calculation",
                tool_name="calculator",
                arguments=(("expression", "2 + 2"),),
            ),
            ExecutionStep(
                id="second",
                description="Second calculation",
                tool_name="calculator",
                arguments=(("expression", "10 + 5"),),
                depends_on=("first",),
            ),
        ),
    )

    result = service.execute(plan)

    assert result.state.status.value == "completed"
    assert result.state.completed_steps == ("first", "second")
    assert len(result.results) == 2
    assert result.results[0].output == "4"
    assert result.results[1].output == "15"


def test_execution_service_stops_on_failure():
    service = make_service()

    plan = ExecutionPlan(
        goal=ExecutionGoal(
            description="Fail execution",
        ),
        steps=(
            ExecutionStep(
                id="broken",
                description="Invalid calculator call",
                tool_name="calculator",
                arguments=(("expression", 123),),
            ),
        ),
    )

    result = service.execute(plan)

    assert result.state.status.value == "failed"
    assert result.state.current_step_id == "broken"
    assert len(result.results) == 1
    assert result.results[0].success is False
    assert result.context.require("broken") == result.results[0]


def test_execution_service_rejects_empty_plan():
    service = make_service()
    plan = ExecutionPlan(
        goal=ExecutionGoal(description="Empty plan"),
        steps=(),
    )

    try:
        service.execute(plan)
    except ValueError as exc:
        assert str(exc) == "Execution plan must contain at least one step"
    else:
        raise AssertionError("Expected ValueError")


def test_execution_service_rejects_toolless_step():
    service = make_service()
    plan = ExecutionPlan(
        goal=ExecutionGoal(description="Tool-less step"),
        steps=(ExecutionStep(id="step", description="No tool"),),
    )

    try:
        service.execute(plan)
    except ValueError as exc:
        assert str(exc) == "Execution step has no tool: step"
    else:
        raise AssertionError("Expected ValueError")


def test_execution_service_rejects_unknown_dependency():
    service = make_service()
    plan = object.__new__(ExecutionPlan)
    object.__setattr__(plan, "goal", ExecutionGoal(description="Unknown dependency"))
    object.__setattr__(
        plan,
        "steps",
        (
            ExecutionStep(
                id="step",
                description="Unknown dependency",
                tool_name="calculator",
                depends_on=("missing",),
            ),
        ),
    )

    try:
        service.execute(plan)
    except ValueError as exc:
        assert str(exc) == "Step depends on unknown step ids: missing"
    else:
        raise AssertionError("Expected ValueError")


def test_execution_service_rejects_dependency_cycle():
    service = make_service()
    plan = ExecutionPlan(
        goal=ExecutionGoal(description="Dependency cycle"),
        steps=(
            ExecutionStep(
                id="step-a",
                description="Step A",
                tool_name="calculator",
                depends_on=("step-b",),
            ),
            ExecutionStep(
                id="step-b",
                description="Step B",
                tool_name="calculator",
                depends_on=("step-a",),
            ),
        ),
    )

    try:
        service.execute(plan)
    except ValueError as exc:
        assert str(exc) == "Execution plan contains a dependency cycle"
    else:
        raise AssertionError("Expected ValueError")


class RecordingReplanningService:
    def __init__(self, proposed_plans):
        self.proposed_plans = list(proposed_plans)
        self.feedback = []

    def replan(self, goal, previous_feedback: ExecutionFeedback, agent_context=None):
        self.feedback.append(previous_feedback)
        return self.proposed_plans.pop(0)

    def plan(self, goal, execution_feedback=None, agent_context=None):
        self.feedback.append(execution_feedback)
        return self.proposed_plans.pop(0)


def make_calculation_plan(
    step_id: str,
    expression: object,
) -> ExecutionPlan:
    return ExecutionPlan(
        goal=ExecutionGoal(description="Recover calculation"),
        steps=(
            ExecutionStep(
                id=step_id,
                description="Run calculator",
                tool_name="calculator",
                arguments=(("expression", expression),),
            ),
        ),
    )


def test_execution_service_forwards_agent_context_to_replanning():
    from elara.agents.context import AgentExecutionContext

    class ContextRecordingReplanningService(RecordingReplanningService):
        def __init__(self, proposed_plans):
            super().__init__(proposed_plans)
            self.agent_context = None

        def replan(self, goal, previous_feedback, agent_context=None):
            self.agent_context = agent_context
            return self.proposed_plans.pop(0)

    original_plan = make_calculation_plan("broken", 123)
    revised_plan = make_calculation_plan("recovered", "2 + 2")
    replanning_service = ContextRecordingReplanningService([revised_plan])
    service = make_service(replanning_service, max_replan_attempts=1)
    agent_context = AgentExecutionContext(
        agent_name="builder",
        agent_role="software engineer",
        capabilities=("file_edit", "terminal"),
    )

    result = service.execute(original_plan, agent_context=agent_context)

    assert result.state.status.value == "completed"
    assert replanning_service.agent_context == agent_context


def test_execution_service_replans_after_failure_and_executes_successful_plan():
    original_plan = make_calculation_plan("broken", 123)
    revised_plan = make_calculation_plan("recovered", "2 + 2")
    replanning_service = RecordingReplanningService([revised_plan])
    service = make_service(replanning_service, max_replan_attempts=1)

    result = service.execute(original_plan)

    assert result.state.status.value == "completed"
    assert result.state.completed_steps == ("recovered",)
    assert [item.success for item in result.results] == [True]
    assert len(result.attempts) == 2
    assert result.attempts[0].outcome.step_results[0].success is False
    assert result.attempts[1].outcome.step_results[0].success is True
    assert replanning_service.feedback[0].success is False
    assert replanning_service.feedback[0].current_step_id == "broken"
    assert replanning_service.feedback[0].error is not None


def test_execution_service_does_not_replan_successful_execution():
    replanning_service = RecordingReplanningService([])
    service = make_service(replanning_service, max_replan_attempts=1)

    result = service.execute(make_calculation_plan("calculate", "2 + 2"))

    assert result.state.status.value == "completed"
    assert replanning_service.feedback == []


def test_execution_service_default_attempt_limit_does_not_replan():
    replanning_service = RecordingReplanningService([])
    service = make_service(replanning_service)

    result = service.execute(make_calculation_plan("broken", 123))

    assert result.state.status.value == "failed"
    assert replanning_service.feedback == []


def test_execution_service_rejects_invalid_replanned_plan():
    service = make_service()
    original_plan = make_calculation_plan("broken", 123)
    invalid_plan = ExecutionPlan(
        goal=original_plan.goal,
        steps=(ExecutionStep(id="invalid", description="No tool"),),
    )
    replanning_service = ExecutionReplanningService(
        planner=RecordingReplanningService([invalid_plan]),
        validator=ExecutionPlanValidator(),
    )
    service = make_service(replanning_service, max_replan_attempts=1)

    try:
        service.execute(original_plan)
    except ValueError as exc:
        assert str(exc) == "Execution step has no tool: invalid"
    else:
        raise AssertionError("Expected ValueError")


def test_execution_service_enforces_maximum_replan_attempts():
    original_plan = make_calculation_plan("broken", 123)
    revised_plan = make_calculation_plan("still-broken", 123)
    replanning_service = RecordingReplanningService([revised_plan, revised_plan])
    service = make_service(replanning_service, max_replan_attempts=1)

    result = service.execute(original_plan)

    assert result.state.status.value == "failed"
    assert len(replanning_service.feedback) == 1
    assert [item.success for item in result.results] == [False]
    assert len(result.attempts) == 2


def test_execution_service_preserves_original_failure_information_after_replan():
    original_plan = make_calculation_plan("broken", 123)
    revised_plan = make_calculation_plan("recovered", "2 + 2")
    replanning_service = RecordingReplanningService([revised_plan])
    service = make_service(replanning_service, max_replan_attempts=1)

    result = service.execute(original_plan)

    assert result.attempts[0].results[0].success is False
    assert result.attempts[0].results[0].error is not None
    assert result.outcome.step_results[0].success is True
    assert result.attempts[0].outcome.step_results[0].success is False


def test_execution_service_preserves_two_recovery_attempts():
    service = make_service(
        RecordingReplanningService(
            [
                make_calculation_plan("second", 123),
                make_calculation_plan("third", "2 + 2"),
            ]
        ),
        max_replan_attempts=2,
    )

    result = service.execute(make_calculation_plan("first", 123))

    assert len(result.attempts) == 3
    assert [attempt.number for attempt in result.attempts] == [0, 1, 2]
    assert [attempt.outcome.success for attempt in result.attempts] == [
        False,
        False,
        True,
    ]
    assert result.state.completed_steps == ("third",)
    assert len(result.results) == 1
    assert result.results[0].success is True


def test_execution_service_rejects_goal_change_after_multiple_replans():
    goal_a = ExecutionGoal(description="Goal A")
    goal_b = ExecutionGoal(description="Goal B")
    first_plan = make_calculation_plan("first", 123)
    first_plan = ExecutionPlan(goal=goal_a, steps=first_plan.steps)
    second_plan = ExecutionPlan(
        goal=goal_a,
        steps=(
            ExecutionStep(
                id="second",
                description="Second failure",
                tool_name="calculator",
                arguments=(("expression", 123),),
            ),
        ),
    )
    third_plan = ExecutionPlan(
        goal=goal_b,
        steps=(
            ExecutionStep(
                id="third",
                description="Changed goal",
                tool_name="calculator",
                arguments=(("expression", "2 + 2"),),
            ),
        ),
    )
    replanning_service = RecordingReplanningService([second_plan, third_plan])
    service = make_service(replanning_service, max_replan_attempts=2)

    try:
        service.execute(first_plan)
    except ValueError as exc:
        assert str(exc) == "Execution plan goal does not match requested goal"
    else:
        raise AssertionError("Expected ValueError")


def test_execution_service_isolates_reused_step_ids_and_current_references():
    goal = ExecutionGoal(description="Reuse calculation")
    initial_plan = ExecutionPlan(
        goal=goal,
        steps=(
            ExecutionStep(
                id="calculate",
                description="Initial failure",
                tool_name="calculator",
                arguments=(("expression", 123),),
            ),
        ),
    )
    revised_plan = ExecutionPlan(
        goal=goal,
        steps=(
            ExecutionStep(
                id="calculate",
                description="Current calculation",
                tool_name="calculator",
                arguments=(("expression", "2 + 2"),),
            ),
            ExecutionStep(
                id="use-current",
                description="Use current result",
                tool_name="calculator",
                arguments=(("expression", {"$result": "calculate"}),),
                depends_on=("calculate",),
            ),
        ),
    )
    replanning_service = RecordingReplanningService([revised_plan])
    service = make_service(replanning_service, max_replan_attempts=1)

    result = service.execute(initial_plan)

    assert result.attempts[0].results[0].success is False
    assert result.attempts[1].results[0].success is True
    assert result.context.require("calculate") == result.results[0]
    assert result.results[0].output == "4"

def test_execution_service_rejects_negative_replan_attempts():
    try:
        make_service(max_replan_attempts=-1)
    except ValueError as exc:
        assert str(exc) == "max_replan_attempts cannot be negative"
    else:
        raise AssertionError("Expected ValueError")

def test_execution_service_resolves_previous_step_result():
    service = make_service()

    plan = ExecutionPlan(
        goal=ExecutionGoal(
            description="Use previous calculation",
        ),
        steps=(
            ExecutionStep(
                id="first",
                description="Calculate first value",
                tool_name="calculator",
                arguments=(("expression", "6 * 7"),),
            ),
            ExecutionStep(
                id="second",
                description="Use first result",
                tool_name="calculator",
                arguments=(("expression", {"$result": "first"}),),
                depends_on=("first",),
            ),
        ),
    )

    result = service.execute(plan)

    assert result.state.status.value == "completed"
    assert result.state.completed_steps == ("first", "second")
    assert result.results[0].output == "42"
    assert result.results[1].output == "42"

def test_execution_service_verifies_success_criteria():
    service = make_service()

    plan = ExecutionPlan(
        goal=ExecutionGoal(
            description="Calculate 2 + 2",
            success_criteria=("output contains 4",),
        ),
        steps=(
            ExecutionStep(
                id="calculate",
                description="Run calculator",
                tool_name="calculator",
                arguments=(("expression", "2 + 2"),),
            ),
        ),
    )

    result = service.execute(plan)

    assert result.state.status.value == "completed"
    assert result.outcome.success is True


def test_execution_service_fails_when_success_criteria_is_not_satisfied():
    service = make_service()

    plan = ExecutionPlan(
        goal=ExecutionGoal(
            description="Calculate 2 + 2",
            success_criteria=("output contains 100",),
        ),
        steps=(
            ExecutionStep(
                id="calculate",
                description="Run calculator",
                tool_name="calculator",
                arguments=(("expression", "2 + 2"),),
            ),
        ),
    )

    result = service.execute(plan)

    assert result.state.status.value == "failed"
    assert result.state.error is not None
    assert "100" in result.state.error
    assert result.outcome.success is False


def test_execution_service_replans_after_verification_failure():
    original_plan = ExecutionPlan(
        goal=ExecutionGoal(
            description="Calculate the requested value",
            success_criteria=("output contains 100",),
        ),
        steps=(
            ExecutionStep(
                id="wrong",
                description="Calculate wrong value",
                tool_name="calculator",
                arguments=(("expression", "2 + 2"),),
            ),
        ),
    )

    revised_plan = ExecutionPlan(
        goal=original_plan.goal,
        steps=(
            ExecutionStep(
                id="recovered",
                description="Calculate correct value",
                tool_name="calculator",
                arguments=(("expression", "100"),),
            ),
        ),
    )

    replanning_service = RecordingReplanningService([revised_plan])
    service = make_service(
        replanning_service,
        max_replan_attempts=1,
    )

    result = service.execute(original_plan)

    assert result.state.status.value == "completed"
    assert result.state.completed_steps == ("recovered",)
    assert result.results[0].output == "100"

    assert len(result.attempts) == 2
    assert result.attempts[0].outcome.success is False
    assert "100" in result.attempts[0].outcome.error
    assert result.attempts[1].outcome.success is True

    assert len(replanning_service.feedback) == 1
    assert replanning_service.feedback[0].success is False
    assert "100" in replanning_service.feedback[0].error

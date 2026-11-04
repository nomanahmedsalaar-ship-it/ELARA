from elara.execution import (
    ExecutionFeedback,
    ExecutionGoal,
    ExecutionPlan,
    ExecutionPlanValidator,
    ExecutionReplanningService,
    ExecutionStep,
    ExecutionStatus,
)


class RecordingPlanner:
    def __init__(self, plan: ExecutionPlan) -> None:
        self.plan_to_return = plan
        self.goal = None
        self.feedback = None
        self.agent_context = None
        self.calls = 0

    def plan(self, goal, execution_feedback=None, agent_context=None):
        self.calls += 1
        self.goal = goal
        self.feedback = execution_feedback
        self.agent_context = agent_context
        return self.plan_to_return


def make_goal() -> ExecutionGoal:
    return ExecutionGoal(description="Calculate a result")


def make_plan(goal: ExecutionGoal) -> ExecutionPlan:
    return ExecutionPlan(
        goal=goal,
        steps=(
            ExecutionStep(
                id="revised",
                description="Revised calculation",
                tool_name="calculator",
                arguments=(("expression", "2 + 2"),),
            ),
        ),
    )


def make_feedback() -> ExecutionFeedback:
    return ExecutionFeedback(
        success=False,
        status=ExecutionStatus.FAILED,
        current_step_id="calculate",
        error="bad input",
    )


def test_replanning_forwards_agent_context():
    from elara.agents.context import AgentExecutionContext

    goal = make_goal()
    proposed_plan = make_plan(goal)
    planner = RecordingPlanner(proposed_plan)
    service = ExecutionReplanningService(
        planner=planner,
        validator=ExecutionPlanValidator(),
    )
    agent_context = AgentExecutionContext(
        agent_name="builder",
        agent_role="software engineer",
        capabilities=("file_edit", "terminal"),
    )

    result = service.replan(
        goal,
        make_feedback(),
        agent_context=agent_context,
    )

    assert result is proposed_plan
    assert planner.agent_context == agent_context


def test_replanning_passes_previous_feedback_and_returns_new_plan():
    goal = make_goal()
    proposed_plan = make_plan(goal)
    planner = RecordingPlanner(proposed_plan)
    service = ExecutionReplanningService(
        planner=planner,
        validator=ExecutionPlanValidator(),
    )

    result = service.replan(goal, make_feedback())

    assert result is proposed_plan
    assert result.goal == goal
    assert planner.calls == 1
    assert planner.goal == goal
    assert planner.feedback.error == "bad input"


def test_replanning_rejects_invalid_proposed_plan():
    goal = make_goal()
    invalid_plan = ExecutionPlan(
        goal=goal,
        steps=(
            ExecutionStep(
                id="invalid",
                description="No tool",
            ),
        ),
    )
    service = ExecutionReplanningService(
        planner=RecordingPlanner(invalid_plan),
        validator=ExecutionPlanValidator(),
    )

    try:
        service.replan(goal, make_feedback())
    except ValueError as exc:
        assert str(exc) == "Execution step has no tool: invalid"
    else:
        raise AssertionError("Expected ValueError")


def test_replanning_only_proposes_and_does_not_execute():
    goal = make_goal()
    proposed_plan = make_plan(goal)
    planner = RecordingPlanner(proposed_plan)
    service = ExecutionReplanningService(
        planner=planner,
        validator=ExecutionPlanValidator(),
    )

    result = service.replan(goal, make_feedback())

    assert result == proposed_plan
    assert planner.calls == 1

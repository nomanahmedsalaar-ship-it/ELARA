from elara.brain import BrainResponse
from elara.execution import (
    BrainExecutionPlanner,
    ExecutionGoal,
    ExecutionFeedback,
    ExecutionStatus,
)
from elara.tools import ToolCatalog, ToolRegistry


class FakeBrain:
    def __init__(self, content: str):
        self.content = content
        self.request = None

    def generate(self, request):
        self.request = request
        return BrainResponse(
            content=self.content,
            provider="fake",
        )


def test_brain_execution_planner_builds_plan():
    brain = FakeBrain(
        '{"steps":['
        '{"id":"calculate",'
        '"description":"Calculate result",'
        '"tool":"calculator",'
        '"arguments":{"expression":"2 + 2"},'
        '"depends_on":[]}'
        ']}'
    )

    registry = ToolRegistry()

    from elara.tools import CalculatorTool

    registry.register(CalculatorTool())

    planner = BrainExecutionPlanner(
        brain=brain,
        tool_catalog=ToolCatalog(registry),
    )

    goal = ExecutionGoal(
        description="Calculate 2 + 2"
    )

    plan = planner.plan(goal)

    assert plan.goal == goal
    assert len(plan.steps) == 1
    assert plan.steps[0].id == "calculate"
    assert plan.steps[0].tool_name == "calculator"
    assert dict(plan.steps[0].arguments) == {
        "expression": "2 + 2"
    }


def test_brain_execution_planner_includes_tools_and_protocol():
    brain = FakeBrain(
        '{"steps":[]}'
    )

    registry = ToolRegistry()

    from elara.tools import CalculatorTool

    registry.register(CalculatorTool())

    planner = BrainExecutionPlanner(
        brain=brain,
        tool_catalog=ToolCatalog(registry),
    )

    planner.plan(
        ExecutionGoal(description="Calculate 5 + 5")
    )

    assert brain.request is not None
    assert "calculator" in brain.request.tool_context
    assert "execution planning brain" in brain.request.tool_protocol
    assert "Calculate 5 + 5" in brain.request.message


def test_brain_execution_planner_forwards_execution_feedback():
    brain = FakeBrain('{"steps":[]}')
    registry = ToolRegistry()
    from elara.tools import CalculatorTool

    registry.register(CalculatorTool())
    feedback = ExecutionFeedback(
        success=False,
        status=ExecutionStatus.FAILED,
        current_step_id="calculate",
        error="bad input",
    )
    planner = BrainExecutionPlanner(
        brain=brain,
        tool_catalog=ToolCatalog(registry),
    )

    planner.plan(
        ExecutionGoal(description="Recover from calculation failure"),
        execution_feedback=feedback,
    )

    assert brain.request.execution_feedback is feedback
from elara.agents.context import AgentExecutionContext
from elara.execution.brain_planner import BrainExecutionPlanner


def test_brain_execution_planner_includes_agent_context():
    context = AgentExecutionContext(
        agent_name="researcher",
        agent_role="Research agent",
        capabilities=("research", "web_search"),
    )

    assert context.agent_name == "researcher"
    assert context.agent_role == "Research agent"
    assert "research" in context.capabilities
def test_brain_execution_planner_sends_agent_context_to_brain():
    brain = FakeBrain('{"steps":[]}')
    registry = ToolRegistry()

    from elara.tools import CalculatorTool

    registry.register(CalculatorTool())

    planner = BrainExecutionPlanner(
        brain=brain,
        tool_catalog=ToolCatalog(registry),
    )

    agent_context = AgentExecutionContext(
        agent_name="calculator",
        agent_role="Calculation specialist",
        capabilities=("calculate",),
    )

    planner.plan(
        ExecutionGoal(description="Calculate 2 + 2"),
        agent_context=agent_context,
    )

    assert "calculator" in brain.request.message
    assert "Calculation specialist" in brain.request.message
    assert "calculate" in brain.request.message

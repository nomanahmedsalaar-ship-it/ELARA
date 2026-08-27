from elara.execution.bridge import ExecutionBridge
from elara.execution.plan import ExecutionStep
from elara.tools import CalculatorTool, ToolExecutor, ToolRegistry


def make_bridge() -> ExecutionBridge:
    registry = ToolRegistry()
    registry.register(CalculatorTool())

    return ExecutionBridge(
        ToolExecutor(registry)
    )


def test_bridge_executes_step():
    bridge = make_bridge()

    step = ExecutionStep(
        id="calculate",
        description="Calculate 2 + 2",
        tool_name="calculator",
        arguments=(("expression", "2 + 2"),),
    )

    result = bridge.execute(step)

    assert result.success is True
    assert result.output == "4"


def test_bridge_rejects_step_without_tool():
    bridge = make_bridge()

    step = ExecutionStep(
        id="no_tool",
        description="A step without a tool",
    )

    result = bridge.execute(step)

    assert result.success is False
    assert result.error == "Execution step has no tool: no_tool"


def test_bridge_passes_arguments_to_executor():
    bridge = make_bridge()

    step = ExecutionStep(
        id="calculate",
        description="Calculate",
        tool_name="calculator",
        arguments=(("expression", "10 * 5"),),
    )

    result = bridge.execute(step)

    assert result.success is True
    assert result.output == "50"


def test_bridge_handles_unknown_tool():
    bridge = make_bridge()

    step = ExecutionStep(
        id="unknown",
        description="Unknown tool",
        tool_name="does_not_exist",
    )

    result = bridge.execute(step)

    assert result.success is False
    assert result.error == "Unknown tool: does_not_exist"

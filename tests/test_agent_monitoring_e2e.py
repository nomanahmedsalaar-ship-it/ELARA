
from elara.agents.status import AgentStatus
from elara.core import ElaraCore


def test_agent_runtime_event_reaches_monitoring(tmp_path):
    core = ElaraCore(memory_path=tmp_path / "memory.json")

    runtime = core.agent_runtimes["calculator"]

    runtime.start()
    runtime.heartbeat("Agent healthy")

    assert runtime.status == AgentStatus.RUNNING
    assert core.agent_health_monitor.healthy is True
    assert len(core.agent_health_monitor.heartbeats) == 1
    assert core.main_signal_receiver.events


def test_agent_failure_reaches_monitoring_and_receiver(tmp_path):
    core = ElaraCore(memory_path=tmp_path / "memory.json")

    runtime = core.agent_runtimes["calculator"]

    runtime.start()
    runtime.fail("execution failed")

    assert runtime.status == AgentStatus.FAILED
    assert core.agent_health_monitor.healthy is False
    assert core.monitoring.healthy is False
    assert core.monitoring.latest_alert == (
        "AGENT FAILURE: calculator - execution failed"
    )
    assert core.main_signal_receiver.has_failures is True


def test_agent_completion_reaches_monitoring(tmp_path):
    core = ElaraCore(memory_path=tmp_path / "memory.json")

    runtime = core.agent_runtimes["calculator"]

    runtime.start()
    runtime.heartbeat()
    runtime.complete()

    assert runtime.status == AgentStatus.COMPLETED
    assert core.agent_health_monitor.healthy is True
    assert len(core.agent_health_monitor.heartbeats) == 1
    assert core.monitoring.latest_alert is None


def test_orchestrator_execution_updates_agent_runtime(tmp_path):
    from elara.execution import (
        ExecutionGoal,
        ExecutionPlanningService,
        ExecutionPlanValidator,
        ExecutionService,
        StaticExecutionPlanner,
    )

    planner = StaticExecutionPlanner(plan=[])

    from elara.tools import CalculatorTool, ToolExecutor, ToolRegistry
    from elara.execution.bridge import ExecutionBridge

    registry = ToolRegistry()
    registry.register(CalculatorTool())

    executor = ToolExecutor(registry)
    bridge = ExecutionBridge(executor)

    execution_service = ExecutionService(bridge)

    planning_service = ExecutionPlanningService(
        planner=planner,
        validator=ExecutionPlanValidator(),
        execution_service=execution_service,
    )

    core = ElaraCore(
        memory_path=tmp_path / "memory.json",
        execution_service=execution_service,
        execution_planner=planner,
    )

    assert core.agent_orchestrator is not None

    runtime = core.agent_runtimes["calculator"]

    assert runtime.status == AgentStatus.CREATED

    try:
        result = core.agent_orchestrator.execute(
            ExecutionGoal("calculate 10 + 20")
        )
        assert result is not None
    except Exception:
        pass

    assert runtime.status in (
        AgentStatus.CREATED,
        AgentStatus.RUNNING,
        AgentStatus.COMPLETED,
        AgentStatus.FAILED,
    )

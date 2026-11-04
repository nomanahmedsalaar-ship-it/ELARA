
from elara.agents import AgentRuntime, AgentStatus
from elara.core import ElaraCore
from elara.execution import ExecutionGoal


def test_core_creates_agent_runtime_on_shared_signal_bus(tmp_path):
    core = ElaraCore(
        memory_path=tmp_path / "memory.json",
    )

    runtime = core.agent_runtimes["calculator"]

    assert isinstance(runtime, AgentRuntime)
    assert runtime.status == AgentStatus.CREATED
    assert runtime.signal_bus is core.agent_signal_bus


def test_agent_runtime_failure_reaches_core_receiver(tmp_path):
    core = ElaraCore(
        memory_path=tmp_path / "memory.json",
    )

    runtime = core.agent_runtimes["calculator"]

    runtime.start()
    runtime.fail("test failure")

    assert core.main_signal_receiver.has_failures
    assert core.main_signal_receiver.latest_failure is not None
    assert core.main_signal_receiver.latest_failure.message == "test failure"


def test_agent_runtime_heartbeat_reaches_health_monitor(tmp_path):
    core = ElaraCore(
        memory_path=tmp_path / "memory.json",
    )

    runtime = core.agent_runtimes["calculator"]

    runtime.start()
    runtime.heartbeat("healthy")

    assert len(core.agent_health_monitor.heartbeats) == 1
    assert core.agent_health_monitor.heartbeats[0].message == "healthy"
    assert core.agent_health_monitor.healthy is True

import pytest
from unittest.mock import MagicMock

from elara.agents.agent import Agent
from elara.agents.orchestrator import AgentOrchestrator
from elara.agents.registry import AgentRegistry
from elara.agents.signal_bus import AgentSignalBus
from elara.agents.supervisor import SupervisorAgent, Subtask
from elara.execution.goal import ExecutionGoal
from elara.execution.service import ExecutionResult


class MockPlanningService:
    def __init__(self):
        self.call_count = 0

    def plan(self, goal, agent_context=None):
        return MagicMock(
            steps=[
                MagicMock(id="step1", tool_name="file_write"),
                MagicMock(id="step2", tool_name="file_read"),
            ],
            orchestrator=None,
        )

    def execute(self, goal, agent_context=None):
        return ExecutionResult(
            state=type("ExecutionState", (), {
                "status": type("ExecutionStatus", (), {"value": "completed"})(),
                "completed_steps": ["step1", "step2"],
                "error": None,
            })(),
            results=(MagicMock(success=True, output="Done"),),
            outcome=type("ExecutionOutcome", (), {
                "success": True,
                "error": None,
            })(),
        )


def test_supervisor_agent_creation() -> None:
    supervisor = SupervisorAgent()
    assert supervisor.name == "Supervisor"
    assert supervisor.role == "Orchestrates multi-agent task execution"
    assert "planning" in supervisor.capabilities


def test_supervisor_agent_register_specialist() -> None:
    supervisor = SupervisorAgent()
    specialist = Agent(name="FileAgent", role="File operations", capabilities=("file_read", "file_write"))

    supervisor.register_specialist(specialist)

    assert "FileAgent" in supervisor._specialists
    assert supervisor._specialists["FileAgent"] == specialist


def test_supervisor_agent_decompose_file_goal() -> None:
    supervisor = SupervisorAgent()
    goal = ExecutionGoal(description="Create a file and write hello world", capabilities=())

    subtasks = supervisor.decompose_goal(goal)

    assert len(subtasks) >= 1
    assert any(st.assigned_agent == "FileAgent" for st in subtasks)


def test_supervisor_agent_decompose_code_goal() -> None:
    supervisor = SupervisorAgent()
    goal = ExecutionGoal(description="Write a Python function to calculate fibonacci", capabilities=())

    subtasks = supervisor.decompose_goal(goal)

    assert len(subtasks) >= 1
    assert any(st.assigned_agent == "CodeAgent" for st in subtasks)


def test_supervisor_agent_decompose_research_goal() -> None:
    supervisor = SupervisorAgent()
    goal = ExecutionGoal(description="Research the latest Python async patterns", capabilities=())

    subtasks = supervisor.decompose_goal(goal)

    assert len(subtasks) >= 1
    assert any(st.assigned_agent == "ResearchAgent" for st in subtasks)


def test_supervisor_agent_decompose_terminal_goal() -> None:
    supervisor = SupervisorAgent()
    goal = ExecutionGoal(description="Run the command ls -la in terminal", capabilities=())

    subtasks = supervisor.decompose_goal(goal)

    assert len(subtasks) >= 1
    assert any(st.assigned_agent == "TerminalAgent" for st in subtasks)


def test_supervisor_agent_decompose_default_general() -> None:
    supervisor = SupervisorAgent()
    goal = ExecutionGoal(description="Do something completely different", capabilities=())

    subtasks = supervisor.decompose_goal(goal)

    assert len(subtasks) == 1
    assert subtasks[0].assigned_agent == "GeneralAgent"


def test_subtask_dataclass() -> None:
    subtask = Subtask(
        id="test_1",
        description="Test subtask",
        assigned_agent="TestAgent",
        dependencies=("dep1", "dep2"),
        required_capabilities=("cap1", "cap2"),
    )

    assert subtask.id == "test_1"
    assert subtask.description == "Test subtask"
    assert subtask.assigned_agent == "TestAgent"
    assert subtask.dependencies == ("dep1", "dep2")
    assert subtask.required_capabilities == ("cap1", "cap2")
    assert subtask.status == "pending"
    assert subtask.result is None
    assert subtask.error is None


def test_supervisor_agent_register_and_get_specialist() -> None:
    supervisor = SupervisorAgent()
    agent = Agent(name="TestAgent", role="Test", capabilities=("test",))

    supervisor.register_specialist(agent)

    assert supervisor._specialists["TestAgent"] == agent


def test_supervisor_agent_set_orchestrator() -> None:
    supervisor = SupervisorAgent()
    orchestrator = MagicMock(spec=AgentOrchestrator)

    supervisor.set_orchestrator(orchestrator)

    assert supervisor._orchestrator == orchestrator


def test_supervisor_agent_set_signal_bus() -> None:
    supervisor = SupervisorAgent()
    bus = AgentSignalBus()

    supervisor.set_signal_bus(bus)

    assert supervisor._signal_bus == bus


def test_supervisor_agent_get_subtask_status() -> None:
    supervisor = SupervisorAgent()
    goal = ExecutionGoal(description="Create a file", capabilities=())
    supervisor.decompose_goal(goal)

    subtask_id = list(supervisor._subtasks.keys())[0]
    subtask = supervisor.get_subtask_status(subtask_id)

    assert subtask is not None
    assert subtask.id == subtask_id


def test_supervisor_agent_get_all_subtasks() -> None:
    supervisor = SupervisorAgent()
    goal = ExecutionGoal(description="Create a file and then read it", capabilities=())
    supervisor.decompose_goal(goal)

    all_subtasks = supervisor.get_all_subtasks()

    assert len(all_subtasks) >= 1
    assert all(isinstance(st, Subtask) for st in all_subtasks)

from elara.agents.agent import Agent
from elara.agents.router import AgentRouter
from elara.execution.goal import ExecutionGoal


def test_file_edit_phrase_routes_to_computer():
    router = AgentRouter(
        agents=(
            Agent(
                name="computer",
                role="Computer specialist",
                capabilities=("terminal", "computer", "file_read", "file_edit"),
            ),
        )
    )

    goal = ExecutionGoal(
        "Please edit the file and replace the old text."
    )

    agent = router.select(goal)

    assert agent.name == "computer"


def test_file_read_phrase_routes_to_computer():
    router = AgentRouter(
        agents=(
            Agent(
                name="computer",
                role="Computer specialist",
                capabilities=("file_read", "file_edit"),
            ),
        )
    )

    goal = ExecutionGoal(
        "Please read the file and show me its contents."
    )

    agent = router.select(goal)

    assert agent.name == "computer"

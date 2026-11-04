from elara.agents.agent import Agent
from elara.execution.goal import ExecutionGoal


class AgentRouter:
    def __init__(self, agents: tuple[Agent, ...] = ()) -> None:
        self.agents = agents

    def select(self, goal: ExecutionGoal) -> Agent:
        if not self.agents:
            raise RuntimeError("No agents registered")

        matches = [
            agent
            for agent in self.agents
            if agent.can_handle(goal)
        ]

        if not matches:
            raise RuntimeError(
                f"No agent can handle goal: {goal.description}"
            )

        return max(
            matches,
            key=lambda agent: agent.capability_score(goal),
        )

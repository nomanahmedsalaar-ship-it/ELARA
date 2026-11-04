from elara.agents.agent import Agent


class AgentRegistry:
    def __init__(self) -> None:
        self._agents: dict[str, Agent] = {}

    def register(self, agent: Agent) -> None:
        key = agent.name.strip().lower()

        if key in self._agents:
            raise ValueError(
                f"Agent already registered: {agent.name}"
            )

        self._agents[key] = agent

    def get(self, name: str) -> Agent | None:
        return self._agents.get(name.strip().lower())

    def list(self) -> tuple[Agent, ...]:
        return tuple(self._agents.values())

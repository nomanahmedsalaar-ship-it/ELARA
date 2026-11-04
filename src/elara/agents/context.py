from dataclasses import dataclass


@dataclass(frozen=True)
class AgentExecutionContext:
    agent_name: str
    agent_role: str
    capabilities: tuple[str, ...] = ()

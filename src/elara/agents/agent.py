from dataclasses import dataclass

from elara.execution.goal import ExecutionGoal


@dataclass(frozen=True)
class Agent:
    name: str
    role: str
    capabilities: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValueError("Agent name cannot be empty")

        if not self.role.strip():
            raise ValueError("Agent role cannot be empty")

        if any(not capability.strip() for capability in self.capabilities):
            raise ValueError(
                "Agent capabilities cannot contain empty values"
            )

    def can_handle(self, goal: ExecutionGoal) -> bool:
        if not goal.description.strip():
            return False

        if not self.capabilities:
            return False

        goal_text = goal.description.lower()

        return any(
            capability.lower() in goal_text
            for capability in self.capabilities
        )

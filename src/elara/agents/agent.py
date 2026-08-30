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

    def capability_score(self, goal: ExecutionGoal) -> int:
        """Return the number of capabilities matched by the goal."""
        if not goal.description.strip():
            return 0

        if not self.capabilities:
            return 0

        agent_capabilities = {
            capability.strip().lower()
            for capability in self.capabilities
        }

        if goal.capabilities:
            requested_capabilities = {
                capability.strip().lower()
                for capability in goal.capabilities
            }

            return len(
                agent_capabilities & requested_capabilities
            )

        goal_text = goal.description.lower()

        return sum(
            1
            for capability in self.capabilities
            if capability.lower() in goal_text
        )

    def can_handle(self, goal: ExecutionGoal) -> bool:
        return self.capability_score(goal) > 0

from dataclasses import dataclass

from elara.execution.goal import ExecutionGoal


_CAPABILITY_ALIASES: dict[str, tuple[str, ...]] = {
    "file_read": (
        "file_read",
        "file read",
        "read file",
        "read the file",
        "open file",
        "open the file",
        "show file",
        "show the file",
    ),
    "file_edit": (
        "file_edit",
        "file edit",
        "edit file",
        "edit the file",
        "edit ",
        "modify file",
        "modify the file",
        "modify ",
        "change file",
        "change the file",
    ),
    "file_delete": (
        "file_delete",
        "file delete",
        "delete file",
        "delete the file",
        "remove file",
        "remove the file",
    ),
    "file_move": (
        "file_move",
        "file move",
        "move file",
        "move the file",
        "rename file",
        "rename the file",
    ),
    "terminal": (
        "terminal",
        "command",
        "run command",
        "execute command",
        "powershell",
    ),
    "computer": (
        "computer",
    ),
    "system": (
        "system",
    ),
    "calculate": (
        "calculate",
        "calculation",
        "calculator",
        "solve",
    ),
}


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

        score = 0

        for capability in agent_capabilities:
            aliases = _CAPABILITY_ALIASES.get(
                capability,
                (capability,),
            )

            if any(alias in goal_text for alias in aliases):
                score += 1

        return score

    def can_handle(self, goal: ExecutionGoal) -> bool:
        return self.capability_score(goal) > 0


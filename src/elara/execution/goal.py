from dataclasses import dataclass


@dataclass(frozen=True)
class ExecutionGoal:
    description: str
    success_criteria: tuple[str, ...] = ()
    capabilities: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.description.strip():
            raise ValueError("Goal description cannot be empty")

        if any(not criterion.strip() for criterion in self.success_criteria):
            raise ValueError("Success criteria cannot contain empty values")

        if any(not capability.strip() for capability in self.capabilities):
            raise ValueError("Capabilities cannot contain empty values")

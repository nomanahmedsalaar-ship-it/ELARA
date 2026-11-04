from dataclasses import dataclass
from typing import Any

from elara.execution.goal import ExecutionGoal


@dataclass(frozen=True)
class ExecutionStep:
    id: str
    description: str
    tool_name: str | None = None
    arguments: tuple[tuple[str, Any], ...] = ()
    depends_on: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.id.strip():
            raise ValueError("Step id cannot be empty")

        if not self.description.strip():
            raise ValueError("Step description cannot be empty")

        if self.tool_name is not None and not self.tool_name.strip():
            raise ValueError("Tool name cannot be empty")

        if any(not dependency.strip() for dependency in self.depends_on):
            raise ValueError("Step dependencies cannot contain empty values")

        argument_names = [name for name, _ in self.arguments]

        if len(argument_names) != len(set(argument_names)):
            raise ValueError("Step argument names must be unique")

        if any(not name.strip() for name in argument_names):
            raise ValueError("Step argument names cannot be empty")


@dataclass(frozen=True)
class ExecutionPlan:
    goal: ExecutionGoal
    steps: tuple[ExecutionStep, ...]

    def __post_init__(self) -> None:
        ids = [step.id for step in self.steps]

        if len(ids) != len(set(ids)):
            raise ValueError("Execution step ids must be unique")

        step_ids = set(ids)

        for step in self.steps:
            unknown_dependencies = set(step.depends_on) - step_ids

            if unknown_dependencies:
                raise ValueError(
                    "Step depends on unknown step ids: "
                    + ", ".join(sorted(unknown_dependencies))
                )

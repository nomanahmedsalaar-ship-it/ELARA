from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ToolParameter:
    name: str
    type: str
    description: str = ""
    required: bool = True


@dataclass(frozen=True)
class ToolSchema:
    name: str
    description: str
    parameters: tuple[ToolParameter, ...] = field(default_factory=tuple)

    def validate(self, arguments: dict[str, Any]) -> list[str]:
        errors: list[str] = []

        parameter_map = {
            parameter.name: parameter
            for parameter in self.parameters
        }

        for parameter in self.parameters:
            if parameter.required and parameter.name not in arguments:
                errors.append(
                    f"Missing required argument: {parameter.name}"
                )

        for name in arguments:
            if name not in parameter_map:
                errors.append(f"Unknown argument: {name}")

        return errors

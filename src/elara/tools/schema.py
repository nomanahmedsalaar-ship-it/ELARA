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
                continue

            parameter = parameter_map[name]

            if not self._matches_type(
                arguments[name],
                parameter.type,
            ):
                errors.append(
                    f"Invalid type for argument: {name}; "
                    f"expected {parameter.type}"
                )

        return errors

    @staticmethod
    def _matches_type(value: Any, expected_type: str) -> bool:
        if expected_type == "string":
            return isinstance(value, str)

        if expected_type == "integer":
            return isinstance(value, int) and not isinstance(value, bool)

        if expected_type == "number":
            return (
                isinstance(value, (int, float))
                and not isinstance(value, bool)
            )

        if expected_type == "boolean":
            return isinstance(value, bool)

        return True

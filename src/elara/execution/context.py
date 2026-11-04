from dataclasses import dataclass, field
from typing import Any

from elara.tools.base import ToolResult


@dataclass
class ExecutionContext:
    results: dict[str, ToolResult] = field(default_factory=dict)

    def record(self, step_id: str, result: ToolResult) -> None:
        if not step_id.strip():
            raise ValueError("Step id cannot be empty")

        self.results[step_id] = result

    def get(self, step_id: str) -> ToolResult | None:
        return self.results.get(step_id)

    def require(self, step_id: str) -> ToolResult:
        result = self.get(step_id)

        if result is None:
            raise KeyError(
                f"No execution result found for step: {step_id}"
            )

        return result

    def resolve(self, value: Any) -> Any:
        if isinstance(value, dict):
            if "$result" in value:
                if len(value) != 1 or not self._is_step_id(value["$result"]):
                    raise ValueError(
                        "Execution result reference must contain a step id"
                    )

                return self.require(value["$result"]).output

            return {
                key: self.resolve(item)
                for key, item in value.items()
            }

        if isinstance(value, list):
            return [self.resolve(item) for item in value]

        if isinstance(value, tuple):
            return tuple(self.resolve(item) for item in value)

        return value

    @staticmethod
    def _is_step_id(value: Any) -> bool:
        return isinstance(value, str) and bool(value.strip())

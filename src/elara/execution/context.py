from dataclasses import dataclass, field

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

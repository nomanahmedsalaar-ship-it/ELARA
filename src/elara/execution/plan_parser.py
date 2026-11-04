import json
from typing import Any

from elara.execution.goal import ExecutionGoal
from elara.execution.plan import ExecutionPlan, ExecutionStep


class ExecutionPlanParser:
    def parse(
        self,
        content: str,
        goal: ExecutionGoal,
    ) -> ExecutionPlan:
        if not content.strip():
            raise ValueError("Execution plan response cannot be empty")

        normalized = content.strip()

        if normalized.startswith("```") and normalized.endswith("```"):
            lines = normalized.splitlines()

            if len(lines) < 3:
                raise ValueError("Execution plan response must be valid JSON")

            normalized = "\n".join(lines[1:-1]).strip()

        try:
            data: Any = json.loads(normalized)
        except json.JSONDecodeError as exc:
            raise ValueError(
                "Execution plan response must be valid JSON"
            ) from exc

        if not isinstance(data, dict):
            raise ValueError(
                "Execution plan must be a JSON object"
            )

        raw_steps = data.get("steps")

        if not isinstance(raw_steps, list):
            raise ValueError(
                "Execution plan requires a steps array"
            )

        steps: list[ExecutionStep] = []

        for index, raw_step in enumerate(raw_steps, start=1):
            if not isinstance(raw_step, dict):
                raise ValueError(
                    f"Execution step {index} must be a JSON object"
                )

            step_id = raw_step.get("id")
            description = raw_step.get("description")
            tool_name = raw_step.get("tool")
            raw_arguments = raw_step.get("arguments", {})
            raw_dependencies = raw_step.get("depends_on", [])

            if not isinstance(step_id, str) or not step_id.strip():
                raise ValueError(
                    f"Execution step {index} requires a non-empty id"
                )

            if (
                not isinstance(description, str)
                or not description.strip()
            ):
                raise ValueError(
                    f"Execution step {step_id} requires a non-empty description"
                )

            if tool_name is not None and (
                not isinstance(tool_name, str)
                or not tool_name.strip()
            ):
                raise ValueError(
                    f"Execution step {step_id} has an invalid tool"
                )

            if not isinstance(raw_arguments, dict):
                raise ValueError(
                    f"Execution step {step_id} arguments must be an object"
                )

            if not isinstance(raw_dependencies, list):
                raise ValueError(
                    f"Execution step {step_id} depends_on must be an array"
                )

            if any(
                not isinstance(dependency, str)
                or not dependency.strip()
                for dependency in raw_dependencies
            ):
                raise ValueError(
                    f"Execution step {step_id} has invalid dependencies"
                )

            steps.append(
                ExecutionStep(
                    id=step_id.strip(),
                    description=description.strip(),
                    tool_name=(
                        tool_name.strip()
                        if isinstance(tool_name, str)
                        else None
                    ),
                    arguments=tuple(raw_arguments.items()),
                    depends_on=tuple(
                        dependency.strip()
                        for dependency in raw_dependencies
                    ),
                )
            )

        return ExecutionPlan(
            goal=goal,
            steps=tuple(steps),
        )

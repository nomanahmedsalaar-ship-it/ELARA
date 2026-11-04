from elara.execution.plan import ExecutionPlan
from typing import Any


class ExecutionPlanValidator:
    def validate(self, plan: ExecutionPlan) -> list[str]:
        errors: list[str] = []

        if not plan.steps:
            errors.append("Execution plan must contain at least one step")

        step_ids = [step.id for step in plan.steps]

        if len(step_ids) != len(set(step_ids)):
            errors.append("Execution step ids must be unique")

        known_ids = set(step_ids)

        for step in plan.steps:
            if step.tool_name is None:
                errors.append(
                    f"Execution step has no tool: {step.id}"
                )

            for dependency in step.depends_on:
                if dependency not in known_ids:
                    errors.append(
                        f"Step depends on unknown step ids: {dependency}"
                    )

            if step.id in step.depends_on:
                errors.append(
                    f"Execution step cannot depend on itself: {step.id}"
                )

            for reference in self._result_references(step.arguments):
                if reference is None:
                    errors.append(
                        "Execution step result reference must contain "
                        f"a step id: {step.id}"
                    )
                    continue

                if reference not in known_ids:
                    errors.append(
                        "Execution step references unknown result step id: "
                        f"{reference}"
                    )
                elif reference not in step.depends_on:
                    errors.append(
                        "Execution step result reference must depend on: "
                        f"{reference}"
                    )

        errors.extend(self._validate_cycles(plan))

        return errors

    @classmethod
    def _result_references(cls, value: Any):
        if isinstance(value, dict):
            if "$result" in value:
                if len(value) != 1:
                    yield None
                else:
                    reference = value["$result"]
                    yield reference if cls._is_step_id(reference) else None
                return

            for item in value.values():
                yield from cls._result_references(item)
            return

        if isinstance(value, (list, tuple)):
            for item in value:
                yield from cls._result_references(item)

    @staticmethod
    def _is_step_id(value: Any) -> bool:
        return isinstance(value, str) and bool(value.strip())

    @staticmethod
    def _validate_cycles(plan: ExecutionPlan) -> list[str]:
        dependencies = {
            step.id: set(step.depends_on)
            for step in plan.steps
        }

        visiting: set[str] = set()
        visited: set[str] = set()
        errors: list[str] = []

        def visit(step_id: str) -> bool:
            if step_id in visiting:
                return True

            if step_id in visited:
                return False

            visiting.add(step_id)

            for dependency in dependencies.get(step_id, set()):
                if dependency == step_id:
                    continue

                if dependency in dependencies and visit(dependency):
                    return True

            visiting.remove(step_id)
            visited.add(step_id)

            return False

        for step_id in dependencies:
            if visit(step_id):
                errors.append(
                    "Execution plan contains a dependency cycle"
                )
                break

        return errors

    def validate_or_raise(self, plan: ExecutionPlan) -> None:
        errors = self.validate(plan)

        if errors:
            raise ValueError("; ".join(errors))

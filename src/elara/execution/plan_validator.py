from elara.execution.plan import ExecutionPlan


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

        return errors

    def validate_or_raise(self, plan: ExecutionPlan) -> None:
        errors = self.validate(plan)

        if errors:
            raise ValueError("; ".join(errors))

from dataclasses import dataclass

from elara.execution.goal import ExecutionGoal
from elara.execution.outcome import ExecutionOutcome
from elara.execution.state import ExecutionStatus


@dataclass(frozen=True)
class ExecutionVerificationResult:
    verified: bool
    reason: str | None = None


class ExecutionVerifier:
    def verify(
        self,
        goal: ExecutionGoal,
        outcome: ExecutionOutcome,
    ) -> ExecutionVerificationResult:
        if outcome.status != ExecutionStatus.COMPLETED:
            return ExecutionVerificationResult(
                verified=False,
                reason=f"Execution failed with status: {outcome.status.value}",
            )

        if not goal.success_criteria:
            return ExecutionVerificationResult(
                verified=True,
            )

        final_output = outcome.step_results[-1].output if outcome.step_results else None
        output = final_output or ""

        for criterion in goal.success_criteria:
            normalized = criterion.strip()

            if normalized.lower().startswith("output contains "):
                expected = normalized[len("output contains "):].strip()

                if expected not in output:
                    return ExecutionVerificationResult(
                        verified=False,
                        reason=f"Success criterion not satisfied: output contains {expected}",
                    )
                continue

            return ExecutionVerificationResult(
                verified=False,
                reason=f"Unsupported success criterion: {criterion}",
            )

        return ExecutionVerificationResult(
            verified=True,
        )

from dataclasses import dataclass

from elara.execution import ExecutionGoal


@dataclass(frozen=True)
class TaskRoute:
    task_type: str
    goal: ExecutionGoal | None = None


class TaskRouter:
    EXECUTION_TASK_TYPES = frozenset(
        {
            "execution",
            "agent_execution",
        }
    )

    def route(
        self,
        message: str,
        task_type: str,
        capabilities: tuple[str, ...] = (),
    ) -> TaskRoute:
        if not message.strip():
            raise ValueError("Message cannot be empty")

        normalized = task_type.strip().lower()

        if normalized in self.EXECUTION_TASK_TYPES:
            return TaskRoute(
                task_type="execution",
                goal=ExecutionGoal(
                    message.strip(),
                    capabilities=capabilities,
                ),
            )

        return TaskRoute(
            task_type=normalized or "normal_chat",
        )

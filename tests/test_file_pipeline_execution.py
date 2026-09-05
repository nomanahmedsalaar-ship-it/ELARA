from pathlib import Path

from elara.execution.bridge import ExecutionBridge
from elara.execution.plan import ExecutionGoal, ExecutionPlan, ExecutionStep
from elara.execution.service import ExecutionService
from elara.tools import (
    FileEditTool,
    FileReadTool,
    ToolExecutor,
    ToolRegistry,
)


def make_file_service(workspace: Path) -> ExecutionService:
    registry = ToolRegistry()
    registry.register(FileReadTool(workspace=workspace))
    registry.register(FileEditTool(workspace=workspace))

    return ExecutionService(
        bridge=ExecutionBridge(
            ToolExecutor(registry)
        )
    )


def test_execution_service_reads_then_edits_file(tmp_path: Path):
    source = tmp_path / "source.txt"
    target = tmp_path / "copy.txt"

    source.write_text(
        "ELARA file pipeline\n",
        encoding="utf-8",
    )

    service = make_file_service(tmp_path)

    plan = ExecutionPlan(
        goal=ExecutionGoal(
            description="Read a file and write its content to another file",
        ),
        steps=(
            ExecutionStep(
                id="read",
                description="Read source file",
                tool_name="file_read",
                arguments=(
                    ("path", "source.txt"),
                ),
            ),
            ExecutionStep(
                id="write",
                description="Write the read content to target file",
                tool_name="file_edit",
                arguments=(
                    ("path", "copy.txt"),
                    ("content", {"$result": "read"}),
                ),
                depends_on=("read",),
            ),
        ),
    )

    result = service.execute(plan)

    assert result.state.status.value == "completed"
    assert result.state.completed_steps == ("read", "write")
    assert len(result.results) == 2

    assert result.results[0].success is True
    assert result.results[0].output == "ELARA file pipeline\n"

    assert result.results[1].success is True

    assert target.exists()
    assert target.read_text(encoding="utf-8") == "ELARA file pipeline\n"

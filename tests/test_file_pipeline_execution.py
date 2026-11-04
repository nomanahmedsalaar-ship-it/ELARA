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
from elara.tools.approval_manager import ApprovalManager


def make_file_service(workspace: Path) -> ExecutionService:
    registry = ToolRegistry()
    registry.register(FileReadTool(workspace=workspace))
    registry.register(FileEditTool(workspace=workspace))

    approval_manager = ApprovalManager()
    return ExecutionService(
        bridge=ExecutionBridge(
            ToolExecutor(registry),
            approval_manager=approval_manager,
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

    # Execute the plan — file_read succeeds, file_edit needs approval
    result = service.execute(plan)

    # The file_read step should have succeeded
    assert result.results[0].success is True
    assert result.results[0].output == "ELARA file pipeline\n"

    # The file_edit step should be blocked by approval gate
    assert result.results[1].success is False
    assert result.results[1].error.startswith("APPROVAL_REQUIRED:")

    # Overall plan status should reflect the blocked step
    assert result.state.status.value != "completed"

    # Provide approval for the pending file_edit
    bridge = service.bridge
    approval_result = bridge.provide_approval("YES")
    assert approval_result.success is True
    assert approval_result.output == "File written successfully: copy.txt"

    assert target.exists()
    assert target.read_text(encoding="utf-8") == "ELARA file pipeline\n"

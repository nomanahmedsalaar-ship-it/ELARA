from pathlib import Path

from elara.tools import (
    FileEditTool,
    FileReadTool,
    ToolDecision,
    ToolDecisionRunner,
    ToolDecisionValidator,
    ToolExecutor,
    ToolRegistry,
)
from elara.tools.approval_manager import ApprovalManager


def make_runner(workspace: Path) -> ToolDecisionRunner:
    registry = ToolRegistry()
    registry.register(FileEditTool(workspace=workspace))

    approval_manager = ApprovalManager()
    validator = ToolDecisionValidator(registry)
    executor = ToolExecutor(registry)

    return ToolDecisionRunner(
        validator=validator,
        executor=executor,
        approval_manager=approval_manager,
    )


def test_runner_executes_file_edit_decision(tmp_path: Path):
    runner = make_runner(tmp_path)

    result = runner.run(
        ToolDecision(
            action="tool",
            tool_name="file_edit",
            arguments={
                "path": "example.py",
                "content": "print('hello')\n",
            },
        )
    )

    # First call returns APPROVAL_REQUIRED
    assert result.success is False
    assert result.error.startswith("APPROVAL_REQUIRED:")

    # Provide approval and execute
    approval_result = runner.provide_approval("YES")
    assert approval_result.success is True
    assert (tmp_path / "example.py").read_text(encoding="utf-8") == "print('hello')\n"


def test_runner_rejects_file_edit_outside_workspace(tmp_path: Path):
    runner = make_runner(tmp_path)

    result = runner.run(
        ToolDecision(
            action="tool",
            tool_name="file_edit",
            arguments={
                "path": "../outside.py",
                "content": "secret",
            },
        )
    )

    # First call returns APPROVAL_REQUIRED
    assert result.success is False
    assert result.error.startswith("APPROVAL_REQUIRED:")

    # Provide approval and execute — still blocked by workspace check
    approval_result = runner.provide_approval("YES")
    assert approval_result.success is False
    assert approval_result.error == "File path is outside the ELARA workspace"

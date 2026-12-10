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


def test_runner_blocks_file_edit_without_guardian_approval(tmp_path: Path):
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

    # Controlled writes fail closed until Guardian-backed approval is wired.
    assert result.success is False
    assert result.error.startswith("CONTROLLED_ACTION_BLOCKED:")
    assert not (tmp_path / "example.py").exists()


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

    # The approval gate blocks the action before any filesystem write.
    assert result.success is False
    assert result.error.startswith("CONTROLLED_ACTION_BLOCKED:")
    assert not (tmp_path.parent / "outside.py").exists()

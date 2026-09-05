from pathlib import Path

from elara.tools import (
    FileEditTool,
    ToolDecision,
    ToolDecisionRunner,
    ToolDecisionValidator,
    ToolExecutor,
    ToolRegistry,
)


def make_runner(workspace: Path) -> ToolDecisionRunner:
    registry = ToolRegistry()
    registry.register(FileEditTool(workspace=workspace))

    validator = ToolDecisionValidator(registry)
    executor = ToolExecutor(registry)

    return ToolDecisionRunner(
        validator=validator,
        executor=executor,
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

    assert result is not None
    assert result.success is True
    assert (tmp_path / "example.py").read_text(
        encoding="utf-8"
    ) == "print('hello')\n"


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

    assert result is not None
    assert result.success is False
    assert result.error == "File path is outside the ELARA workspace"

from elara.tools import (
    FileEditTool,
    ToolApproval,
    ToolExecutor,
    ToolRegistry,
)


def test_file_edit_requires_explicit_approval(tmp_path):
    registry = ToolRegistry()
    registry.register(FileEditTool(tmp_path))

    executor = ToolExecutor(registry)

    result = executor.execute(
        "file_edit",
        {
            "path": "test.txt",
            "content": "hello",
        },
    )

    assert result.success is False
    assert "CONTROLLED_ACTION_BLOCKED" in result.error
    assert "Guardian-backed human approval is not available" in result.error
    assert not (tmp_path / "test.txt").exists()


def test_file_edit_rejects_hardcoded_tool_approval(tmp_path):
    registry = ToolRegistry()
    registry.register(FileEditTool(tmp_path))

    executor = ToolExecutor(registry)

    approval = ToolApproval(
        tool_name="file_edit",
        approved=True,
    )

    result = executor.execute(
        "file_edit",
        {
            "path": "test.txt",
            "content": "hello",
        },
        approval=approval,
    )

    assert result.success is False
    assert "CONTROLLED_ACTION_BLOCKED" in result.error


def test_model_confirm_argument_does_not_count_as_approval(tmp_path):
    registry = ToolRegistry()
    registry.register(FileEditTool(tmp_path))

    executor = ToolExecutor(registry)

    result = executor.execute(
        "file_edit",
        {
            "path": "test.txt",
            "content": "hello",
            "confirm": True,
        },
    )

    assert result.success is False
    assert "unknown argument: confirm" in result.error.lower()
    assert not (tmp_path / "test.txt").exists()

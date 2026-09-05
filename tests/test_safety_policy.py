from elara.tools import (
    CalculatorTool,
    FileEditTool,
    FileInfoTool,
    FileListTool,
    FileReadTool,
    FileSearchTool,
    TerminalTool,
)
from elara.tools.safety_policy import ToolSafetyPolicy


def test_policy_allows_read_only_tools(tmp_path):
    policy = ToolSafetyPolicy()

    tools = (
        CalculatorTool(),
        FileReadTool(tmp_path),
        FileListTool(tmp_path),
        FileSearchTool(tmp_path),
        FileInfoTool(tmp_path),
    )

    for tool in tools:
        allowed, error = policy.validate(tool, {})

        assert allowed is True
        assert error is None


def test_policy_allows_controlled_file_edit(tmp_path):
    policy = ToolSafetyPolicy()
    tool = FileEditTool(tmp_path)

    allowed, error = policy.validate(
        tool,
        {
            "path": "test.txt",
            "content": "hello",
        },
    )

    assert allowed is True
    assert error is None


def test_policy_rejects_empty_file_edit_arguments(tmp_path):
    policy = ToolSafetyPolicy()
    tool = FileEditTool(tmp_path)

    allowed, error = policy.validate(tool, {})

    assert allowed is False
    assert error == "File edit requires arguments"


def test_policy_allows_valid_terminal_command():
    policy = ToolSafetyPolicy()
    tool = TerminalTool()

    allowed, error = policy.validate(
        tool,
        {"command": "Get-Location"},
    )

    assert allowed is True
    assert error is None


def test_policy_rejects_empty_terminal_command():
    policy = ToolSafetyPolicy()
    tool = TerminalTool()

    allowed, error = policy.validate(
        tool,
        {"command": ""},
    )

    assert allowed is False
    assert error == "Terminal command is required"


def test_policy_rejects_unknown_tool():
    class UnknownTool:
        name = "unknown"

    policy = ToolSafetyPolicy()

    allowed, error = policy.validate(
        UnknownTool(),
        {},
    )

    assert allowed is False
    assert error == "Tool not approved by safety policy: unknown"

from elara.tools.terminal import TerminalTool


def test_terminal_tool_executes_allowed_command():
    tool = TerminalTool()

    result = tool.execute("Get-Date")

    assert result.success is True
    assert result.output


def test_terminal_tool_rejects_command_chaining():
    tool = TerminalTool()

    result = tool.execute("Get-Date; Get-ChildItem")

    assert result.success is False
    assert result.error == "Command contains a blocked operation"


def test_terminal_tool_rejects_destructive_command():
    tool = TerminalTool()

    result = tool.execute("Remove-Item test.txt")

    assert result.success is False
    assert result.error == "Command contains a blocked operation"


def test_terminal_tool_rejects_python_code_execution():
    tool = TerminalTool()

    result = tool.execute('python -c "print(42)"')

    assert result.success is False
    assert result.error == "python -c is not allowed"


def test_terminal_tool_rejects_invalid_empty_command():
    tool = TerminalTool()

    result = tool.execute("   ")

    assert result.success is False
    assert result.error == "Command cannot be empty"


def test_terminal_tool_reports_command_failure():
    tool = TerminalTool()

    result = tool.execute("Get-Content C:\\ELARA\\file_that_does_not_exist.txt")

    assert result.success is False
    assert result.error

def test_terminal_schema_exposes_policy_allowed_commands():
    tool = TerminalTool()

    description = tool.schema.parameters[0].description

    for command in tool.policy._allowed_commands:
        assert command in description

from elara.tools.terminal import TerminalTool
import sys


def _allowed_cmd(name: str) -> str:
    """Map Windows command names to Linux equivalents."""
    mapping = {
        "Get-Date": "date",
        "Get-Location": "pwd",
        "Get-ChildItem": "ls",
        "Get-Content": "cat",
        "Get-Process": "ps",
        "Remove-Item": "rm -rf",
        "Clear-Item": "rm -rf",
    }
    return mapping.get(name, name)


def test_terminal_tool_executes_allowed_command():
    tool = TerminalTool()

    result = tool.execute(_allowed_cmd("Get-Date"))

    # A command allow-list is not authorization to execute.
    assert result.success is False
    assert "daemon approval" in result.error.lower()


def test_terminal_tool_rejects_command_chaining():
    tool = TerminalTool()

    if sys.platform == "win32":
        cmd = "Get-Date; Get-ChildItem"
    else:
        cmd = "date; ls"

    result = tool.execute(cmd)

    assert result.success is False
    assert result.error == "Command contains a blocked operation"


def test_terminal_tool_rejects_destructive_command():
    tool = TerminalTool()

    result = tool.execute(_allowed_cmd("Remove-Item test.txt"))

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

    if sys.platform == "win32":
        cmd = "Get-Content C:\\\\ELARA\\\\file_that_does_not_exist.txt"
    else:
        cmd = "cat /ELARA/file_that_does_not_exist.txt"

    result = tool.execute(cmd)

    assert result.success is False
    assert result.error


def test_terminal_schema_exposes_policy_allowed_commands():
    tool = TerminalTool()

    description = tool.schema.parameters[0].description

    for command in tool.policy._allowed_commands:
        assert command in description


def test_terminal_tool_supports_custom_backend():
    from elara.tools.terminal_backend import DockerBackend

    backend = DockerBackend(image="python:3.14-slim", container="test")
    tool = TerminalTool(backend=backend)

    assert tool.backend.name == "docker"
    assert tool.backend.image == "python:3.14-slim"


def test_terminal_tool_uses_default_platform_backend():
    tool = TerminalTool()

    if sys.platform == "win32":
        assert tool.backend.name == "powershell"
        result = tool.execute("Get-Date")
    else:
        assert tool.backend.name == "bash"
        result = tool.execute("date")

    assert result.success is False
    assert "daemon approval" in result.error.lower()


def test_terminal_tool_custom_policy_rejects_command():
    from elara.tools.terminal_policy import TerminalCommandPolicy

    policy = TerminalCommandPolicy(
        allowed_commands=frozenset({_allowed_cmd("Get-Location")}),
        blocked_patterns=(),
    )
    tool = TerminalTool(policy=policy)

    result = tool.execute(_allowed_cmd("Get-ChildItem"))

    assert result.success is False
    assert "Command not allowed" in result.error


def test_terminal_tool_custom_policy_allows_command():
    from elara.tools.terminal_policy import TerminalCommandPolicy

    policy = TerminalCommandPolicy(
        allowed_commands=frozenset({_allowed_cmd("Get-ChildItem")}),
        blocked_patterns=(),
    )
    tool = TerminalTool(policy=policy)

    result = tool.execute(_allowed_cmd("Get-ChildItem"))

    # A custom allow-list still cannot bypass the Guardian approval boundary.
    assert result.success is False
    assert "daemon approval" in result.error.lower()


def test_docker_backend_has_interface():
    from elara.tools.terminal_backend import DockerBackend

    backend = DockerBackend(image="python:3.14-slim")
    assert backend.name == "docker"
    assert backend.image == "python:3.14-slim"

    result = backend.execute("echo hello")
    assert result.success is False
    assert "not yet implemented" in result.error


def test_ssh_backend_has_interface():
    from elara.tools.terminal_backend import SSHBackend

    backend = SSHBackend(host="example.com", user="admin", port=2222)
    assert backend.name == "ssh"
    assert backend.host == "example.com"
    assert backend.port == 2222

    result = backend.execute("ls")
    assert result.success is False
    assert "not yet implemented" in result.error


def test_powershell_backend_returns_backend_result():
    import sys

    if sys.platform == "win32":
        from elara.tools.terminal_backend import PowerShellBackend

        backend = PowerShellBackend()
        result = backend.execute("Get-Date")
    else:
        from elara.tools.terminal_backend import BashBackend

        backend = BashBackend()
        result = backend.execute("date")

    assert result.success is True
    assert result.output
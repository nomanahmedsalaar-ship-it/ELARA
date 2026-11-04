from elara.tools.terminal_policy import TerminalCommandPolicy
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


def test_policy_allows_safe_inspection_command():
    policy = TerminalCommandPolicy()

    allowed, error = policy.validate(_allowed_cmd("Get-Location"))

    assert allowed is True
    assert error is None


def test_policy_allows_safe_python_module():
    policy = TerminalCommandPolicy()

    if sys.platform == "win32":
        cmd = "python -m py_compile src\\elara\\core\\core.py"
    else:
        cmd = "python -m py_compile src/elara/core/core.py"

    allowed, error = policy.validate(cmd)

    assert allowed is True
    assert error is None


def test_policy_rejects_unknown_python_module():
    policy = TerminalCommandPolicy()

    allowed, error = policy.validate("python -m pip --version")

    assert allowed is False
    assert error == "Python module not allowed: pip"


def test_policy_rejects_python_code_execution():
    policy = TerminalCommandPolicy()

    allowed, error = policy.validate('python -c "print(42)"')

    assert allowed is False
    assert error == "python -c is not allowed"


def test_policy_rejects_unrestricted_python():
    policy = TerminalCommandPolicy()

    allowed, error = policy.validate("python script.py")

    assert allowed is False
    assert error == "Python execution requires an approved module"


def test_policy_rejects_unknown_command():
    policy = TerminalCommandPolicy()

    allowed, error = policy.validate(_allowed_cmd("Remove-Item test.txt"))

    assert allowed is False
    assert error is not None


def test_policy_rejects_command_chaining():
    policy = TerminalCommandPolicy()

    if sys.platform == "win32":
        cmd = "Get-Date; Get-ChildItem"
    else:
        cmd = "date; ls"

    allowed, error = policy.validate(cmd)

    assert allowed is False
    assert error == "Command contains a blocked operation"


def test_policy_rejects_powershell_expression():
    policy = TerminalCommandPolicy()

    if sys.platform == "win32":
        cmd = "Get-ChildItem | Invoke-Expression"
    else:
        cmd = "ls | sh"

    allowed, error = policy.validate(cmd)

    assert allowed is False
    assert error == "Command contains a blocked operation"


def test_policy_rejects_destructive_git_commands():
    policy = TerminalCommandPolicy()

    for command in (
        "git reset --hard",
        "git clean -fd",
        "git push --force",
        "git rebase main",
        "git commit -m test",
        "git add .",
        "git restore .",
    ):
        allowed, error = policy.validate(command)

        assert allowed is False
        assert error == "Git operation is not allowed"


def test_policy_allows_safe_git_read_operations():
    policy = TerminalCommandPolicy()

    for command in (
        "git status",
        "git log --oneline -5",
        "git diff",
    ):
        allowed, error = policy.validate(command)

        assert allowed is True
        assert error is None


def test_terminal_blocks_python_script_execution():
    policy = TerminalCommandPolicy()

    allowed, error = policy.validate(
        "python script.py"
    )

    assert allowed is False
    assert error == "Python execution requires an approved module"


def test_terminal_blocks_python_dash_c_module_execution():
    policy = TerminalCommandPolicy()

    allowed, error = policy.validate(
        "python -m os"
    )

    assert allowed is False
    assert error == "Python module not allowed: os"


def test_terminal_blocks_git_destructive_operation():
    policy = TerminalCommandPolicy()

    for operation in (
        "reset",
        "clean",
        "restore",
        "rm",
    ):
        allowed, error = policy.validate(
            f"git {operation}"
        )

        assert allowed is False
        assert error == "Git operation is not allowed"


def test_terminal_allows_safe_git_read_operation():
    policy = TerminalCommandPolicy()

    allowed, error = policy.validate(
        "git status"
    )

    assert allowed is True
    assert error is None


def test_terminal_blocks_command_chaining_with_whitespace_variants():
    policy = TerminalCommandPolicy()

    if sys.platform == "win32":
        commands = (
            "Get-Date ; Get-Location",
            "Get-Date | Get-Location",
            "Get-Date & Get-Location",
        )
    else:
        commands = (
            "date ; pwd",
            "date | pwd",
            "date & pwd",
        )

    for command in commands:
        allowed, error = policy.validate(command)

        assert allowed is False
        assert error == "Command contains a blocked operation"


def test_terminal_blocks_powershell_subexpression():
    policy = TerminalCommandPolicy()

    if sys.platform == "win32":
        commands = (
            "Get-Date $(Get-Location)",
            "Get-Date ${HOME}",
        )
    else:
        commands = (
            "date $(pwd)",
            "date ${HOME}",
        )

    for command in commands:
        allowed, error = policy.validate(command)

        assert allowed is False
        assert error == "Command contains a blocked operation"


def test_terminal_accepts_case_insensitive_safe_commands():
    policy = TerminalCommandPolicy()

    if sys.platform == "win32":
        commands = (
            "get-date",
            "GET-DATE",
            "Get-Date",
            "gEt-DaTe",
        )
    else:
        commands = (
            "date",
            "DATE",
            "Date",
            "DaTe",
        )

    for command in commands:
        allowed, error = policy.validate(command)

        assert allowed is True
        assert error is None


def test_terminal_accepts_case_insensitive_python_module_flag():
    policy = TerminalCommandPolicy()

    allowed, error = policy.validate(
        "PYTHON -M py_compile test.py"
    )

    assert allowed is True
    assert error is None


def test_terminal_blocks_python_dash_c_case_insensitively():
    policy = TerminalCommandPolicy()

    allowed, error = policy.validate(
        "python -C print(1)"
    )

    assert allowed is False
    assert error == "python -c is not allowed"


def test_terminal_blocks_git_operations_case_insensitively():
    policy = TerminalCommandPolicy()

    allowed, error = policy.validate(
        "git PUSH origin main"
    )

    assert allowed is False
    assert error == "Git operation is not allowed"
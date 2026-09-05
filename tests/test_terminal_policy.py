from elara.tools.terminal_policy import TerminalCommandPolicy


def test_policy_allows_safe_inspection_command():
    policy = TerminalCommandPolicy()

    allowed, error = policy.validate("Get-Location")

    assert allowed is True
    assert error is None


def test_policy_allows_safe_python_module():
    policy = TerminalCommandPolicy()

    allowed, error = policy.validate(
        "python -m py_compile src\\elara\\core\\core.py"
    )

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

    allowed, error = policy.validate("Remove-Item test.txt")

    assert allowed is False
    assert error is not None


def test_policy_rejects_command_chaining():
    policy = TerminalCommandPolicy()

    allowed, error = policy.validate("Get-Date; Get-ChildItem")

    assert allowed is False
    assert error == "Command contains a blocked operation"


def test_policy_rejects_powershell_expression():
    policy = TerminalCommandPolicy()

    allowed, error = policy.validate("Get-ChildItem | Invoke-Expression")

    assert allowed is False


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

    for command in (
        "Get-Date ; Get-Location",
        "Get-Date | Get-Location",
        "Get-Date & Get-Location",
    ):
        allowed, error = policy.validate(command)

        assert allowed is False
        assert error == "Command contains a blocked operation"


def test_terminal_blocks_powershell_subexpression():
    policy = TerminalCommandPolicy()

    for command in (
        "Get-Date $(Get-Location)",
        "Get-Date ${HOME}",
    ):
        allowed, error = policy.validate(command)

        assert allowed is False
        assert error == "Command contains a blocked operation"

def test_terminal_accepts_case_insensitive_safe_commands():
    policy = TerminalCommandPolicy()

    for command in (
        "get-date",
        "GET-DATE",
        "Get-Date",
        "gEt-DaTe",
    ):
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

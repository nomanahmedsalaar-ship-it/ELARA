from __future__ import annotations

import re
import shlex
import sys
from dataclasses import dataclass, field

_LINUX_ALLOWED_COMMANDS = frozenset(
    {
        "pwd",
        "ls",
        "cat",
        "date",
        "ps",
        "systemctl",
        "python",
        "pytest",
        "git",
    }
)

_WINDOWS_ALLOWED_COMMANDS = frozenset(
    {
        "Get-Location",
        "Get-ChildItem",
        "Get-Content",
        "Get-Date",
        "Get-Process",
        "Get-Service",
        "Get-ComputerInfo",
        # PowerShell aliases retained for portable tool/test commands.
        "pwd",
        "ls",
        "cat",
        "date",
        "ps",
        "python",
        "pytest",
        "git",
    }
)

def _default_allowed_commands() -> frozenset:
    """Return platform-appropriate default allowed commands."""
    if sys.platform == "win32":
        return _WINDOWS_ALLOWED_COMMANDS
    return _LINUX_ALLOWED_COMMANDS

_DEFAULT_ALLOWED_PYTHON_MODULES = frozenset(
    {
        "py_compile",
    }
)

_LINUX_BLOCKED_PATTERNS = (
    r"[;&|`]",
    r"\$\(",
    r"\$\{",
    r"\bInvoke-Expression\b",
    r"\bIEX\b",
    r"\bStart-Process\b",
    r"\bRemove-Item\b",
    r"\bClear-Item\b",
    r"\bSet-Content\b",
    r"\bAdd-Content\b",
    r"\bOut-File\b",
    r"\bCopy-Item\b",
    r"\bMove-Item\b",
    r"\bRename-Item\b",
    r"\bStop-Process\b",
    r"\bStop-Service\b",
    r"\bRestart-Service\b",
    r"\bFormat-Volume\b",
    r"\bshutdown\b",
    r"\brestart-computer\b",
    r"\brm\s+-rf\s+/",
    r"\bdd\b",
    r"\bmkfs\b",
    r"\bfdisk\b",
)

_WINDOWS_BLOCKED_PATTERNS = (
    r"[;&|`]",
    r"\$\(",
    r"\$\{",
    r"\bInvoke-Expression\b",
    r"\bIEX\b",
    r"\bStart-Process\b",
    r"\bRemove-Item\b",
    r"\bClear-Item\b",
    r"\bSet-Content\b",
    r"\bAdd-Content\b",
    r"\bOut-File\b",
    r"\bCopy-Item\b",
    r"\bMove-Item\b",
    r"\bRename-Item\b",
    r"\bStop-Process\b",
    r"\bStop-Service\b",
    r"\bRestart-Service\b",
    r"\bFormat-Volume\b",
    r"\bshutdown\b",
    r"\brestart-computer\b",
)

def _default_blocked_patterns() -> tuple:
    """Return platform-appropriate blocked patterns."""
    if sys.platform == "win32":
        return _WINDOWS_BLOCKED_PATTERNS
    return _LINUX_BLOCKED_PATTERNS

_DEFAULT_BLOCKED_GIT_OPERATIONS = (
    "add",
    "apply",
    "branch",
    "cherry-pick",
    "clean",
    "clone",
    "commit",
    "config",
    "fetch",
    "merge",
    "mv",
    "pull",
    "push",
    "rebase",
    "remote",
    "reset",
    "restore",
    "rm",
    "switch",
    "tag",
)


class TerminalCommandPolicy:
    """Validates commands before they are passed to the terminal backend."""

    def __init__(
        self,
        allowed_commands: frozenset | None = None,
        allowed_python_modules: frozenset | None = None,
        blocked_patterns: tuple | None = None,
        blocked_git_operations: tuple | None = None,
    ) -> None:
        self._allowed_commands = allowed_commands or _default_allowed_commands()
        self._allowed_python_modules = (
            allowed_python_modules or _DEFAULT_ALLOWED_PYTHON_MODULES
        )
        self._blocked_patterns = blocked_patterns or _default_blocked_patterns()
        self._blocked_git_operations = (
            blocked_git_operations or _DEFAULT_BLOCKED_GIT_OPERATIONS
        )

    def validate(self, command: str) -> tuple[bool, str | None]:
        command = command.strip()

        if not command:
            return False, "Command cannot be empty"

        for pattern in self._blocked_patterns:
            if re.search(pattern, command, re.IGNORECASE):
                return False, "Command contains a blocked operation"

        parts = command.split()

        if not parts:
            return False, "Command cannot be empty"

        executable = parts[0]
        executable_lower = executable.lower()

        allowed_commands = {
            name.lower(): name
            for name in self._allowed_commands
        }

        if executable_lower not in allowed_commands:
            return False, f"Command not allowed: {executable}"

        canonical_executable = allowed_commands[executable_lower]

        if canonical_executable == "python":
            if "-c" in {part.lower() for part in parts}:
                return False, "python -c is not allowed"

            if len(parts) < 3 or parts[1].lower() != "-m":
                return False, "Python execution requires an approved module"

            module = parts[2]

            if module not in self._allowed_python_modules:
                return False, f"Python module not allowed: {module}"

        if canonical_executable == "pytest" and any(
            token in command.lower()
            for token in (
                "--pdb",
                "--trace",
                "--doctest-glob",
            )
        ):
            return False, "Pytest option is not allowed"

        if canonical_executable == "git":
            if len(parts) < 2:
                return False, "Git operation is required"

            operation = parts[1].lower()

            if operation in self._blocked_git_operations:
                return False, "Git operation is not allowed"

        return True, None


TerminalPolicy = TerminalCommandPolicy
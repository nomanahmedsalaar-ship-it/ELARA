from __future__ import annotations

import re


class TerminalCommandPolicy:
    """Validates commands before they are passed to PowerShell."""

    _allowed_commands = frozenset(
        {
            "Get-Location",
            "Get-ChildItem",
            "Get-Content",
            "Get-Date",
            "Get-Process",
            "Get-Service",
            "Get-ComputerInfo",
            "python",
            "pytest",
            "git",
        }
    )

    _allowed_python_modules = frozenset(
        {
            "py_compile",
        }
    )

    _blocked_patterns = (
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

    _blocked_git_operations = (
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

from __future__ import annotations

import subprocess
import sys
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

from elara.tools.schema import ToolSchema


@dataclass(frozen=True)
class BackendResult:
    success: bool
    output: str
    error: str | None = None


class TerminalBackend(ABC):
    """Abstract base class for terminal execution backends."""

    name: str = ""

    @abstractmethod
    def execute(self, command: str, timeout: int = 30) -> BackendResult:
        """Execute *command* and return a BackendResult."""
        ...


class PowerShellBackend(TerminalBackend):
    name = "powershell"

    def execute(self, command: str, timeout: int = 30) -> BackendResult:
        try:
            completed = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-NonInteractive",
                    "-Command",
                    command,
                ],
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )

            output = (completed.stdout or "").strip()
            error = (completed.stderr or "").strip()

            if completed.returncode != 0:
                return BackendResult(
                    success=False,
                    output=output,
                    error=error or f"Command exited with code {completed.returncode}",
                )

            return BackendResult(
                success=True,
                output=output,
            )

        except subprocess.TimeoutExpired:
            return BackendResult(
                success=False,
                output="",
                error=f"Command timed out after {timeout} seconds",
            )

        except OSError as exc:
            return BackendResult(
                success=False,
                output="",
                error=f"Terminal execution failed: {exc}",
            )


class BashBackend(TerminalBackend):
    name = "bash"

    def execute(self, command: str, timeout: int = 30) -> BackendResult:
        try:
            completed = subprocess.run(
                ["/bin/bash", "-c", command],
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )

            output = (completed.stdout or "").strip()
            error = (completed.stderr or "").strip()

            if completed.returncode != 0:
                return BackendResult(
                    success=False,
                    output=output,
                    error=error or f"Command exited with code {completed.returncode}",
                )

            return BackendResult(
                success=True,
                output=output,
            )

        except subprocess.TimeoutExpired:
            return BackendResult(
                success=False,
                output="",
                error=f"Command timed out after {timeout} seconds",
            )

        except OSError as exc:
            return BackendResult(
                success=False,
                output="",
                error=f"Terminal execution failed: {exc}",
            )


def get_default_backend() -> TerminalBackend:
    """Return the appropriate backend for the current platform."""
    if sys.platform == "win32":
        return PowerShellBackend()
    return BashBackend()


class DockerBackend(TerminalBackend):
    name = "docker"

    def __init__(
        self,
        image: str = "python:3.14-slim",
        container: str | None = None,
        working_dir: str = "/workspace",
    ) -> None:
        self.image = image
        self.container = container
        self.working_dir = working_dir

    def execute(self, command: str, timeout: int = 30) -> BackendResult:
        return BackendResult(
            success=False,
            output="",
            error=(
                "Docker backend is not yet implemented. "
                f"Configured for image={self.image!r}, container={self.container!r}."
            ),
        )


class SSHBackend(TerminalBackend):
    name = "ssh"

    def __init__(
        self,
        host: str,
        user: str,
        key_path: str | None = None,
        port: int = 22,
    ) -> None:
        self.host = host
        self.user = user
        self.key_path = key_path
        self.port = port

    def execute(self, command: str, timeout: int = 30) -> BackendResult:
        return BackendResult(
            success=False,
            output="",
            error=(
                "SSH backend is not yet implemented. "
                f"Configured for {self.user}@{self.host}:{self.port} "
                f"(key={self.key_path!r})."
            ),
        )

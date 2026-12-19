"""Process management tool for ELARA."""

from __future__ import annotations

import os
import signal
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from elara.tools.base import Tool, ToolResult
from elara.tools.schema import ToolParameter, ToolSchema


@dataclass
class ProcessInfo:
    """Information about a managed process."""

    pid: int
    command: str
    started_at: float
    session_id: str
    workdir: str
    returncode: int | None = None
    stdout_path: str | None = None
    stderr_path: str | None = None
    _process: subprocess.Popen | None = field(default=None, repr=False)

    def is_running(self) -> bool:
        if self._process is None:
            return False
        return self._process.poll() is None


class ProcessManageTool(Tool):
    name = "process_manage"
    description = (
        "Manage background processes: start, stop, list, wait, and read output. "
        "All processes are tracked with unique session IDs."
    )

    def __init__(self, workspace: str | Path = ".") -> None:
        self.workspace = Path(workspace).resolve()
        self._processes: dict[str, ProcessInfo] = {}
        self._lock = threading.RLock()

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters=(
                ToolParameter(
                    name="action",
                    type="string",
                    description="Action: start, stop, list, wait, read, kill",
                    required=True,
                ),
                ToolParameter(
                    name="session_id",
                    type="string",
                    description="Unique identifier for the process (required for stop, wait, read, kill)",
                    required=False,
                ),
                ToolParameter(
                    name="command",
                    type="string",
                    description="Command to execute (for start action)",
                    required=False,
                ),
                ToolParameter(
                    name="workdir",
                    type="string",
                    description="Working directory (default: ELARA workspace)",
                    required=False,
                ),
                ToolParameter(
                    name="timeout",
                    type="integer",
                    description="Timeout in seconds (for wait action, default: 60)",
                    required=False,
                ),
                ToolParameter(
                    name="signal",
                    type="string",
                    description="Signal to send for stop/kill (default: SIGTERM, options: SIGTERM, SIGKILL, SIGINT)",
                    required=False,
                ),
                ToolParameter(
                    name="stdout_path",
                    type="string",
                    description="Path to save stdout (optional, for start action)",
                    required=False,
                ),
                ToolParameter(
                    name="stderr_path",
                    type="string",
                    description="Path to save stderr (optional, for start action)",
                    required=False,
                ),
                ToolParameter(
                    name="env",
                    type="object",
                    description="Environment variables as key-value object (for start action)",
                    required=False,
                ),
            ),
        )

    def execute(
        self,
        action: str = "",
        session_id: str = "",
        command: str = "",
        workdir: str = "",
        timeout: int = 60,
        signal: str = "SIGTERM",
        stdout_path: str = "",
        stderr_path: str = "",
        env: dict | None = None,
        **arguments: Any,
    ) -> ToolResult:
        action = action.lower().strip()

        if action == "start":
            return self._start_process(command, workdir, stdout_path, stderr_path, env)
        elif action == "stop":
            return self._stop_process(session_id, signal)
        elif action == "kill":
            return self._kill_process(session_id, signal)
        elif action == "list":
            return self._list_processes()
        elif action == "wait":
            return self._wait_process(session_id, timeout)
        elif action == "read":
            return self._read_output(session_id)
        else:
            return ToolResult(
                success=False,
                output="",
                error=f"Unknown action: {action}. Valid: start, stop, kill, list, wait, read",
            )

    def _start_process(
        self,
        command: str,
        workdir: str,
        stdout_path: str,
        stderr_path: str,
        env: dict | None,
    ) -> ToolResult:
        if not command.strip():
            return ToolResult(success=False, output="", error="Command cannot be empty")

        # Generate session ID
        import uuid

        session_id = str(uuid.uuid4())[:8]

        # Resolve workdir
        if workdir:
            try:
                wd = (self.workspace / workdir).resolve()
                wd.relative_to(self.workspace)
            except (OSError, ValueError):
                return ToolResult(
                    success=False, output="", error="Workdir must be within ELARA workspace"
                )
        else:
            wd = self.workspace

        # Prepare output files
        stdout_file = None
        stderr_file = None
        stdout_path_resolved = None
        stderr_path_resolved = None

        if stdout_path:
            try:
                stdout_path_resolved = (self.workspace / stdout_path).resolve()
                stdout_path_resolved.relative_to(self.workspace)
                stdout_file = open(stdout_path_resolved, "w", encoding="utf-8")
            except (OSError, ValueError) as exc:
                return ToolResult(
                    success=False, output="", error=f"Invalid stdout path: {exc}"
                )

        if stderr_path:
            try:
                stderr_path_resolved = (self.workspace / stderr_path).resolve()
                stderr_path_resolved.relative_to(self.workspace)
                stderr_file = open(stderr_path_resolved, "w", encoding="utf-8")
            except (OSError, ValueError) as exc:
                if stdout_file:
                    stdout_file.close()
                return ToolResult(
                    success=False, output="", error=f"Invalid stderr path: {exc}"
                )

        # Prepare environment
        process_env = dict(os.environ)
        if env:
            process_env.update({str(k): str(v) for k, v in env.items()})

        try:
            # Start process
            proc = subprocess.Popen(
                command,
                shell=True,
                cwd=wd,
                stdout=stdout_file or subprocess.PIPE,
                stderr=stderr_file or subprocess.PIPE,
                env=process_env,
                start_new_session=(os.name != "nt"),  # POSIX process group; Windows uses process handles
            )
        except Exception as exc:
            if stdout_file:
                stdout_file.close()
            if stderr_file:
                stderr_file.close()
            return ToolResult(success=False, output="", error=f"Failed to start process: {exc}")

        # Track process
        info = ProcessInfo(
            pid=proc.pid,
            command=command,
            started_at=time.time(),
            session_id=session_id,
            workdir=str(wd),
            stdout_path=str(stdout_path_resolved) if stdout_path_resolved else None,
            stderr_path=str(stderr_path_resolved) if stderr_path_resolved else None,
            _process=proc,
        )

        with self._lock:
            self._processes[session_id] = info

        return ToolResult(
            success=True,
            output=json.dumps(
                {
                    "session_id": session_id,
                    "pid": proc.pid,
                    "command": command,
                    "started_at": info.started_at,
                    "stdout_path": info.stdout_path,
                    "stderr_path": info.stderr_path,
                },
                indent=2,
            ),
        )

    def _stop_process(self, session_id: str, sig: str) -> ToolResult:
        if not session_id.strip():
            return ToolResult(success=False, output="", error="session_id required for stop")

        with self._lock:
            info = self._processes.get(session_id)

        if not info:
            return ToolResult(success=False, output="", error=f"Process not found: {session_id}")

        if not info.is_running():
            return ToolResult(
                success=True,
                output=json.dumps(
                    {"session_id": session_id, "status": "already_stopped", "returncode": info.returncode},
                    indent=2,
                ),
            )

        # Get signal
        try:
            sig_num = getattr(signal, sig.upper())
        except AttributeError:
            return ToolResult(success=False, output="", error=f"Invalid signal: {sig}")

        try:
            if os.name == "nt":
                # Windows has no POSIX process groups. Terminate the owned
                # process handle; use kill() for an explicit hard-stop signal.
                if sig_num == getattr(signal, "SIGKILL", None):
                    info._process.kill()
                else:
                    info._process.terminate()
            else:
                # Keep descendants in the managed POSIX process group.
                os.killpg(os.getpgid(info.pid), sig_num)
        except ProcessLookupError:
            return ToolResult(
                success=True,
                output=json.dumps(
                    {"session_id": session_id, "status": "already_gone", "returncode": info.returncode},
                    indent=2,
                ),
            )
        except Exception as exc:
            return ToolResult(success=False, output="", error=f"Failed to send signal: {exc}")

        return ToolResult(
            success=True,
            output=json.dumps(
                {"session_id": session_id, "status": "signal_sent", "signal": sig}, indent=2
            ),
        )

    def _kill_process(self, session_id: str, sig: str) -> ToolResult:
        # kill is just stop with SIGKILL
        return self._stop_process(session_id, "SIGKILL")

    def _list_processes(self) -> ToolResult:
        with self._lock:
            # Update returncodes for finished processes
            for info in self._processes.values():
                if info._process and info._process.poll() is not None:
                    info.returncode = info._process.returncode

            result = [
                {
                    "session_id": info.session_id,
                    "pid": info.pid,
                    "command": info.command,
                    "started_at": info.started_at,
                    "running": info.is_running(),
                    "returncode": info.returncode,
                    "workdir": info.workdir,
                    "stdout_path": info.stdout_path,
                    "stderr_path": info.stderr_path,
                }
                for info in self._processes.values()
            ]

        return ToolResult(success=True, output=json.dumps(result, indent=2))

    def _wait_process(self, session_id: str, timeout: int) -> ToolResult:
        if not session_id.strip():
            return ToolResult(success=False, output="", error="session_id required for wait")

        with self._lock:
            info = self._processes.get(session_id)

        if not info:
            return ToolResult(success=False, output="", error=f"Process not found: {session_id}")

        if not info._process:
            return ToolResult(success=False, output="", error="Process handle not available")

        try:
            returncode = info._process.wait(timeout=timeout)
            info.returncode = returncode
            return ToolResult(
                success=True,
                output=json.dumps(
                    {"session_id": session_id, "returncode": returncode, "timed_out": False}, indent=2
                ),
            )
        except subprocess.TimeoutExpired:
            return ToolResult(
                success=True,
                output=json.dumps(
                    {"session_id": session_id, "returncode": None, "timed_out": True}, indent=2
                ),
            )
        except Exception as exc:
            return ToolResult(success=False, output="", error=f"Wait failed: {exc}")

    def _read_output(self, session_id: str) -> ToolResult:
        if not session_id.strip():
            return ToolResult(success=False, output="", error="session_id required for read")

        with self._lock:
            info = self._processes.get(session_id)

        if not info:
            return ToolResult(success=False, output="", error=f"Process not found: {session_id}")

        stdout_content = ""
        stderr_content = ""

        # Read from files if they exist
        if info.stdout_path and Path(info.stdout_path).exists():
            try:
                stdout_content = Path(info.stdout_path).read_text(encoding="utf-8", errors="replace")
            except Exception as exc:
                stdout_content = f"[Error reading stdout: {exc}]"

        if info.stderr_path and Path(info.stderr_path).exists():
            try:
                stderr_content = Path(info.stderr_path).read_text(encoding="utf-8", errors="replace")
            except Exception as exc:
                stderr_content = f"[Error reading stderr: {exc}]"

        # If no files, try to read from pipes (only works if process hasn't been waited on)
        if not info.stdout_path and info._process and info._process.stdout:
            try:
                stdout_content = info._process.stdout.read().decode("utf-8", errors="replace")
            except Exception:
                pass

        if not info.stderr_path and info._process and info._process.stderr:
            try:
                stderr_content = info._process.stderr.read().decode("utf-8", errors="replace")
            except Exception:
                pass

        return ToolResult(
            success=True,
            output=json.dumps(
                {
                    "session_id": session_id,
                    "stdout": stdout_content,
                    "stderr": stderr_content,
                    "running": info.is_running(),
                },
                indent=2,
            ),
        )


import os
import json
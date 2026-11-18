from __future__ import annotations

import json
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

from elara.tools.base import Tool, ToolResult
from elara.tools.schema import ToolParameter, ToolSchema

#: Output captured per stream, before the tail marker kicks in.
MAX_STREAM_CHARS = 50_000

_READ = 0
_RUN = 1


class _KernelDiedError(RuntimeError):
    pass


_KNOWN_EXIT = (KeyboardInterrupt, SystemExit)


def _runner_script() -> str:
    return (
        "import io, json, sys, traceback\n"
        "\n"
        "globals: dict = {}\n"
        "\n"
        "def run(code: str) -> dict:\n"
        "    out, err = io.StringIO(), io.StringIO()\n"
        "    sys.stdout, sys.stderr = out, err\n"
        "    error: dict | None = None\n"
        "    try:\n"
        "        exec(compile(code, '<execute_code>', 'exec'), globals)\n"
        "    except BaseException as exc:\n"
        "        if not isinstance(exc, _KNOWN_EXIT):\n"
        "            error = {\n"
        "                'type': type(exc).__name__,\n"
        "                'message': str(exc),\n"
        "                'traceback': traceback.format_exc(),\n"
        "            }\n"
        "    finally:\n"
        "        sys.stdout, sys.stderr = _STDOUT, _STDERR\n"
        "    return {\n"
        "        'stdout': out.getvalue(),\n"
        "        'stderr': err.getvalue(),\n"
        "        'error': error,\n"
        "    }\n"
        "\n"
        "_STDOUT, _STDERR = sys.stdout, sys.stderr\n"
        "_KNOWN_EXIT = (KeyboardInterrupt, SystemExit)\n"
        "print('__ELARA_KERNEL_READY__', flush=True)\n"
        "try:\n"
        "    for line in sys.stdin:\n"
        "        line = line.strip()\n"
        "        if not line:\n"
        "            continue\n"
        "        message = json.loads(line)\n"
        "        if message.get('command') == 'run':\n"
        "            payload = run(message.get('code', ''))\n"
        "        else:\n"
        "            payload = {'stdout': '', 'stderr': '', 'error': None}\n"
        "        print('__ELARA_KERNEL_RESULT__', flush=True)\n"
        "        _STDOUT.write(json.dumps(payload))\n"
        "        _STDOUT.write('\\n')\n"
        "        _STDOUT.flush()\n"
        "except Exception:\n"
        "    traceback.print_exc(file=_STDERR)\n"
        "    _STDERR.flush()\n"
    )


def _truncate(text: str) -> str:
    if len(text) <= MAX_STREAM_CHARS:
        return text

    head = text[:MAX_STREAM_CHARS // 2]
    tail = text[-MAX_STREAM_CHARS // 2 :]
    return (
        f"{head}\n"
        f"... [{len(text) - MAX_STREAM_CHARS} chars truncated] ...\n"
        f"{tail}"
    )


def _strip_trailing_whitespace_lines(text: str) -> str:
    lines = text.rstrip().splitlines()
    return "\n".join(lines).rstrip() or ""


class _PersistentPythonKernel:
    """Long-lived Python subprocess that keeps globals across runs."""

    def __init__(self, workdir: str | Path) -> None:
        self.workdir = str(workdir)
        self._proc: Any = None
        self._lock = threading.Lock()

    def _spawn(self) -> None:
        self._proc = subprocess.Popen(
            [sys.executable, "-c", _runner_script()],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=self.workdir,
            text=True,
            encoding="utf-8",
        )
        ready = self._proc.stdout.readline()

        if self._proc.poll() is not None or "__ELARA_KERNEL_READY__" not in ready:
            stderr = self._proc.stderr.read() if self._proc.stderr else ""
            self._close()
            raise _KernelDiedError(
                f"Python kernel failed to start: {stderr.strip() or ready.strip()}"
            )

    def _close(self) -> None:
        if self._proc is None:
            return

        proc, self._proc = self._proc, None

        for stream in (proc.stdin, proc.stdout, proc.stderr):
            try:
                if stream:
                    stream.close()
            except OSError:
                pass

        if proc.poll() is None:
            proc.kill()

        try:
            proc.wait(timeout=5)
        except Exception:
            pass

    def _alive(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def run(self, code: str, timeout: int) -> tuple[str, str, dict[str, Any] | None]:
        """Execute code in the kernel; returns (stdout, stderr, error)."""
        with self._lock:
            if not self._alive():
                self._spawn()

            try:
                request = json.dumps({"command": "run", "code": code}) + "\n"
                self._proc.stdin.write(request)
                self._proc.stdin.flush()

                sentinel = self._proc.stdout.readline().strip()

                if sentinel != "__ELARA_KERNEL_RESULT__":
                    raise _KernelDiedError(
                        f"Kernel died while executing code (got: {sentinel[:120]!r})"
                    )

                payload_line = self._proc.stdout.readline()

                if not payload_line:
                    raise _KernelDiedError("Kernel closed its output stream")

                payload = json.loads(payload_line)
                stdout = _truncate(payload.get("stdout") or "")
                stderr = _truncate(payload.get("stderr") or "")
                return _strip_trailing_whitespace_lines(stdout), _strip_trailing_whitespace_lines(stderr), payload.get("error")
            except _KernelDiedError:
                stderr = self._drain_kernel_stderr()
                self._close()
                raise _KernelDiedError(
                    f"Python kernel crashed; it will be restarted on the next call.{stderr}"
                ) from None

    def _drain_kernel_stderr(self) -> str:
        try:
            if self._proc is not None and self._proc.stderr:
                output = _truncate(self._proc.stderr.read() or "")
                return f" Kernel stderr: {output}" if output.strip() else ""
        except Exception:
            pass

        return ""


class ExecuteCodeTool(Tool):
    name = "execute_code"
    description = (
        "Runs Python code in a persistent kernel: variables, imports and "
        "definitions survive across calls, so you can build on earlier work. "
        "Returns stdout/stderr and any exception details."
    )

    def __init__(
        self,
        workspace: str | Path | None = None,
        timeout: int = 60,
    ) -> None:
        self.workspace = str(
            workspace
            if workspace is not None
            else Path.cwd()
        )
        self.timeout = timeout
        self._kernel = _PersistentPythonKernel(self.workspace)

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters=(
                ToolParameter(
                    name="code",
                    type="string",
                    description=(
                        "Python code to run in the persistent kernel. "
                        "State (variables, imports) persists across calls. "
                        f"Working directory: {self.workspace}."
                    ),
                    required=True,
                ),
                ToolParameter(
                    name="timeout",
                    type="integer",
                    description=(
                        "Optional max seconds to wait for the code "
                        f"(default {self.timeout})."
                    ),
                    required=False,
                ),
            ),
        )

    def execute(
        self,
        code: str = "",
        timeout: int | None = None,
        **arguments: Any,
    ) -> ToolResult:
        if not code.strip():
            return ToolResult(
                success=False,
                output="",
                error="Code cannot be empty",
            )

        limit = timeout if timeout and timeout > 0 else self.timeout

        timer = threading.Timer(
            float(limit),
            self._hard_stop,
        )
        timer.start()

        try:
            stdout, stderr, error = self._kernel.run(code, limit)
        except _KernelDiedError as exc:
            return ToolResult(
                success=False,
                output="",
                error=str(exc),
            )
        finally:
            timer.cancel()

        parts: list[str] = []

        if stdout:
            parts.append(stdout)

        if stderr:
            parts.append(f"[stderr]\n{stderr}")

        if error is not None:
            error_message = (
                f"{error.get('type', 'Error')}: "
                f"{error.get('message', '')}"
            )

            details = (error.get("traceback") or "").strip()

            if details:
                error_message = f"{error_message}\n{details}"

            return ToolResult(
                success=False,
                output="\n\n".join(parts),
                error=error_message,
            )

        if not parts:
            parts.append("Code executed successfully (no output).")

        return ToolResult(success=True, output="\n\n".join(parts))

    def _hard_stop(self) -> None:
        try:
            self._kernel._close()
        except Exception:
            pass

    def close(self) -> None:
        """Tear down the kernel process (e.g. when the tool is discarded)."""
        with self._kernel._lock:
            self._kernel._close()

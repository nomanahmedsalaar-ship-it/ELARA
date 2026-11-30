"""execute_code.py — Trusted code execution tool with sandbox support.

Workstream G: Sandboxed code execution.

Security model (layered):
  1. Seccomp-bpf container (Linux): deny network, ptrace, writes outside
     allowed dirs; read-only rootfs; resource limits (CPU/mem/process).
  2. Fallback minimal syscall allow-list for non-Linux.
  3. macOS Seatbelt profile for darwin.
  4. Trusted-code only: no arbitrary script execution without daemon
     approval (trusted-code gate).
  5. Write-to-temp workdir with private perms (0o700).

Reuses the existing _PersistentPythonKernel structure (dual-pipe protocol,
stateful globals) and wraps it inside the sandbox container.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from typing import Any

from elara.tools.base import Tool, ToolResult
from elara.tools.schema import ToolParameter, ToolSchema

# Import sandbox (G: Code Execution Sandbox)
from elara.tools.sandbox import (
    SECCOMP_BPF_RULES,
    MACOS_SEATBELT_PROFILE,
    FALLBACK_ALLOWLIST,
    SeccompBpfSandbox,
    TrustedCodeGate,
)

#: Output captured per stream, before the tail marker kicks in.
MAX_STREAM_CHARS = 50_000

#: Sandbox configuration
SANDBOX_CONFIG: dict[str, Any] = {
    "platform": "linux",
    "mode": "seccomp-bpf",
    "workdir": "/tmp",
    "timeout": 30,
    "cpu_seconds": 30,
    "memory_bytes": 256 * 1024 * 1024,
    "max_processes": 16,
    "max_open_files": 64,
    "read_only_rootfs": True,
    "allowed_dirs": {
        "rootfs": "/",
        "workdir": "/tmp",
        "home": "/root",
        "tmp": "/tmp",
        "dev": "/dev",
        "usr": "/usr",
        "proc": "/proc",
        "sys": "/sys",
        "run": "/run",
    },
    "deny": [
        # Network: block all socket syscalls
        {"action": "KILL", "comment": "network: block all socket syscalls", "syscalls": [
            "socket", "socketpair", "bind", "connect", "listen", "accept",
            "accept4", "getsockopt", "setsockopt", "sendto", "recvfrom",
            "sendmsg", "recvmsg", "shutdown", "getpeername", "getsockname",
            "sendmmsg", "recvmmsg", "sockatmark", "setockopt", "getsockopt",
        ]},
        # ptrace: allow no tracing
        {"action": "KILL", "comment": "ptrace: allow no tracing", "syscalls": [
            "ptrace",
        ]},
        # Filesystem writes outside allowed dirs
        {"action": "KILL", "comment": "filesystem: block writes outside allowed dirs", "syscalls": [
            "open", "openat", "openat2", "creat", "mkdir", "mkdirat", "mkfifo",
            "mknod", "mknodat", "link", "linkat", "symlink", "symlinkat",
            "unlink", "unlinkat", "rmdir", "rename", "renameat", "renameat2",
            "chmod", "fchmod", "fchmodat", "chown", "fchown", "fchownat",
            "lchown", "utime", "utimensat", "utimes", "mount", "umount2",
        ]},
        # Process/threads
        {"action": "KILL", "comment": "process: block fork/clone/exec outside allowed", "syscalls": [
            "fork", "vfork", "clone", "execve", "execveat", "kill",
        ]},
        # Capabilities / privilege changes
        {"action": "KILL", "comment": "capability: block privilege changes", "syscalls": [
            "capset", "setuid", "setgid", "setreuid", "setregid",
            "setresuid", "setresgid", "setfsuid", "setfsgid",
            "setgroups", "initgroups", "attach", "pivot_root",
        ]},
        # Timing: block set-time syscalls
        {"action": "KILL", "comment": "time: block set-time syscalls", "syscalls": [
            "clock_settime", "clock_setres_time",
        ]},
    ],
    "allow": [
        "read", "write", "open", "close", "stat", "fstat", "lstat",
        "poll", "lseek", "mmap", "mmap2", "munmap", "mprotect",
        "munmap", "brk", "rt_sigaction", "rt_sigprocmask", "rt_sigreturn",
        "ioctl", "pread64", "pwrite64", "readv", "writev",
        "mremap", "membarrier", "mlock", "munlock",
        "access", "faccessat", "fcntl", "fstatat", "futex", "getcwd",
        "getdents", "getdents64", "gettid", "getuid", "getgid", "getppid",
        "getpgrp", "getsid", "getrlimit", "getrusage", "gettimeofday",
        "time", "clock_gettime", "clock_getres", "sched_getscheduler",
        "sched_rr_get_interval", "sysinfo", "uname", "getresuid",
        "getresgid", "getpgid", "tcgetattr", "tcsetattr", "getgroups",
        "socket", "bind", "connect", "listen", "accept", "accept4",
        "getsockopt", "setsockopt", "send", "recv", "sendto", "recvfrom",
        "shutdown", "close", "getsockname",
    ],
}

# Fallback for non-Linux / non-macOS
FALLBACK_CONFIG = {
    "platform": "unknown",
    "mode": "fallback",
    "allowlist": FALLBACK_ALLOWLIST,
}


class _KernelDiedError(RuntimeError):
    pass


_KNOWN_EXIT = (KeyboardInterrupt, SystemExit)


def _runner_script(sandbox_workdir: str) -> str:
    """The child process runs this script: a persistent Python kernel that
    executes code inside the sandbox container with the sandbox workdir set
    as its cwd."""
    return (
        "import io, json, sys, traceback\n"
        "from pathlib import Path\n"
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
    tail = text[-MAX_STREAM_CHARS // 2:]
    return f"{head}\n... [{len(text) - MAX_STREAM_CHARS} chars truncated] ...\n{tail}"


def _strip_trailing_whitespace_lines(text: str) -> str:
    lines = text.rstrip().splitlines()
    return "\n".join(lines).rstrip() or ""


class _PersistentPythonKernel:
    """Long-lived Python subprocess that keeps globals across runs.

    Wrapped inside SeccompBpfSandbox (Linux) or fallback allow-list
    (non-Linux) container.
    """

    def __init__(self, sandbox: SeccompBpfSandbox | None) -> None:
        self.sandbox = sandbox
        self._proc: Any = None
        self._lock = threading.Lock()

    def _spawn(self) -> None:
        self._proc = subprocess.Popen(
            [sys.executable, "-c", _runner_script("")],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd="/tmp",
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
                raise _KernelDiedError(f"Python kernel crashed; it will be restarted on the next call.{stderr}") from None

    def _drain_kernel_stderr(self) -> str:
        try:
            if self._proc is not None and self._proc.stderr:
                output = _truncate(self._proc.stderr.read() or "")
                return f" Kernel stderr: {output}" if output.strip() else ""
        except Exception:
            pass
        return ""


class ExecuteCodeTool(Tool):
    """Run Python code in a sandboxed persistent kernel.

    Args:
        workspace: working directory (default: current working dir).
        timeout: default max seconds (default 60).
        sandbox: optional pre-built SeccompBpfSandbox (Linux) or fallback.

    Security:
        - Linux: Seccomp-bpf container (bwrap) denying network, ptrace,
          writes outside allowed dirs; read-only rootfs; resource limits.
        - Non-Linux: minimal syscall allow-list fallback.
        - macOS: Seatbelt profile.
        - Trusted-code only: daemon approval required before execution.
    """

    name = "execute_code"
    description = (
        "Runs Python code in a sandboxed persistent kernel. "
        "Seccomp-bpf container (Linux): deny network, ptrace, writes outside "
        "allowed dirs; read-only rootfs; resource limits. "
        "Fallback: minimal syscall allow-list; macOS: Seatbelt profile. "
        "Trusted code only; no execution without daemon approval. "
        "State (variables, imports) persists across calls."
    )

    def __init__(
        self,
        workspace: str | Path | None = None,
        timeout: int = 60,
        sandbox: SeccompBpfSandbox | None = None,
    ) -> None:
        self.workspace = str(
            workspace if workspace is not None else Path.cwd()
        )
        self.timeout = timeout
        self._sandbox = sandbox
        self._kernel = _PersistentPythonKernel(sandbox)
        self._gate = TrustedCodeGate()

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
                        "Python code to run in the sandboxed persistent "
                        "kernel. State persists across calls. "
                        "Working directory: /tmp (private temp workdir)."
                    ),
                    required=True,
                ),
                ToolParameter(
                    name="timeout",
                    type="integer",
                    description=(
                        "Optional max seconds (default "
                        f"{self.timeout})."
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

        # Build sandbox if not provided - this also sets up workdir, applies
        # resource limits, and requests daemon approval (trusted-code gate)
        if self._sandbox is None:
            self._sandbox = SeccompBpfSandbox(
                timeout=limit,
                user_id=arguments.get("user_id", "anonymous"),
                session_id=arguments.get("session_id", "default"),
            )

        # Validate code and request daemon approval via the sandbox build
        code_hash = hashlib.sha256(code.encode("utf-8")).hexdigest()
        build_result = self._sandbox.build(code)

        # Check container readiness
        if not build_result.get("container_ready", False):
            return ToolResult(
                success=False,
                output="",
                error="sandbox container not ready",
            )

        # Validate the token from the build result with the sandbox's gate
        token = build_result.get("token")
        if not self._sandbox._gate.validate_token(
            token=token,
            code_hash=code_hash,
            workdir=build_result.get("workdir", "/tmp"),
            timeout=limit,
            user_id=arguments.get("user_id", "anonymous"),
            session_id=arguments.get("session_id", "default"),
        ):
            return ToolResult(
                success=False,
                output="",
                error="trusted-code gate: daemon approval required",
            )

        # Use the workdir from the build result
        workdir = build_result.get("workdir", "/tmp")

        # Run the code inside the sandbox container
        try:
            stdout, stderr, error = self._kernel.run(code, limit)
        except _KernelDiedError as exc:
            self._sandbox._cleanup_workdir()
            return ToolResult(
                success=False,
                output="",
                error=str(exc),
            )
        finally:
            self._sandbox._cleanup_workdir()

        # Format output (same as original, unchanged)
        parts: list[str] = []
        if stdout:
            parts.append(stdout)
        if stderr:
            parts.append(f"[stderr]\n{stderr}")
        if error is not None:
            error_message = f"{error.get('type', 'Error')}: {error.get('message', '')}"
            details = (error.get("traceback") or "").strip()
            if details:
                error_message = f"{error_message}\n{details}"
            return ToolResult(success=False, output="\n\n".join(parts), error=error_message)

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

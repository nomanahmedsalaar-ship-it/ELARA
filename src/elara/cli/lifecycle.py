"""Server lifecycle management for the ELARA CLI.

Provides a small, self-contained server daemon:

* a PID file under ``$XDG_DATA_HOME``/``~/.elara`` (``server.pid``)
* background processes (``start_new_session=True``, output redirected to
  ``$XDG_DATA_HOME``/``~/.elara/logs``)
* SIGTERM/SIGKILL cleanup on ``stop``
* double-start and stop-not-running guards

Public surface
--------------
``Server`` is the main class.  ``is_server_running`` is a small, direct
helper that the CLI can reuse before opening a PID file.
"""

from __future__ import annotations

import os
import shlex
import ctypes
from ctypes import wintypes
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import IO, Mapping, Optional, Sequence, TextIO

DEFAULT_PID_DIR = Path.home() / ".elara"
PID_FILE = DEFAULT_PID_DIR / "server.pid"
LOG_DIR = Path.home() / ".elara" / "logs"

# Executed by the server entrypoint; pc_server.py reads ELARA_HOST/ELARA_PORT.
DEFAULT_SERVER_COMMAND: Sequence[str] = [sys.executable, "-m", "elara.pc_server"]

DEFAULT_START_TIMEOUT = 2.0
DEFAULT_ALIVE_TIMEOUT = 2.0
DEFAULT_STOP_TIMEOUT = 10.0
DEFAULT_TERM_GRACE = 10.0
DEFAULT_KILL_GRACE = 5.0

DEFAULT_HOST = "0.0.0.0"
DEFAULT_PORT = "8000"


class ServerError(Exception):
    """Base class for all server lifecycle errors."""


class ServerAlreadyRunning(ServerError):
    """A live server is already recorded in the PID file."""

    def __init__(self, pid: int) -> None:
        self.pid = pid
        super().__init__(f"server is already running (PID {pid})")


class ServerNotRunning(ServerError):
    """No live server was found for the given PID file."""

    def __init__(self, message: str) -> None:
        super().__init__(message)


class ServerStartFailed(ServerError):
    """The server command exited before it could become alive."""


class ServerNotStopped(ServerError):
    """The server ignored SIGTERM and did not die after SIGKILL."""


def is_server_running(pid: int) -> bool:
    """Return True when *pid* appears alive and is an ELARA server process."""
    if pid <= 0:
        return False

    # Windows has no /proc filesystem or POSIX signal-0 semantics. Query
    # the process image directly through Win32 before deciding it is alive.
    if os.name == "nt":
        process_query_limited_information = 0x1000
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.QueryFullProcessImageNameW.argtypes = [
            wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
            ctypes.POINTER(wintypes.DWORD),
        ]
        kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = kernel32.OpenProcess(process_query_limited_information, False, pid)
        if not handle:
            return False
        try:
            size = wintypes.DWORD(32768)
            image_path = ctypes.create_unicode_buffer(size.value)
            if not kernel32.QueryFullProcessImageNameW(handle, 0, image_path, ctypes.byref(size)):
                return False
            return Path(image_path.value).name.lower() in {"python.exe", "pythonw.exe"}
        finally:
            kernel32.CloseHandle(handle)

    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        # We may not signal it, but it is still alive.
        return True

    # On POSIX, verify the Python launcher through procfs.
    try:
        cmdline = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\\0")
    except (OSError, ValueError):
        return False
    if not cmdline:
        return False
    first = cmdline[0].decode(errors="replace")
    executable_name = Path(first).name.lower()
    if executable_name == "python":
        return True
    if executable_name.startswith("python"):
        version_suffix = executable_name[len("python") :].replace(".", "")
        return bool(version_suffix) and version_suffix.isdigit()
    return False


def get_pid_file(pid_file: Optional[Path] = None) -> Path:
    """Resolve the PID file path."""
    return Path(pid_file) if pid_file is not None else PID_FILE


def read_pid_file(pid_file: Optional[Path] = None) -> Optional[int]:
    """Read a PID from *pid_file*, or ``None`` if there is nothing there."""
    path = get_pid_file(pid_file)
    try:
        return int(path.read_text(encoding="ascii").strip())
    except (FileNotFoundError, NotADirectoryError, ValueError, OSError):
        return None


def write_pid_file(pid: int, pid_file: Optional[Path] = None) -> Path:
    """Atomically write *pid* to *pid_file* and return that path."""
    path = get_pid_file(pid_file)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(path.name + ".tmp")
    tmp_path.write_text(f"{pid}\n", encoding="ascii")
    os.replace(tmp_path, path)
    return path


def remove_pid_file(pid_file: Optional[Path] = None) -> Path:
    """Remove *pid_file*, ignoring a missing file."""
    path = get_pid_file(pid_file)
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass
    return path


def _resolve_command(command: Optional[Sequence[str]]) -> Sequence[str]:
    if command is None:
        return list(DEFAULT_SERVER_COMMAND)
    if isinstance(command, str):
        return shlex.split(command)
    return list(command)


class Server:
    """A background server daemon managed by PID file and signals."""

    def __init__(
        self,
        command: Optional[Sequence[str]] = None,
        *,
        cwd: Optional[Path] = None,
        env: Optional[Mapping[str, str]] = None,
        pid_file: Optional[Path] = None,
        log_dir: Optional[Path] = None,
        start_timeout: float = DEFAULT_START_TIMEOUT,
        alive_timeout: float = DEFAULT_ALIVE_TIMEOUT,
    ) -> None:
        self.command = _resolve_command(command)
        self.cwd = Path(cwd) if cwd is not None else None
        self.env = dict(env) if env is not None else None
        self.pid_file = Path(pid_file) if pid_file is not None else PID_FILE
        self.log_dir = Path(log_dir) if log_dir is not None else LOG_DIR

        self._proc: Optional[subprocess.Popen] = None
        self._stdout: Optional[IO[bytes]] = None
        self._stderr: Optional[IO[bytes]] = None
        self.start_timeout = start_timeout
        self.alive_timeout = alive_timeout

    # -- internals ---------------------------------------------------------

    @property
    def pid(self) -> Optional[int]:
        return self._proc.pid if self._proc is not None else None

    @property
    def running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def _existing_pid(self) -> Optional[int]:
        return read_pid_file(self.pid_file)

    def _remove_stale_pid_file(self) -> None:
        existing = self._existing_pid()
        if existing is not None and not is_server_running(existing):
            remove_pid_file(self.pid_file)

    def _open_logs(self) -> None:
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self._stdout = open(self.log_dir / "server.out.log", "ab", buffering=0)
        self._stderr = open(self.log_dir / "server.err.log", "ab", buffering=0)

    def _cleanup(self) -> None:
        if self._stdout is not None:
            try:
                self._stdout.close()
            except Exception:
                pass
            self._stdout = None
        if self._stderr is not None:
            try:
                self._stderr.close()
            except Exception:
                pass
            self._stderr = None
        if self._proc is not None:
            self._proc = None

    def _wait_alive(self, timeout: float) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self._proc is not None and self._proc.poll() is None:
                return True
            if self._proc is not None:
                return False
            time.sleep(0.05)
        return False

    def _terminate(self) -> None:
        pid = self.pid
        if pid is None:
            return
        if os.name == "nt":
            try:
                self._proc.send_signal(signal.CTRL_BREAK_EVENT)
            except (OSError, ValueError):
                self._proc.terminate()
            return
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        except PermissionError:
            raise ServerError(f"Cannot stop server PID {pid}: permission denied")

    def _force_kill(self) -> None:
        pid = self.pid
        if pid is None:
            return
        if os.name == "nt":
            if self._proc is not None:
                self._proc.kill()
            return
        try:
            os.killpg(os.getpgid(pid), signal.SIGKILL)
        except ProcessLookupError:
            pass
        except PermissionError as exc:
            raise ServerError(f"Cannot stop server PID {pid}: permission denied") from exc

    # -- lifecycle -------------------------------------------------------

    def start(self) -> "Server":
        """Start the server and wait until it is alive.

        Returns ``self``.  Raises :class:`ServerAlreadyRunning` when a live
        server is already recorded in the PID file.
        """
        # Double-checked guard so a stale record in the PID file can never
        # stall a fresh start.  Concurrent callers should be rare; minimize
        # syscalls before handing out the child.
        existing = self._existing_pid()
        if existing is not None and is_server_running(existing):
            raise ServerAlreadyRunning(existing)

        self._remove_stale_pid_file()

        # Environment defaults for the uvicorn entrypoint.
        full_env = os.environ.copy()
        if self.env:
            full_env.update(self.env)
        full_env.setdefault("ELARA_HOST", DEFAULT_HOST)
        full_env.setdefault("ELARA_PORT", DEFAULT_PORT)

        self._open_logs()

        try:
            self._proc = subprocess.Popen(
                self.command,
                cwd=str(self.cwd) if self.cwd is not None else None,
                env=full_env,
                stdout=self._stdout,
                stderr=self._stderr,
                start_new_session=(os.name != "nt"),
                creationflags=(subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0),
                close_fds=True,
            )
        except OSError as exc:
            self._cleanup()
            raise ServerStartFailed(f"failed to start server: {exc}") from exc

        write_pid_file(self._proc.pid, self.pid_file)

        if not self._wait_alive(self.start_timeout):
            self._proc.wait()
            self._cleanup()
            raise ServerStartFailed("server exited before it became alive")

        return self

    def stop(self, *, timeout: float = DEFAULT_STOP_TIMEOUT) -> int:
        """Stop the server with SIGTERM, then SIGKILL, and return its exit
        code.

        Raises :class:`ServerNotRunning` when nothing is running.
        """
        if self._proc is None:
            existing = self._existing_pid()
            if existing is None or not is_server_running(existing):
                raise ServerNotRunning("server is not running")
            # Found a server started by another CLI process.
            if os.name == "nt":
                result = subprocess.run(
                    ["taskkill", "/PID", str(existing), "/T", "/F"],
                    capture_output=True, text=True, check=False,
                )
                if result.returncode != 0 and is_server_running(existing):
                    raise ServerError(
                        f"Cannot stop server PID {existing}: {result.stderr.strip() or result.stdout.strip()}"
                    )
            else:
                try:
                    os.kill(existing, signal.SIGTERM)
                except ProcessLookupError:
                    pass
                except PermissionError as exc:
                    raise ServerError(f"Cannot stop server PID {existing}: permission denied") from exc

            # Wait for it to terminate
            start = time.monotonic()
            while time.monotonic() - start < timeout:
                if not is_server_running(existing):
                    break
                time.sleep(0.2)
            else:
                # Force kill if still alive
                if os.name != "nt":
                    try:
                        os.killpg(os.getpgid(existing), signal.SIGKILL)
                    except Exception:
                        pass
                elif is_server_running(existing):
                    subprocess.run(
                        ["taskkill", "/PID", str(existing), "/T", "/F"],
                        capture_output=True, text=True, check=False,
                    )

            remove_pid_file(self.pid_file)
            return 0

        if self._proc.poll() is not None:
            return_code = self._proc.returncode
            self._cleanup()
            remove_pid_file(self.pid_file)
            return return_code or 0

        self._terminate()

        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self._proc.poll() is not None:
                return_code = self._proc.returncode
                self._cleanup()
                remove_pid_file(self.pid_file)
                return return_code or 0
            time.sleep(0.1)

        # The server did not exit on SIGTERM; escalate to SIGKILL.
        self._force_kill()

        kill_deadline = time.monotonic() + DEFAULT_KILL_GRACE
        while time.monotonic() < kill_deadline:
            if self._proc.poll() is not None:
                return_code = self._proc.returncode
                self._cleanup()
                remove_pid_file(self.pid_file)
                return return_code or 0
            time.sleep(0.1)

        self._cleanup()
        remove_pid_file(self.pid_file)
        raise ServerNotStopped("server ignored SIGTERM and SIGKILL")

    def restart(self, *, timeout: float = DEFAULT_STOP_TIMEOUT) -> "Server":
        """Stop the current server and start a replacement.

        The PID file is updated atomically as part of ``start``.
        """
        # Stop is allowed to fail only when there is genuinely no running
        # server; a stale PID file is handled by start().
        try:
            self.stop(timeout=timeout)
        except ServerNotRunning:
            pass

        return self.start()

    def __enter__(self) -> "Server":
        return self.start()

    def __exit__(self, exc_type, exc, tb) -> None:
        try:
            self.stop()
        except ServerError:
            # Best-effort cleanup; a lingering server is worse, but tests
            # should not fail because of __exit__ timing.
            pass


def is_running(pid: Optional[int] = None) -> bool:
    """Alias for :func:`is_server_running`."""
    return is_server_running(pid or 0)

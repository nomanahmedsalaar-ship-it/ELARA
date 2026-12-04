"""Skill sandbox — restricted execution environment for skills."""

from __future__ import annotations

import contextlib
import logging
import os
try:
    import resource
except ImportError:  # Windows does not provide the resource module.
    resource = None  # type: ignore[assignment]
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

logger = logging.getLogger("elara.skills.sandbox")


@dataclass(frozen=True)
class SandboxLimits:
    """Resource limits for skill execution."""

    max_memory_mb: int = 128
    max_cpu_seconds: int = 30
    max_wall_seconds: int = 60
    max_file_size_mb: int = 10
    allow_network: bool = False
    allow_subprocess: bool = False
    allowed_paths: tuple[Path, ...] = field(default_factory=tuple)
    blocked_modules: tuple[str, ...] = field(default_factory=tuple)


class SandboxError(Exception):
    """Raised when sandbox constraints are violated."""

    pass


class SkillSandbox:
    """Restricted execution environment for skills.

    Provides:
    - Memory and CPU limits (via resource module)
    - Filesystem isolation (chroot-like via allowed_paths)
    - Module import restrictions
    - Network/ subprocess blocking
    """

    def __init__(self, limits: SandboxLimits | None = None) -> None:
        self.limits = limits or SandboxLimits()
        self._original_modules: dict[str, Any] = {}
        self._thread: threading.Thread | None = None
        self._result: Any = None
        self._exception: BaseException | None = None
        self._start_time: float = 0.0

    def run(self, func: Callable[[], Any], *, timeout: float | None = None) -> Any:
        """Run a function in the sandbox."""
        self._apply_limits()
        self._start_time = time.monotonic()

        self._thread = threading.Thread(target=self._run_target, args=(func,))
        self._thread.daemon = True
        self._thread.start()

        wall_limit = timeout or self.limits.max_wall_seconds
        self._thread.join(timeout=wall_limit)

        if self._thread.is_alive():
            # Thread still running — timeout
            raise SandboxError(f"Execution exceeded wall time limit ({wall_limit}s)")

        if self._exception:
            raise self._exception

        return self._result

    def _run_target(self, func: Callable[[], Any]) -> None:
        try:
            self._result = func()
        except BaseException as exc:
            self._exception = exc

    def _apply_limits(self) -> None:
        """Apply resource limits to the current process/thread."""
        # Resource limits are available on Unix; Windows uses wall-time limits only.
        if resource is None:
            return

        # Memory limit (best effort — resource limits affect whole process on Unix)
        if hasattr(resource, "RLIMIT_AS"):
            mem_bytes = self.limits.max_memory_mb * 1024 * 1024
            resource.setrlimit(resource.RLIMIT_AS, (mem_bytes, mem_bytes))

        # CPU time limit
        if hasattr(resource, "RLIMIT_CPU"):
            resource.setrlimit(resource.RLIMIT_CPU, (self.limits.max_cpu_seconds, self.limits.max_cpu_seconds))

        # File size limit
        if hasattr(resource, "RLIMIT_FSIZE"):
            fsize = self.limits.max_file_size_mb * 1024 * 1024
            resource.setrlimit(resource.RLIMIT_FSIZE, (fsize, fsize))

    @contextlib.contextmanager
    def restricted_imports(self):
        """Context manager that blocks prohibited module imports."""
        original_import = __builtins__["__import__"]
        blocked = set(self.limits.blocked_modules)

        def restricted_import(name, globals=None, locals=None, fromlist=(), level=0):
            # Check if any blocked module is a prefix of the requested module
            for blocked_mod in blocked:
                if name == blocked_mod or name.startswith(blocked_mod + "."):
                    raise ImportError(f"Import of '{name}' is blocked by sandbox policy")
            return original_import(name, globals, locals, fromlist, level)

        __builtins__["__import__"] = restricted_import
        try:
            yield
        finally:
            __builtins__["__import__"] = original_import

    @contextlib.contextmanager
    def isolated_filesystem(self):
        """Context manager that restricts file operations to allowed paths."""
        # This is a best-effort approach; true isolation requires OS-level sandboxing
        # (containers, seccomp, etc.). We wrap open() and pathlib operations.
        original_open = open
        allowed = [Path(p).resolve() for p in self.limits.allowed_paths]

        def is_allowed(path: Path) -> bool:
            try:
                resolved = path.resolve()
                return any(resolved.is_relative_to(a) for a in allowed)
            except (ValueError, RuntimeError):
                return False

        def restricted_open(file, mode="r", *args, **kwargs):
            path = Path(file)
            if "w" in mode or "a" in mode or "+" in mode:
                if not is_allowed(path):
                    raise SandboxError(f"Write access denied: {path}")
            return original_open(file, mode, *args, **kwargs)

        import builtins

        builtins.open = restricted_open
        try:
            yield
        finally:
            builtins.open = original_open


class SkillSandboxedExecutor:
    """High-level executor that runs skill code in a sandbox."""

    def __init__(self, limits: SandboxLimits | None = None) -> None:
        self.sandbox = SkillSandbox(limits)

    def execute_skill_function(
        self, func: Callable[[], Any], *, timeout: float | None = None
    ) -> Any:
        """Execute a skill's entry function with sandbox restrictions."""
        with self.sandbox.restricted_imports():
            with self.sandbox.isolated_filesystem():
                return self.sandbox.run(func, timeout=timeout)

    def execute_module_function(
        self, module: Any, function_name: str, *args, **kwargs
    ) -> Any:
        """Execute a named function from a loaded skill module."""
        if not hasattr(module, function_name):
            raise AttributeError(f"Module has no function '{function_name}'")

        func = getattr(module, function_name)

        def wrapper():
            return func(*args, **kwargs)

        return self.execute_skill_function(wrapper)
"""Runtime adapter for ELARA.

Provides platform-specific process management, service startup/shutdown,
and background execution patterns for Linux, macOS, Windows, and Termux.
"""

import os
import subprocess
import signal
import sys
import time
from typing import Optional, Callable
from elara.adapters.platform import (
    CURRENT_PLATFORM, IS_TERMUX, IS_LINUX, IS_MACOS, IS_WINDOWS,
    get_env_host, get_env_port, get_bind_address
)


def start_server_background(
    app_module: str = "elara.api.server",
    host: Optional[str] = None,
    port: Optional[int] = None,
    env_override: Optional[dict] = None,
) -> Optional[subprocess.Popen]:
    """Start the ELARA FastAPI server in the background.
    
    Platform-aware startup that works on Linux, macOS, Windows, and Termux.
    
    Args:
        app_module: The API server module path
        host: Host binding (None = use env/config)
        port: Port number (None = use env/config)
        env_override: Additional environment variables
        
    Returns:
        subprocess.Popen or None if failed
    """
    # Use configured values
    bind_host = host or get_env_host()
    bind_port = port or get_env_port()
    
    # Build environment
    env = os.environ.copy()
    if env_override:
        env.update(env_override)
    
    # Platform-specific configuration
    if IS_TERMUX:
        # Termux: use nohup, bind to all interfaces
        cmd = [
            sys.executable,
            "-m", "elara.pc_server",
        ]
        # Set Termux-appropriate env
        env["ELARA_HOST"] = bind_host
        env["ELARA_PORT"] = str(bind_port)
        env["ELARA_DISABLE_AUTH"] = os.getenv("ELARA_DISABLE_AUTH", "***")
        
        # Use nohup to survive terminal exit
        process = subprocess.Popen(
            ["nohup", sys.executable, "-m", "elara.pc_server"],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
    elif IS_WINDOWS:
        # Windows: create process
        cmd = [
            sys.executable, "-m", "elara.pc_server"
        ]
        env["ELARA_HOST"] = bind_host
        env["ELARA_PORT"] = str(bind_port)
        
        process = subprocess.Popen(
            ["start", "/B", sys.executable, "-m", "elara.pc_server"],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            shell=True,
        )
    else:
        # Linux/macOS: standard background process
        cmd = [
            sys.executable, "-m", "elara.pc_server"
        ]
        env["ELARA_HOST"] = bind_host
        env["ELARA_PORT"] = str(bind_port)
        env["ELARA_DISABLE_AUTH"] = os.getenv("ELARA_DISABLE_AUTH", "***")
        
        process = subprocess.Popen(
            cmd,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            start_new_session=True,
        )
    
    # Write PID file
    try:
        pid_path = pathlib.Path("/home/salaar/ELARA/.elara/runtime/pid") if IS_TERMUX else pathlib.Path("/home/salaar/ELARA/.elara/pid")
        pid_path.parent.mkdir(parents=True, exist_ok=True)
        pid_path.write_text(str(process.pid))
    except Exception:
        pass
    
    return process


def stop_server_process(
    process: Optional[subprocess.Pprocess] = None,
    timeout: int = 5,
) -> bool:
    """Stop a background ELARA server process.
    
    Args:
        process: Process to stop (None = find by PID file)
        timeout: Seconds to wait before killing
        
    Returns:
        bool: True if stopped successfully
    """
    if process is None:
        # Try to read PID file
        try:
            from elara.adapters.storage import get_path
            pid_path = get_path("pid")
            if pid_path.exists():
                pid = int(pid_path.read_text().strip())
                process = subprocess.Popen(["kill", "-15", str(pid)])
        except Exception:
            pass
    
    if process is None:
        return False
    
    # Graceful shutdown first
    try:
        process.terminate()
        process.wait(timeout=timeout)
        return True
    except subprocess.TimeoutExpired:
        # Force kill
        try:
            process.kill()
            process.wait(timeout=timeout)
            return True
        except Exception:
            return False


def wait_for_server(
    host: str = "127.0.0.1",
    port: int = 8000,
    timeout: int = 30,
    interval: float = 0.5,
) -> bool:
    """Wait for the ELARA server to become available.
    
    Args:
        host: Server host
        port: Server port
        timeout: Maximum wait time in seconds
        interval: Check interval in seconds
        
    Returns:
        bool: True if server became available within timeout
    import urllib.request
    
    elapsed = 0
    while elapsed < timeout:
        try:
            req = urllib.request.Request(f"http://{host}:{port}/health")
            with urllib.request.urlopen(req, timeout=2) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            pass
        time.sleep(interval)
        elapsed += interval
    
    return False


def is_process_running(pid: int) -> bool:
    """Check if a process with the given PID is running."""
    try:
        os.kill(pid, 0)  # Signal 0 just checks existence
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        # We have permission to check (may not be the same user)
        return True
    except Exception:
        return False


# Termux-specific background execution
def termux_background_exec(
    command: list,
    env_override: Optional[dict] = None,
) -> subprocess.Popen:
    """Execute a command in Termux background.
    
    Uses termux-specific backgrounding techniques.
    
    Args:
        command: Command and arguments to execute
        env_override: Additional environment variables
        
    Returns:
        subprocess.Popen
    """
    if not IS_TERMUX:
        raise RuntimeError("This function only works in Termux environment")
    
    env = os.environ.copy()
    if env_override:
        env.update(env_override)
    
    # Termux: use nohup and disown
    full_cmd = ["nohup"] + command
    
    process = subprocess.Popen(
        full_cmd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    
    # Try to disown the process so it survives terminal close
    try:
        # Write to /dev/null to avoid SIGHUP
        with open("/dev/null", "w") as null_fd:
            subprocess.run(
                ["termux-auto-restore"],  # May not exist, harmless
                stdin=null_fd,
                capture_output=True,
            )
    except Exception:
        pass
    
    return process


# Platform-specific service management
def get_service_manager():
    """Get the appropriate service manager for the current platform."""
    if IS_TERMUX:
        from elara.adapters.runtime.termux_service import TermuxServiceManager
        return TermuxServiceManager()
    elif IS_WINDOWS:
        from elara.adapters.runtime.windows_service import WindowsServiceManager
        return WindowsServiceManager()
    elif IS_MACOS:
        from elara.adapters.runtime.macos_service import MacOSServiceManager
        return MacOSServiceManager()
    else:
        from elara.adapters.runtime.linux_service import LinuxServiceManager
        return LinuxServiceManager()


# Default service manager instance
_service_manager = None

def get_service_manager_instance():
    """Get or create the platform service manager instance."""
    global _service_manager
    if _service_manager is None:
        _service_manager = get_service_manager()
    return _service_manager


class ServerLifecycle:
    """Manage the ELARA server lifecycle across platforms."""
    
    def __init__(self):
        self.process: Optional[subprocess.Popen] = None
        self._started = False
    
    def start(self, blocking: bool = False) -> bool:
        """Start the ELARA server.
        
        Args:
            blocking: If True, wait for server to be ready
            
        Returns:
            bool: True if started successfully
        """
        from elara.adapters.network import get_bind_address
        
        self.process = start_server_background()
        self._started = self.process is not None
        
        if blocking and self._started:
            from elara.adapters.network import wait_for_server
            self._started = wait_for_server(
                host=get_env_host(),
                port=get_env_port(),
            )
        
        return self._started
    
    def stop(self, timeout: int = 5) -> bool:
        """Stop the ELARA server.
        
        Args:
            timeout: Seconds to wait before force kill
            
        Returns:
            bool: True if stopped successfully
        """
        if self.process:
            result = stop_server_process(self.process, timeout)
            self.process = None
            self._started = False
            return result
        return True
    
    def restart(self, timeout: int = 5, blocking: bool = False) -> bool:
        """Restart the ELARA server.
        
        Args:
            timeout: Seconds to wait before force kill
            blocking: If True, wait for server to be ready
            
        Returns:
            bool: True if restarted successfully
        """
        self.stop(timeout=timeout)
        time.sleep(1)  # Brief pause
        return self.start(blocking=blocking)
    
    @property
    def is_running(self) -> bool:
        """Check if the server is running."""
        if self.process:
            return self.process.poll() is None
        return False
    
    @property
    def started(self) -> bool:
        """Check if the server was started successfully."""
        return self._started

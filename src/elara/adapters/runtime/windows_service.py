"""Windows service manager for ELARA.

Handles ELARA lifecycle on Windows systems.
"""

import os
import subprocess
import signal
import time
import pathlib
from typing import Optional
from elara.adapters.platform import IS_WINDOWS, CURRENT_PLATFORM
from elara.adapters.storage import get_path


def windows_start_elara(
    host: Optional[str] = None,
    port: Optional[int] = None,
) -> Optional[subprocess.Popen]:
    """Start ELARA on Windows in the background."""
    # Ensure directories exist
    get_path("data").mkdir(parents=True, exist_ok=True)
    get_path("logs").mkdir(parents=True, exist_ok=True)
    
    # Build environment
    env = os.environ.copy()
    env["ELARA_HOST"] = host or get_env_host()
    env["ELARA_PORT"] = port or get_env_port()
    env["ELARA_DISABLE_AUTH"] = os.getenv("ELARA_DISABLE_AUTH", "***")
    
    # Start as background process
    cmd = [sys.executable, "-m", "elara.pc_server"]
    process = subprocess.Popen(
        cmd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        creationflags=getattr(subprocess, 'CREATE_NEW_CONSOLE', 0),
    )
    
    # Write PID file
    get_path("pid").write_text(str(process.pid))
    
    return process


def windows_stop_elara(timeout: int = 5) -> bool:
    """Stop ELARA on Windows."""
    try:
        pid_path = get_path("pid")
        if pid_path.exists():
            pid = int(pid_path.read_text().strip())
            os.kill(pid, signal.SIGTERM)
            time.sleep(timeout)
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            return True
    except Exception:
        pass
    
    # Try taskkill
    try:
        subprocess.run(
            ["taskkill", "/F", "/IM", "python.exe"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        return True
    except Exception:
        pass
    
    return False


def windows_is_running() -> bool:
    """Check if ELARA is running on Windows."""
    try:
        pid_path = get_path("pid")
        if pid_path.exists():
            pid = int(pid_path.read_text().strip())
            os.kill(pid, 0)
            return True
    except Exception:
        pass
    return False


def windows_get_status() -> dict:
    """Get Windows ELARA status."""
    running = windows_is_running()
    
    try:
        port = int(os.getenv("ELARA_PORT", "8000"))
        host = os.getenv("ELARA_HOST", "127.0.0.1")
        import urllib.request
        req = urllib.request.Request(f"http://{host}:{port}/health")
        with urllib.request.urlopen(req, timeout=2) as resp:
            health = f"HTTP {resp.status}"
    except Exception:
        health = "unreachable"
    
    return {
        "running": running,
        "host": host,
        "port": port,
        "health": health,
        "platform": "windows",
    }

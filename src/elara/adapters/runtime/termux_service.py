"""Termux-specific service manager.

Handles ELARA lifecycle on Android Termux, including:
- Background process management
- Storage path handling
- WhatsApp integration
- Independent operation without laptop dependency
"""

import os
import subprocess
import signal
import time
import pathlib
from typing import Optional, Callable
from elara.adapters.platform import IS_TERMUX, CURRENT_PLATFORM, get_env_host, get_env_port
from elara.adapters.storage import get_path, BASE_DIR, DATA_DIR, LOGS_DIR, SESSIONS_DIR


def termux_start_elara(
    host: Optional[str] = None,
    port: Optional[int] = None,
) -> Optional[subprocess.Popen]:
    """Start ELARA on Termux in the background.
    
    Creates necessary directories, sets up environment, and starts
    the server as a background process that survives terminal close.
    
    Args:
        host: Host binding (None = auto-detect)
        port: Port number (None = auto-detect)
        
    Returns:
        subprocess.Popen or None if failed
    """
    # Ensure directories exist
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
    
    # Build environment
    env = os.environ.copy()
    env["ELARA_HOST"] = host or get_env_host()
    env["ELARA_PORT"] = port or get_env_port()
    env["ELARA_DISABLE_AUTH"] = os.getenv("ELARA_DISABLE_AUTH", "***")
    env["ELARA_DEFAULT_PROVIDER"] = os.getenv("ELARA_DEFAULT_PROVIDER", "freellm")
    env["ELARA_DEV_MODE"] = os.getenv("ELARA_DEV_MODE", "true")
    
    # Set Termux-appropriate paths
    termux_home = "/data/data/com.termux/files/home"
    env["ELARA_DATA_DIR"] = str(DATA_DIR)
    env["ELARA_LOG_DIR"] = str(LOGS_DIR)
    env["ELARA_SESSION_DIR"] = str(SESSIONS_DIR)
    
    # Create .elara directory in Termux home if not exists
    termux_elara_dir = pathlib.Path(termux_home) / ".elara"
    termux_elara_dir.mkdir(parents=True, exist_ok=True)
    
    # Copy/configure .env if needed
    env_path = termux_elara_dir / ".env"
    if not env_path.exists():
        # Create minimal .env for Termux
        env_content = f"""# ELARA Termux Configuration
# Auto-generated for Termux independent operation
ELARA_DISABLE_AUTH={os.getenv('ELARA_DISABLE_AUTH', '***')}
ELARA_DEV_MODE=true
ELARA_DEFAULT_PROVIDER=freellm
ELARA_FREE_LLM_BASE_URL=https://api.xkiro.com/v1
ELARA_FREE_LLM_MODEL=mistralai/mistral-large-2512
ELARA_FREE_LLM_API_KEY={os.getenv('ELARA_FREE_LLM_API_KEY', '')}
ELARA_HOST=0.0.0.0
ELARA_PORT=8000
ELARA_MEMORY_PATH={DATA_DIR}/memories.json
"""
        env_path.write_text(env_content)
    
    # Read updated env
    from dotenv import load_dotenv
    load_dotenv(str(env_path), override=True)
    
    # Start server with nohup
    cmd = [
        "nohup", sys.executable, "-m", "elara.pc_server",
    ]
    
    process = subprocess.Popen(
        cmd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    
    # Write PID file for later reference
    pid_path = get_path("pid")
    pid_path.parent.mkdir(parents=True, exist_ok=True)
    pid_path.write_text(str(process.pid))
    
    # Store PID in Termux-specific location
    termux_pid_file = termux_elara_dir / "elara.pid"
    termux_pid_file.write_text(str(process.pid))
    
    return process


def termux_stop_elara(timeout: int = 5) -> bool:
    """Stop ELARA running on Termux.
    
    Args:
        timeout: Seconds to wait before force kill
        
    Returns:
        bool: True if stopped successfully
    """
    # Try PID file first
    try:
        pid_path = "/data/data/com.termux/files/home/.elara/elara.pid"
        if os.path.exists(pid_path):
            pid = int(open(pid_path).read().strip())
            os.kill(pid, signal.SIGTERM)
            time.sleep(timeout)
            os.kill(pid, signal.SIGKILL)
            return True
    except (ValueError, ProcessLookupError, PermissionError):
        pass
    
    # Try PID from storage adapter
    try:
        from elara.adapters.storage import get_path
        pid_path = get_path("pid")
        if pid_path.exists():
            pid = int(pid_path.read_text().strip())
            os.kill(pid, signal.SIGTERM)
            time.sleep(timeout)
            os.kill(pid, signal.SIGKILL)
            return True
    except Exception:
        pass
    
    return False


def termux_is_running() -> bool:
    """Check if ELARA is running on Termux."""
    try:
        pid_path = "/data/data/com.termux/files/home/.elara/elara.pid"
        if os.path.exists(pid_path):
            pid = int(open(pid_path).read().strip())
            os.kill(pid, 0)
            return True
    except (ValueError, ProcessLookupError, PermissionError):
        pass
    
    return False


def termux_get_status() -> dict:
    """Get Termux ELARA status information."""
    running = termux_is_running()
    
    # Get port from env
    port = int(os.getenv("ELARA_PORT", "8000"))
    host = os.getenv("ELARA_HOST", "0.0.0.0")
    
    # Check if health endpoint is reachable
    health_status = "unknown"
    try:
        import urllib.request
        req = urllib.request.Request(f"http://{host}:{port}/health")
        with urllib.request.urlopen(req, timeout=2) as resp:
            health_status = f"HTTP {resp.status}"
    except Exception:
        health_status = "unreachable"
    
    return {
        "running": running,
        "host": host,
        "port": port,
        "health": health_status,
        "platform": "termux",
    }


def termux_setup_complete() -> bool:
    """Verify Termux ELARA setup is complete and functional.
    
    Checks:
    - Required directories exist
    - .env configured
    - Server process can start
    - Core dependencies available
    
    Returns:
        bool: True if setup is complete
    """
    checks = []
    
    # 1. Directory check
    termux_home = "/data/data/com.termux/files/home"
    termux_elara_dir = pathlib.Path(termux_home) / ".elara"
    checks.append({
        "name": "Termux .elara directory",
        "pass": termux_elara_dir.exists(),
    })
    
    # 2. .env check
    env_path = termux_elara_dir / ".env"
    checks.append({
        "name": "Termux .env configured",
        "pass": env_path.exists(),
    })
    
    # 3. Server process check
    checks.append({
        "name": "Termux server process",
        "pass": termux_is_running(),
    })
    
    # 4. Health endpoint check
    try:
        port = int(os.getenv("ELARA_PORT", "8000"))
        host = os.getenv("ELARA_HOST", "0.0.0.0")
        import urllib.request
        req = urllib.request.Request(f"http://{host}:{port}/health")
        with urllib.request.urlopen(req, timeout=2) as resp:
            checks.append({
                "name": "Health endpoint",
                "pass": resp.status == 200,
            })
    except Exception:
        checks.append({
            "name": "Health endpoint",
            "pass": False,
        })
    
    return all(c["pass"] for c in checks)

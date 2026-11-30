"""Linux service manager for ELARA.

Handles ELARA lifecycle on Linux systems including:
- Systemd service management
- Background process management
- PID file handling
"""

import os
import subprocess
import signal
import time
import pathlib
from typing import Optional
from elara.adapters.platform import IS_LINUX, CURRENT_PLATFORM, get_env_host, get_env_port
from elara.adapters.storage import get_path


def linux_start_elara(
    host: Optional[str] = None,
    port: Optional[int] = None,
) -> Optional[subprocess.Popen]:
    """Start ELARA on Linux in the background.
    
    Creates systemd service if available, otherwise starts as background process.
    """
    # Ensure directories exist
    data_path = pathlib.Path("/var/lib/elara") if os.geteuid() == 0 else get_path("data")
    data_path.mkdir(parents=True, exist_ok=True)
    get_path("logs").mkdir(parents=True, exist_ok=True)
    
    # Build environment
    env = os.environ.copy()
    env["ELARA_HOST"] = host or get_env_host()
    env["ELARA_PORT"] = port or get_env_port()
    env["ELARA_DISABLE_AUTH"] = os.getenv("ELARA_DISABLE_AUTH", "***")
    
    # Check for systemd
    try:
        result = subprocess.run(
            ["systemctl", "--user", "status", "elara.service"],
            capture_output=True,
            text=True,
            timeout=3,
        )
        if result.returncode == 0:
            # Systemd managed - try start
            subprocess.run(
                ["systemctl", "--user", "start", "elara.service"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            return None  # Systemd manages it
    except Exception:
        pass
    
    # Start as background process
    cmd = [sys.executable, "-m", "elara.pc_server"]
    process = subprocess.Popen(
        cmd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,
    )
    
    # Write PID file
    get_path("pid").write_text(str(process.pid))
    
    # Try to create systemd service if not exists
    try:
        user = os.environ.get("USER", "salaar")
        service_file = pathlib.Path(f"/home/{user}/.config/systemd/user/elara.service")
        service_file.parent.mkdir(parents=True, exist_ok=True)
        
        service_content = f"""[Unit]
Description=ELARA AI Assistant
After=network.target

[Service]
Type=simple
ExecStart={sys.executable} -m elara.pc_server
Restart=on-failure
RestartSec=5
WorkingDirectory=/home/{user}/ELARA
Environment=ELARA_HOST={env.get('ELARA_HOST', '127.0.0.1')}
Environment=ELARA_PORT={env.get('ELARA_PORT', '8000')}
Environment=ELARA_DISABLE_AUTH={env.get('ELARA_DISABLE_AUTH', '***')}
WorkingDirectory=/home/{user}/ELARA
Restart=on-failure

[Install]
WantedBy=default.target
"""
        service_file.write_text(service_content)
        
        # Enable service
        subprocess.run(
            ["systemctl", "--user", "daemon-reload"],
            capture_output=True,
            text=True,
            timeout=3,
        )
        subprocess.run(
            ["systemctl", "--user", "enable", "elara.service"],
            capture_output=True,
            text=True,
            timeout=3,
        )
        
    except Exception:
        pass
    
    return process


def linux_stop_elara(timeout: int = 5) -> bool:
    """Stop ELARA on Linux.
    
    Args:
        timeout: Seconds to wait before force kill
        
    Returns:
        bool: True if stopped successfully
    """
    # Try systemd first
    try:
        subprocess.run(
            ["systemctl", "--user", "stop", "elara.service"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        time.sleep(1)
        return True
    except Exception:
        pass
    
    # Fall back to PID file
    try:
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


def linux_is_running() -> bool:
    """Check if ELARA is running on Linux."""
    # Check systemd
    try:
        result = subprocess.run(
            ["systemctl", "--user", "is-active", "elara.service"],
            capture_output=True,
            text=True,
            timeout=3,
        )
        if result.returncode == 0 and "active" in result.stdout.lower():
            return True
    except Exception:
        pass
    
    # Check PID file
    try:
        pid_path = get_path("pid")
        if pid_path.exists():
            pid = int(pid_path.read_text().strip())
            os.kill(pid, 0)
            return True
    except Exception:
        pass
    
    return False


def linux_get_status() -> dict:
    """Get Linux ELARA status."""
    running = linux_is_running()
    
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
        "platform": "linux",
    }

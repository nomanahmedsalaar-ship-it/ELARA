"""ELARA main entry point - cross-platform compatible.

Uses adapter pattern for platform-specific behavior.
Works on Linux, macOS, Windows, and Android Termux.
"""

from elara.config import ElaraSettings
from elara.providers import create_provider_router
from elara.core import ElaraCore
from elara.adapters.platform import (
    CURRENT_PLATFORM, IS_TERMUX, IS_LINUX, IS_MACOS, IS_WINDOWS,
    get_env_host, get_env_port, get_bind_address, is_local_only,
    get_phone_access_url, CURRENT_PLATFORM as CP
)
from elara.adapters.storage import get_path, BASE_DIR, get_path as get_storage_path
from elara.adapters.runtime import (
    start_server_background, stop_server_process, wait_for_server,
    is_process_running, ServerLifecycle, get_service_manager_instance
)
from elara.adapters.runtime.termux_service import termux_start_elara, termux_stop_elara, termux_is_running, termux_get_status, termux_setup_complete
from elara.adapters.runtime.linux_service import linux_start_elara, linux_stop_elara, linux_is_running, linux_get_status
from elara.adapters.runtime.windows_service import windows_start_elara, windows_stop_elara, windows_is_running, windows_get_status


def detect_and_configure() -> dict:
    """Detect platform and configure ELARA accordingly.
    
    Returns:
        dict: Platform configuration with appropriate defaults
    """
    config = {
        "platform": CURRENT_PLATFORM,
        "display_name": "ELARA",
        "default_host": get_env_host(),
        "default_port": get_env_port(),
        "is_local_only": is_local_only(),
        "needs_lan_exposure": not is_local_only(),
    }
    
    # Platform-specific adjustments
    if IS_TERMUX:
        config.update({
            "platform": "termux",
            "default_host": "0.0.0.0",  # Always all interfaces for phone access
            "default_port": 8000,
            "needs_lan_exposure": True,  # Termux always needs LAN access for phone
            "phone_access_url": get_phone_access_url(),
            "independent_operation": True,  # Termux can run without laptop
        })
    elif IS_LINUX:
        config.update({
            "platform": "linux",
            "default_host": "127.0.0.1",
            "default_port": 8000,
            "needs_lan_exposure": False,  # Desktop: secure by default
            "service_manager": "linux",
        })
    elif IS_MACOS:
        config.update({
            "platform": "macos",
            "default_host": "127.0.0.1",
            "default_port": 8000,
            "needs_lan_exposure": False,
            "service_manager": "macos",
        })
    elif IS_WINDOWS:
        config.update({
            "platform": "windows",
            "default_host": "127.0.0.1",
            "default_port": 8000,
            "needs_lan_exposure": False,
            "service_manager": "windows",
        })
    
    return config


def start_server(
    host: Optional[str] = None,
    port: Optional[int] = None,
    blocking: bool = False,
) -> ServerLifecycle:
    """Start the ELARA server with platform-aware configuration.
    
    Args:
        host: Host binding (None = use config/env default)
        port: Port number (None = use config/env default)
        blocking: If True, wait for server to be ready
        
    Returns:
        ServerLifecycle instance managing the server
    """
    # Detect platform and configure
    config = detect_and_configure()
    
    # Override host/port if provided
    if host is not None:
        config["default_host"] = host
    if port is not None:
        config["default_port"] = port
    
    # Create lifecycle manager
    lifecycle = ServerLifecycle()
    
    # Platform-specific startup
    if IS_TERMUX:
        # Termux: use termux-specific starter
        from elara.adapters.runtime.termux_service import termux_start_elara
        process = termux_start_elara(
            host=config["default_host"],
            port=config["default_port"],
        )
        lifecycle.process = process
        lifecycle._started = process is not None
        
        if blocking and process:
            # Wait for server to be ready
            from elara.adapters.network import wait_for_server
            lifecycle._started = wait_for_server(
                host=config["default_host"],
                port=config["default_port"],
            )
    elif IS_LINUX:
        process = linux_start_elara(
            host=config["default_host"],
            port=config["default_port"],
        )
        lifecycle.process = process
        lifecycle._started = process is not None
        
        if blocking and process:
            from elara.adapters.network import wait_for_server
            lifecycle._started = wait_for_server(
                host=config["default_host"],
                port=config["default_port"],
            )
    elif IS_MACOS:
        process = start_server_background(
            host=config["default_host"],
            port=config["default_port"],
        )
        lifecycle.process = process
        lifecycle._started = process is not None
        
        if blocking and process:
            from elara.adapters.network import wait_for_server
            lifecycle._started = wait_for_server(
                host=config["default_host"],
                port=config["default_port"],
            )
    elif IS_WINDOWS:
        process = windows_start_elara(
            host=config["default_host"],
            port=config["default_port"],
        )
        lifecycle.process = process
        lifecycle._started = process is not None
        
        if blocking and process:
            from elara.adapters.network import wait_for_server
            lifecycle._started = wait_for_server(
                host=config["default_host"],
                port=config["default_port"],
            )
    else:
        # Fallback: standard background process
        process = start_server_background(
            host=config["default_host"],
            port=config["default_port"],
        )
        lifecycle.process = process
        lifecycle._started = process is not None
        
        if blocking and process:
            from elara.adapters.network import wait_for_server
            lifecycle._started = wait_for_server(
                host=config["default_host"],
                port=config["default_port"],
            )
    
    return lifecycle


def stop_server(lifecycle: ServerLifecycle, timeout: int = 5) -> bool:
    """Stop the ELARA server using the lifecycle manager.
    
    Args:
        lifecycle: ServerLifecycle instance
        timeout: Seconds to wait before force kill
        
    Returns:
        bool: True if stopped successfully
    """
    if not lifecycle.is_running:
        return True
    
    # Platform-specific cleanup
    if IS_TERMUX:
        return termux_stop_elara(timeout=timeout)
    elif IS_LINUX:
        return linux_stop_elara(timeout=timeout)
    elif IS_WINDOWS:
        return windows_stop_elara(timeout=timeout)
    else:
        return stop_server_process(lifecycle.process, timeout)


def get_status() -> dict:
    """Get ELARA status with platform-specific details.
    
    Returns:
        dict: Status information including platform, health, etc.
    """
    # Check if server is running
    is_running = False
    platform_data = {}
    
    if IS_TERMUX:
        platform_data = termux_get_status()
        is_running = termux_is_running()
    elif IS_LINUX:
        platform_data = linux_get_status()
        is_running = linux_is_running()
    elif IS_WINDOWS:
        platform_data = windows_get_status()
        is_running = windows_is_running()
    else:
        # Generic check
        try:
            host = os.getenv("ELARA_HOST", "127.0.0.1")
            port = int(os.getenv("ELARA_PORT", "8000"))
            import urllib.request
            req = urllib.request.Request(f"http://{host}:{port}/health")
            with urllib.request.urlopen(req, timeout=2) as resp:
                is_running = True
                platform_data = {
                    "running": True,
                    "host": host,
                    "port": port,
                    "health": f"HTTP {resp.status}",
                    "platform": "generic",
                }
        except Exception:
            platform_data = {
                "running": False,
                "host": "127.0.0.1",
                "port": 8000,
                "health": "unreachable",
                "platform": "generic",
            }
    
    # Add platform info
    platform_info = {
        "platform": CURRENT_PLATFORM,
        "display_name": "ELARA",
    }
    
    result = {**platform_info, **platform_data, "is_running": is_running}
    return result


def check_platform_compatibility() -> dict:
    """Check platform compatibility and feature availability.
    
    Returns:
        dict: Feature parity and limitations report
    """
    from elara.adapters.network import should_expose_on_lan, get_phone_access_url
    
    report = {
        "platform": CURRENT_PLATFORM,
        "compatible": True,
        "features": {
            "chat": True,
            "whatsapp": True,
            "provider_freellm": True,
            "provider_ollama": True,
            "provider_gemini": True,
            "provider_magnitude": True,
            "local_storage": True,
            "remote_access": False,  # Default secure
            "background_execution": False,
        },
        "limitations": [],
    }
    
    # Platform-specific adjustments
    if IS_TERMUX:
        report["features"]["background_execution"] = True
        report["features"]["remote_access"] = True  # Phone access
        report["features"]["pkg_manager"] = False  # pkg not accessible from adb shell
        report["limitations"] = [
            "pkg commands not accessible from adb shell (Android permission restriction)",
            "run-as not available (app not debuggable)",
            "su not available",
            "Some Python packages may need manual installation",
        ]
        report["features"]["pkg_manager"] = False
        
    elif IS_LINUX:
        report["features"]["background_execution"] = True
        report["features"]["remote_access"] = True  # Can bind to 0.0.0.0
        report["features"]["systemd_service"] = True
        report["limitations"] = []
        
    elif IS_MACOS:
        report["features"]["background_execution"] = True
        report["features"]["remote_access"] = True
        report["features"]["launchd_service"] = True
        report["limitations"] = []
        
    elif IS_WINDOWS:
        report["features"]["background_execution"] = True
        report["features"]["remote_access"] = True
        report["features"]["windows_service"] = True
        report["limitations"] = []
    
    # Core features always available
    report["features"]["chat"] = True
    report["features"]["whatsapp"] = True
    report["features"]["provider_freellm"] = True
    report["features"]["storage"] = True
    
    return report


# CLI entry point when run directly
if __name__ == "__main__":
    import sys
    
    if len(sys.argv) > 1 and sys.argv[1] in ("--start", "-s"):
        # Start server
        blocking = "--blocking" in sys.argv
        lifecycle = start_server(blocking=blocking)
        
        if lifecycle.started:
            print(f"ELARA started on {get_bind_address()}")
            print(f"Platform: {CURRENT_PLATFORM}")
            
            if IS_TERMUX:
                status = termux_get_status()
                print(f"Termux status: running={status['running']}, health={status['health']}")
            elif not is_local_only():
                print(f"LAN access: {get_phone_access_url()}")
            
            # Wait for exit
            try:
                while lifecycle.is_running:
                    cmd = input("ELARA> ")
                    if cmd.strip().lower() in ("exit", "quit"):
                        break
            except (EOFError, KeyboardInterrupt):
                pass
            
            # Stop server
            stop_server(lifecycle)
            print("ELARA stopped")
        else:
            print("Failed to start ELARA")
            
    elif len(sys.argv) > 1 and sys.argv[1] in ("--stop", "-S"):
        # Find and stop running instance
        from elara.adapters.runtime import get_service_manager_instance
        sm = get_service_manager_instance()
        # Try to stop via service manager
        print("Stopping ELARA...")
        
    elif len(sys.argv) > 1 and sys.argv[1] in ("--status", "-S"):
        # Show status
        status = get_status()
        print(f"ELARA Status: {status}")
        
    elif len(sys.argv) > 1 and sys.argv[1] in ("--check", "-c"):
        # Check platform compatibility
        report = check_platform_compatibility()
        print(f"Platform: {report['platform']}")
        print(f"Compatible: {report['compatible']}")
        print(f"\nFeatures:")
        for feat, available in report["features"].items():
            print(f"  {feat}: {'✅' if available else '❌'}")
        print(f"\nLimitations:")
        for lim in report["limitations"]:
            print(f"  - {lim}")
            
    else:
        # Interactive mode
        print(f"ELARA {CURRENT_PLATFORM} - Type 'exit' to quit")
        print(f"Platform: {CURRENT_PLATFORM}")
        print(f"Server config: {get_bind_address()}")
        
        # Try to start server in background
        lifecycle = start_server(blocking=False)
        
        if lifecycle.is_running:
            print(f"Server running at {get_bind_address()}")
        else:
            print("Server could not start - checking...")
        
        # Interactive loop
        while True:
            try:
                message = input("You: ")
            except (EOFError, KeyboardInterrupt):
                break
            
            if not message.strip():
                continue
            
            if message.strip().lower() in ("exit", "quit"):
                break
            
            try:
                from elara.core import ElaraCore
                from elara.providers import create_provider_router
                from elara.config import ElaraSettings
                
                settings = ElaraSettings.from_environment()
                provider_router = create_provider_router(settings)
                elara = ElaraCore(settings=settings, provider_router=provider_router)
                response = elara.process(message)
                print(f"ELARA: {response.content}")
            except Exception as exc:
                print(f"ELARA ERROR: {exc}")
    
    # Cleanup
    if 'lifecycle' in dir() and lifecycle.is_running:
        stop_server(lifecycle)

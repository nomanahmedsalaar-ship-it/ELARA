"""Foreground lifecycle command for the independent security Guardian."""

from __future__ import annotations

import argparse
import asyncio
import signal

from elara.cli.formatters import print_error, print_info
from elara.security.guardian import GuardianConfig, SecurityGuardian


def add_arguments(parser: argparse.ArgumentParser) -> None:
    """Add Guardian daemon options."""
    parser.add_argument(
        "--socket",
        help="Override the Guardian Unix socket path (or use ELARA_SECURITY_SOCKET)",
    )


async def _serve(socket_path: str | None = None) -> int:
    config = GuardianConfig(socket_path=socket_path) if socket_path else GuardianConfig()
    guardian = SecurityGuardian(config)
    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except (NotImplementedError, RuntimeError):
            pass

    try:
        await guardian.start()
        print_info(f"Security Guardian running at {config.socket_path}")
        print_info(f"Token file: {config.token_file}")
        await stop_event.wait()
        return 0
    except (OSError, RuntimeError) as exc:
        print_error(f"Could not start Security Guardian: {exc}")
        return 1
    finally:
        await guardian.stop()


def run(args: argparse.Namespace) -> int:
    """Run the Guardian daemon in the foreground."""
    return asyncio.run(_serve(args.socket))

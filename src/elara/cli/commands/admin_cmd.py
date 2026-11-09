"""elara admin create — first-run admin bootstrap command.

Usage:
    elara admin create [--password PASSWORD] [--email EMAIL]

The command is disabled by default. The operator must enable it
explicitly by setting the environment variable
ELARA_ADMIN_BOOTSTRAP=1.  The admin password is read from the
ELARA_ADMIN_PASSWORD environment variable or from the --password
argument.  Every password is validated against the strength policy:

    * at least 12 characters
    * one uppercase letter
    * one lowercase letter
    * one digit
    * one symbol

After the first admin exists the command refuses to run: it
self-disables, so no further admin can be bootstrapped.

Typical flow:
    ELARA_ADMIN_BOOTSTRAP=1 ELARA_ADMIN_PASSWORD='Some!Str0ngP4ss' \
        elara admin create
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timezone

from elara.cli.exceptions import CLIError
from elara.cli.formatters import console, print_error, print_info, print_success

# ---------------------------------------------------------------------------
# Password strength policy
# ---------------------------------------------------------------------------

_MIN_PASSWORD_LENGTH = 12
_PASSWORD_POLICY = (
    "at least 12 characters, one uppercase letter, one lowercase letter, "
    "one digit and one symbol"
)


def _is_strong_password(password: str) -> bool:
    """Return True when *password* satisfies the strength policy."""
    if len(password) < _MIN_PASSWORD_LENGTH:
        return False
    has_lower = any(ch.islower() for ch in password)
    has_upper = any(ch.isupper() for ch in password)
    has_digit = any(ch.isdigit() for ch in password)
    has_symbol = any((not ch.isalnum()) for ch in password)
    return has_lower and has_upper and has_digit and has_symbol


def _admin_count() -> int:
    """Count existing admin users in the real in-memory store."""
    from elara.api.auth_routes import _users

    return sum(1 for user in _users.values() if user.get("role") == "admin")


def create_admin(email: str, password: str) -> dict:
    """Create the first admin user in the real store.

    Raises CLIError when the command has already self-disabled (an admin
    exists) or when the password fails the strength policy.
    """
    from elara.api.auth_routes import _users, _users_lock, _hash_password

    if _admin_count() > 0:
        raise CLIError(
            "Admin already exists — this command has self-disabled. "
            "Contact an administrator."
        )
    if not _is_strong_password(password):
        raise CLIError(
            f"Password does not meet strength policy: {_PASSWORD_POLICY}"
        )

    with _users_lock:
        _users[email] = {
            "email": email,
            "password": _hash_password(password),
            "role": "admin",
            "name": email.split("@")[0].title() or email,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
    return _users[email]


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------


def add_arguments(parser: argparse.ArgumentParser) -> None:
    """Add command-specific arguments."""
    parser.add_argument(
        "--password",
        help=(
            "Admin password (or set the ELARA_ADMIN_PASSWORD environment "
            "variable). Must meet the strength policy."
        ),
    )
    parser.add_argument(
        "--email",
        default="admin@elara.local",
        help="Admin email address (default: admin@elara.local).",
    )


def run(args: argparse.Namespace) -> int:
    """Run 'elara admin create'."""
    # Env-gating: bootstrap is opt-in via ELARA_ADMIN_BOOTSTRAP=1
    if os.environ.get("ELARA_ADMIN_BOOTSTRAP", "0") != "1":
        print_error(
            "Admin bootstrap disabled: set ELARA_ADMIN_BOOTSTRAP=1 to enable."
        )
        return 1

    password = args.password or os.environ.get("ELARA_ADMIN_PASSWORD")
    if not password:
        print_error(
            "Missing password: pass --password or set the "
            "ELARA_ADMIN_PASSWORD environment variable."
        )
        return 1

    try:
        create_admin(args.email, password)
    except CLIError as exc:
        print_error(str(exc))
        return exc.exit_code

    print_success(f"Admin user '{args.email}' created (role=admin).")
    print_info(
        "Self-disabled: this command refuses to run once an admin exists "
        "(any further invocation fails with exit code 1)."
    )
    return 0


def _build_parser() -> argparse.ArgumentParser:
    """Build the argument parser for this command."""
    parser = argparse.ArgumentParser(
        prog="elara admin create",
        description=(
            "Create the first ELARA admin. Requires ELARA_ADMIN_BOOTSTRAP=1 "
            "and a password that meets the strength policy."
        ),
    )
    add_arguments(parser)
    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entry point: parse args, run the command, return exit code."""
    parser = _build_parser()
    args = parser.parse_args(argv)
    return run(args)


if __name__ == "__main__":
    sys.exit(main())

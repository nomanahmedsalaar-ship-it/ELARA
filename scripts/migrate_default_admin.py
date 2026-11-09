#!/usr/bin/env python3
"""One-time migration: flag the old default admin for forced password change.

Deployed once after upgrading to the default-admin-seed-free code:

    python scripts/migrate_default_admin.py

Detection: the default admin is identified by email (admin@elara.local)
and the known legacy password (admin123). If such an account exists and
verifies against that password, the account is flagged so that:

    * the next login is refused with "Password change required", and
    * the operator must set a new password via POST /v1/auth/change-password.

If a custom admin@elara.local already exists, or the default admin was
already rotated, the script is a no-op.
"""

from __future__ import annotations

import os
import sys

# Make the package importable regardless of the current working directory
# (e.g. when run from a different directory or a cron job).
_HERE = os.path.dirname(os.path.abspath(__file__))
_SRC = os.path.join(_HERE, "..", "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from elara.api.auth_routes import _users, _users_lock, _verify_password  # noqa: E402

DEFAULT_EMAIL = "admin@elara.local"
DEFAULT_PASS = "admin123"


def migrate() -> bool:
    """Flag the legacy default admin for password rotation. Returns True if flagged."""
    with _users_lock:
        user = _users.get(DEFAULT_EMAIL)
        if user is None or not _verify_password(DEFAULT_PASS, user["password"]):
            print(
                "[migrate] Default admin not present or already rotated; "
                "no action"
            )
            return False
        if user.get("password_change_required"):
            print("[migrate] Default admin already flagged; no action")
            return False
        user["password_change_required"] = True
        user["migrated_from_default"] = True
        print(f"[migrate] Flagged {DEFAULT_EMAIL} for forced password rotation")
        return True


def main() -> int:
    flagged = migrate()
    return 0 if flagged else 0


if __name__ == "__main__":
    sys.exit(main())

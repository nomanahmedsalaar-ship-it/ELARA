"""Script test: the one-time default-admin migration flags the legacy admin."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
# the migration script is a standalone script (not a package)
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from elara.api.auth_routes import _users, _users_lock  # noqa: E402
from elara.api.auth_routes import _hash_password  # noqa: E402

import migrate_default_admin as mig  # the real script file

DEFAULT_EMAIL = "admin@elara.local"
DEFAULT_PASS = "admin123"


@pytest.fixture()
def legacy_default_admin():
    """Simulate the store state a legacy deployment carries."""
    with _users_lock:
        _users[DEFAULT_EMAIL] = {
            "email": DEFAULT_EMAIL,
            "password": _hash_password(DEFAULT_PASS),
            "role": "admin",
            "name": "Admin",
            "created_at": "2026-01-01T00:00:00+00:00",
            "password_change_required": False,
            "migrated_from_default": False,
        }
    yield
    with _users_lock:
        _users.pop(DEFAULT_EMAIL, None)


def test_migration_flags_default_admin(legacy_default_admin):
    flagged = mig.migrate()
    assert flagged is True
    with _users_lock:
        user = _users[DEFAULT_EMAIL]
        assert user["password_change_required"] is True
        assert user["migrated_from_default"] is True


def test_migration_noop_when_already_flagged(legacy_default_admin):
    # already flagged (e.g. by a previous migration run)
    with _users_lock:
        _users[DEFAULT_EMAIL]["password_change_required"] = True
    flagged = mig.migrate()
    assert flagged is False
    with _users_lock:
        assert _users[DEFAULT_EMAIL]["password_change_required"] is True
    # second run: still untouched
    assert mig.migrate() is False


def test_migration_noop_for_custom_admin():
    # only a custom admin exists: the legacy default must not be flagged
    with _users_lock:
        _users["custom@example.com"] = {
            "email": "custom@example.com",
            "password": _hash_password("Secret123!"),
            "role": "admin",
            "name": "Custom",
            "created_at": "2026-01-01T00:00:00+00:00",
            "password_change_required": False,
            "migrated_from_default": False,
        }
    flagged = mig.migrate()
    assert flagged is False
    with _users_lock:
        # migration must not touch the custom admin at all
        assert _users["custom@example.com"]["password_change_required"] is False
        assert _users["custom@example.com"]["migrated_from_default"] is False
        _users.pop("custom@example.com", None)


def test_migration_noop_when_no_default_admin():
    with _users_lock:
        _users.pop(DEFAULT_EMAIL, None)
    flagged = mig.migrate()
    assert flagged is False
    with _users_lock:
        assert DEFAULT_EMAIL not in _users

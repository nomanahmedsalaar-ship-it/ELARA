"""CLI tests: `elara admin create` — first run, second run, env gating.

The command manipulates the ELARA package's real in-memory user store,
so both the bootstrapping flow (A4) and the self-disable chain
(A4 -> A5) are exercised against real code — no mocks of the store or
of the HTTP endpoints.
"""

from __future__ import annotations

import contextlib
import io
import os
import subprocess
import sys
import shutil
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from elara.cli.commands import admin_cmd  # noqa: E402
from elara.api.auth_routes import _users, _users_lock  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
ELARA_JWT_SECRET = os.environ["ELARA_JWT_SECRET"]
ELARA_ADMIN_BOOTSTRAP = "1"
ELARA_ADMIN_PASSWORD = "Str0ng!Passw0rd"
ADMIN_EMAIL = "admin@elara.local"
ELARA = shutil.which("elara") or str(Path(sys.executable).resolve().parent / "elara")


@contextlib.contextmanager
def _bootstrap_env():
    """Temporarily expose the bootstrap env vars to the CLI process."""
    old = {k: os.environ.get(k) for k in ("ELARA_ADMIN_BOOTSTRAP", "ELARA_ADMIN_PASSWORD")}
    os.environ["ELARA_ADMIN_BOOTSTRAP"] = ELARA_ADMIN_BOOTSTRAP
    os.environ["ELARA_ADMIN_PASSWORD"] = ELARA_ADMIN_PASSWORD
    try:
        yield
    finally:
        for key, value in old.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def _reset_store():
    """Restore the in-memory store to a fresh-import state."""
    from elara.api.auth_routes import _users as _fresh, _users_lock as _fresh_lock

    global _users, _users_lock
    _users = _fresh
    _users_lock = _fresh_lock
    _users.clear()


def _set_bootstrap_env():
    """Env used by every successful bootstrap run."""
    return {"ELARA_ADMIN_BOOTSTRAP": ELARA_ADMIN_BOOTSTRAP,
            "ELARA_ADMIN_PASSWORD": ELARA_ADMIN_PASSWORD}


def _run_cli(args, env_extra=None):
    """Run the real `elara` console script from the repository root."""
    env = dict(os.environ)
    if env_extra:
        env.update(env_extra)
    return subprocess.run(
        [ELARA] + args, cwd=ROOT, env=env, capture_output=True, text=True
    )


# ---------------------------------------------------------------------------
# A4 — first run creates the admin; the real login endpoint works
# ---------------------------------------------------------------------------

def test_cli_admin_create_first_run():
    _reset_store()
    with _bootstrap_env():
        code = admin_cmd.main(
            ["--password", ELARA_ADMIN_PASSWORD, "--email", ADMIN_EMAIL]
        )
    assert code == 0, "first bootstrap run must succeed"

    # admin really exists in the real store
    with _users_lock:
        assert ADMIN_EMAIL in _users
        assert _users[ADMIN_EMAIL]["role"] == "admin"
        # a freshly bootstrapped admin is NOT a migrated default admin
        assert "password_change_required" not in _users[ADMIN_EMAIL]
        from elara.api.auth_routes import _verify_password

        assert _verify_password(
            ELARA_ADMIN_PASSWORD, _users[ADMIN_EMAIL]["password"]
        )

    # real login endpoint: the created admin can authenticate
    app = FastAPI()
    from elara.api import auth_routes as ar

    ar.register_routes(app)
    client = TestClient(app)
    response = client.post(
        "/v1/auth/login",
        json={"email": ADMIN_EMAIL, "password": ELARA_ADMIN_PASSWORD},
    )
    assert response.status_code == 200
    assert response.json()["role"] == "admin"


# ---------------------------------------------------------------------------
# A5 — second run fails: the command self-disables
# ---------------------------------------------------------------------------

def test_cli_admin_create_fails_when_admin_exists():
    # Note: A4 ran first; the store still holds the admin bootstrapped by A4.
    with _bootstrap_env():
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            code = admin_cmd.main(
                ["--password", "Another!Str0ngP4ss", "--email", ADMIN_EMAIL]
            )
        assert code == 1, "second run must be refused"
        assert "Admin already exists" in buf.getvalue()


# ---------------------------------------------------------------------------
# A9 — CLI requires ELARA_ADMIN_BOOTSTRAP=1 (+ password source)
# ---------------------------------------------------------------------------

def test_cli_requires_bootstrap_env():
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        code = admin_cmd.main(["--password", ELARA_ADMIN_PASSWORD])
    assert code == 1
    assert "bootstrap disabled" in buf.getvalue().lower()


def test_cli_requires_password_source():
    _reset_store()
    os.environ["ELARA_ADMIN_BOOTSTRAP"] = ELARA_ADMIN_BOOTSTRAP
    try:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            code = admin_cmd.main(["--email", ADMIN_EMAIL])
        assert code == 1
        assert "Missing password" in buf.getvalue()
    finally:
        os.environ.pop("ELARA_ADMIN_BOOTSTRAP", None)


# ---------------------------------------------------------------------------
# A10 — CLI enforces password strength (12+ chars, upper, lower, digit, symbol)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    ("weak", "reason"),
    [
        ("Short1!", "too short (<12)"),
        ("alllowercase1!", "no uppercase letter"),
        ("ALLUPPERCASE1!", "no lowercase letter"),
        ("NoSymbolHere1", "no symbol"),
        ("NoDigits1!", "no digit"),
    ],
)
def test_cli_rejects_weak_password(weak, reason):
    _reset_store()
    with _bootstrap_env():
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            code = admin_cmd.main(
                ["--password", weak, "--email", ADMIN_EMAIL]
            )
        assert code == 1, f"weak password must be rejected ({reason})"
        assert "strength policy" in buf.getvalue().lower()


# ---------------------------------------------------------------------------
# subprocess smoke: the real console entry point (`elara admin create`)
# ---------------------------------------------------------------------------

def test_console_entry_point_without_env_is_disabled():
    result = _run_cli(["admin", "create"])
    assert result.returncode == 1
    assert "bootstrap disabled" in result.stdout


def test_console_entry_point_first_run():
    result = _run_cli(
        ["admin", "create"],
        env_extra=_set_bootstrap_env(),
    )
    assert result.returncode == 0

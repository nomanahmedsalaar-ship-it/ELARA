"""Auth API — JWT login/register/me with role-based access.

Real backend endpoints using python-jose for JWT.
Users stored in an in-memory dict (SQLite migration-ready).
"""
from __future__ import annotations

import hashlib
import logging
import os
import secrets
import sqlite3
import threading
import uuid
from pathlib import Path
import time
from datetime import datetime, timezone
from typing import Any
import asyncio
from functools import wraps

from fastapi import FastAPI, HTTPException, Request, Response, status
from jose import JWTError
from pydantic import BaseModel, Field

from elara.config import ElaraSettings
from elara.paths import get_data_dir

logger = logging.getLogger("elara.api.auth")

# ---------------------------------------------------------------------------
# Password hashing (PBKDF2 with random salt — stdlib only, no external deps)
# ---------------------------------------------------------------------------

_HASH_PREFIX = "pbkdf2_sha256"


def _hash_password(password: str) -> str:
    """Hash a password with PBKDF2-SHA256 and a random 16-byte salt."""
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        100_000,  # OWASP recommended minimum
    )
    return f"{_HASH_PREFIX}${salt}${dk.hex()}"


def _verify_password(password: str, stored_hash: str) -> bool:
    """Verify a password against a stored PBKDF2 hash."""
    try:
        prefix, salt, expected_hex = stored_hash.split("$", 2)
    except ValueError:
        return False
    if prefix != _HASH_PREFIX:
        return False
    dk = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        100_000,
    )
    return secrets.compare_digest(dk.hex(), expected_hex)


# ---------------------------------------------------------------------------
# Persistent SQLite user store with an in-memory read-through cache.
# ---------------------------------------------------------------------------

_users_lock = threading.RLock()
_users: dict[str, dict[str, Any]] = {}
_users_loaded = False


def _users_db_path() -> Path:
    """Return the canonical auth DB, importing a legacy working-dir DB once."""
    from elara.data_migration import migrate_legacy_sqlite_database

    destination = get_data_dir() / "auth_users.db"
    legacy_candidates = (
        Path.cwd() / "data" / "auth_users.db",
        Path(__file__).resolve().parents[3] / "data" / "auth_users.db",
    )
    try:
        for legacy in dict.fromkeys(path.resolve() for path in legacy_candidates):
            if migrate_legacy_sqlite_database(legacy, destination):
                logger.info("Migrated legacy auth database from %s to %s", legacy, destination)
                break
            if destination.exists():
                break
    except Exception:
        logger.exception("Legacy auth database migration failed; source was preserved")
        raise
    return destination


def _connect_users_db() -> sqlite3.Connection:
    path = _users_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path.parent, 0o700)
    except OSError:
        pass
    connection = sqlite3.connect(path, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute(
        """CREATE TABLE IF NOT EXISTS guest_identities (
            guest_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            created_at TEXT NOT NULL,
            token_version INTEGER NOT NULL DEFAULT 0,
            linked_google_email TEXT
        )"""
    )
    guest_columns = {row["name"] for row in connection.execute("PRAGMA table_info(guest_identities)").fetchall()}
    if "linked_google_email" not in guest_columns:
        connection.execute("ALTER TABLE guest_identities ADD COLUMN linked_google_email TEXT")
    connection.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_guest_linked_google_email "
        "ON guest_identities(linked_google_email) WHERE linked_google_email IS NOT NULL"
    )
    connection.execute(
        """CREATE TABLE IF NOT EXISTS guest_recovery_codes (
            guest_id TEXT PRIMARY KEY REFERENCES guest_identities(guest_id) ON DELETE CASCADE,
            code_hash TEXT NOT NULL UNIQUE,
            created_at TEXT NOT NULL
        )"""
    )
    connection.execute(
        """CREATE TABLE IF NOT EXISTS household_settings (
            setting_key TEXT PRIMARY KEY,
            setting_value TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            updated_by TEXT NOT NULL
        )"""
    )
    connection.execute(
        """CREATE TABLE IF NOT EXISTS users (
            email TEXT PRIMARY KEY COLLATE NOCASE,
            password TEXT NOT NULL,
            role TEXT NOT NULL,
            name TEXT NOT NULL,
            created_at TEXT NOT NULL,
            password_change_required INTEGER NOT NULL DEFAULT 0,
            migrated_from_default INTEGER NOT NULL DEFAULT 0
        )"""
    )
    columns = {row["name"] for row in connection.execute("PRAGMA table_info(users)").fetchall()}
    if "account_status" not in columns:
        connection.execute("ALTER TABLE users ADD COLUMN account_status TEXT NOT NULL DEFAULT 'approved'")
    if "token_version" not in columns:
        connection.execute("ALTER TABLE users ADD COLUMN token_version INTEGER NOT NULL DEFAULT 0")
    if "google_verified" not in columns:
        connection.execute("ALTER TABLE users ADD COLUMN google_verified INTEGER NOT NULL DEFAULT 0")
    connection.commit()
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return connection



def _guest_mode_enabled() -> bool:
    """Guest access is opt-in and remains off until a verified household Admin enables it."""
    connection = _connect_users_db()
    try:
        admin = connection.execute(
            "SELECT 1 FROM users WHERE role='admin' AND google_verified=1 AND account_status='approved' LIMIT 1"
        ).fetchone()
        if admin is None:
            return False
        row = connection.execute(
            "SELECT setting_value FROM household_settings WHERE setting_key='guest_mode_enabled'"
        ).fetchone()
        return bool(row and row["setting_value"] == "true")
    finally:
        connection.close()


def _set_guest_mode_enabled(enabled: bool, updated_by: str) -> None:
    """Persist the Admin-controlled Guest Mode flag; absence of a row means disabled."""
    connection = _connect_users_db()
    try:
        connection.execute("BEGIN IMMEDIATE")
        admin = connection.execute(
            "SELECT 1 FROM users WHERE email=? COLLATE NOCASE AND role='admin' AND google_verified=1 AND account_status='approved'",
            (updated_by.strip().lower(),),
        ).fetchone()
        if admin is None:
            raise HTTPException(status_code=403, detail="Verified household Admin required")
        connection.execute(
            """INSERT INTO household_settings(setting_key, setting_value, updated_at, updated_by)
               VALUES ('guest_mode_enabled', ?, ?, ?)
               ON CONFLICT(setting_key) DO UPDATE SET
                 setting_value=excluded.setting_value,
                 updated_at=excluded.updated_at,
                 updated_by=excluded.updated_by""",
            ("true" if enabled else "false", datetime.now(timezone.utc).isoformat(), updated_by.strip().lower()),
        )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def is_google_verified_user(identity: str) -> bool:
    """Return whether an email or linked stable guest identity has an approved Google account."""
    normalized = str(identity or "").strip().lower()
    if not normalized:
        return False
    connection = _connect_users_db()
    try:
        row = connection.execute(
            """SELECT u.google_verified, u.account_status
               FROM users u
               LEFT JOIN guest_identities g ON g.linked_google_email=u.email
               WHERE u.email=? COLLATE NOCASE OR g.guest_id=?""",
            (normalized, identity),
        ).fetchone()
        return bool(row and row["google_verified"] and row["account_status"] == "approved")
    finally:
        connection.close()


def _ensure_users_loaded() -> None:
    """Load persisted accounts once, preserving users seeded by callers/tests."""
    global _users_loaded
    with _users_lock:
        if _users_loaded:
            return
        connection = _connect_users_db()
        try:
            rows = connection.execute("SELECT * FROM users").fetchall()
        finally:
            connection.close()
        for row in rows:
            _users.setdefault(row["email"], {
                "email": row["email"],
                "password": row["password"],
                "role": row["role"],
                "name": row["name"],
                "created_at": row["created_at"],
                "password_change_required": bool(row["password_change_required"]),
                "migrated_from_default": bool(row["migrated_from_default"]),
                "account_status": row["account_status"],
            })
        _users_loaded = True


def _persist_user(user: dict[str, Any]) -> None:
    """Durably save one account before returning a successful auth response."""
    connection = _connect_users_db()
    try:
        connection.execute(
            """INSERT INTO users
               (email, password, role, name, created_at,
                password_change_required, migrated_from_default)
               VALUES (?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(email) DO UPDATE SET
                 password=excluded.password, role=excluded.role,
                 name=excluded.name, created_at=excluded.created_at,
                 password_change_required=excluded.password_change_required,
                 migrated_from_default=excluded.migrated_from_default""",
            (
                user["email"], user["password"], user["role"], user.get("name", ""),
                user["created_at"], int(bool(user.get("password_change_required"))),
                int(bool(user.get("migrated_from_default"))),
            ),
        )
        connection.commit()
    finally:
        connection.close()

def _get_or_create_google_user(email: str, name: str = "") -> dict[str, Any]:
    """Create or mark an account as Google-verified after validated Google OAuth."""
    normalized_email = email.strip().lower()
    connection = _connect_users_db()
    try:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            "SELECT * FROM users WHERE email = ? COLLATE NOCASE",
            (normalized_email,),
        ).fetchone()
        if row is not None:
            connection.execute(
                "UPDATE users SET google_verified=1, "
                "account_status=CASE WHEN account_status='pending' THEN 'approved' ELSE account_status END "
                "WHERE email=? COLLATE NOCASE",
                (normalized_email,),
            )
            user = dict(row)
            user["google_verified"] = 1
            if user.get("account_status") == "pending":
                user["account_status"] = "approved"
        else:
            count = connection.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            user = {
                "email": normalized_email,
                "password": _hash_password(secrets.token_urlsafe(48)),
                "role": "admin" if count == 0 else "reader",
                "name": name.strip() or normalized_email.split("@")[0],
                "created_at": datetime.now(timezone.utc).isoformat(),
                "account_status": "approved",
                "google_verified": 1,
            }
            connection.execute(
                """INSERT INTO users
                   (email, password, role, name, created_at,
                    password_change_required, migrated_from_default,
                    account_status, google_verified)
                   VALUES (?, ?, ?, ?, ?, 0, 0, ?, 1)""",
                (user["email"], user["password"], user["role"],
                 user["name"], user["created_at"], user["account_status"]),
            )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()
    with _users_lock:
        _users[normalized_email] = user
    return user


# ---------------------------------------------------------------------------
# Rate limiting — per-session + per-IP (sliding-window)
# ---------------------------------------------------------------------------

# Rate limit window (seconds) and max requests per window, configurable via env:
#   ELARA_RATE_LIMIT_WINDOW (default 60) — sliding window duration
#   ELARA_RATE_LIMIT_MAX   (default 100) — max requests per window
# A single in-memory dict keyed by (scope, key) with a deque of timestamps.
# In production, replace this in-memory limiter with a Redis-backed
# sliding-window or token-bucket rate limiter so that limits are shared
# across multiple API workers.

_RATE_LIMIT_WINDOW = int(os.environ.get("ELARA_RATE_LIMIT_WINDOW", "60"))
_RATE_LIMIT_MAX = int(os.environ.get("ELARA_RATE_LIMIT_MAX", "100"))
_rate_state: dict[str, dict[str, Any]] = {}
_rate_lock = threading.Lock()


def _rate_limit_key(scope: str, key: str) -> str:
    """Build a unique rate-limit key: scope:normalized_key."""
    return f"{scope}:{key.lower()}"


def _is_rate_limited(key: str, max_req: int | None = None, window: int = 60) -> bool:
    """Check if a key has exceeded the rate limit using a sliding window.

    Note: does NOT record the request. Use _record_rate_limit to record.
    """
    now = time.monotonic()
    max_req = max_req or _RATE_LIMIT_MAX
    window = window or _RATE_LIMIT_WINDOW
    with _rate_lock:
        entry = _rate_state.get(key)
        if entry is None:
            return False
        # Prune timestamps outside the current window
        entry["count"] = sum(1 for t in entry["timestamps"] if t > now - window)
        return entry["count"] >= max_req


def _record_rate_limit(key: str) -> None:
    """Record a request for the given key."""
    now = time.monotonic()
    with _rate_lock:
        entry = _rate_state.get(key)
        if entry is None:
            _rate_state[key] = {"window_start": now, "timestamps": [now]}
        else:
            entry["timestamps"].append(now)


def _clear_rate_limits() -> None:
    """Clear all rate-limit state (useful for testing / restart)."""
    with _rate_lock:
        _rate_state.clear()


# ---------------------------------------------------------------------------
# Rate limiting decorator — applies per-IP + per-session limits to a route
# ---------------------------------------------------------------------------

def rate_limit(
    max_requests: int | None = None,
    window_seconds: int | None = None,
):
    """Decorator that enforces per-IP + per-session (or per-credential) rate limits
    on a route handler.

    Args:
        max_requests: Override the global rate limit count for this route.
        window_seconds: Override the global rate limit window for this route.
    """
    window = window_seconds or _RATE_LIMIT_WINDOW
    max_req = max_requests or _RATE_LIMIT_MAX

    def decorator(func):
        # Detect whether the original handler is async
        is_async = asyncio.iscoroutinefunction(func)

        def make_wrapper(wrapped):
            @wraps(wrapped)
            async def wrapper(*args, **kwargs):
                request = next(
                    (value for value in (*args, *kwargs.values()) if isinstance(value, Request)),
                    None,
                )
                if request is None:
                    raise RuntimeError("Rate-limited endpoint must accept a Request")
                # Per-IP key
                request_client = request.client
                ip_key = request_client.host if request_client else "unknown"
                ip_limit_key = _rate_limit_key("ip", ip_key)

                if _is_rate_limited(ip_limit_key, max_req=max_req, window=window):
                    raise HTTPException(
                        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                        detail=f"Rate limit exceeded for IP {ip_key}. Try again later.",
                    )

                # Per-session key: derive from the Authorization header bearer token's
                # sid claim, or from X-API-Key, or from the remote IP when no token.
                session_key = ip_key  # default to IP when no session info
                auth = request.headers.get("Authorization", "")
                if auth.startswith("Bearer "):
                    token = auth[len("Bearer "):].strip()
                    try:
                        claims = _decode_access_token(token)
                        session_key = claims.get("sid") or session_key
                    except JWTError:
                        pass  # fall back to IP-based limit
                elif request.headers.get("X-API-Key"):
                    x_api_key = request.headers.get("X-API-Key")
                    if x_api_key:
                        session_key = x_api_key

                session_limit_key = _rate_limit_key("session", session_key)

                if _is_rate_limited(session_limit_key, max_req=max_req, window=window):
                    raise HTTPException(
                        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                        detail=f"Rate limit exceeded for session {session_key}. Try again later.",
                    )

                # Record both limits (only reached when not limited)
                _record_rate_limit(ip_limit_key)
                _record_rate_limit(session_limit_key)

                return await wrapped(*args, **kwargs)

            return wrapper

        if is_async:
            return make_wrapper(func)
        else:
            # Sync handler: make wrapper also sync
            @wraps(func)
            def sync_wrapper(*args, **kwargs):
                request = next(
                    (value for value in (*args, *kwargs.values()) if isinstance(value, Request)),
                    None,
                )
                if request is None:
                    raise RuntimeError("Rate-limited endpoint must accept a Request")
                # Per-IP key
                request_client = request.client
                ip_key = request_client.host if request_client else "unknown"
                ip_limit_key = _rate_limit_key("ip", ip_key)

                if _is_rate_limited(ip_limit_key, max_req=max_req, window=window):
                    raise HTTPException(
                        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                        detail=f"Rate limit exceeded for IP {ip_key}. Try again later.",
                    )

                # Per-session key: derive from the Authorization header bearer token's
                # sid claim, or from X-API-Key, or from the remote IP when no token.
                session_key = ip_key  # default to IP when no session info
                auth = request.headers.get("Authorization", "")
                if auth.startswith("Bearer "):
                    token = auth[len("Bearer "):].strip()
                    try:
                        claims = _decode_access_token(token)
                        session_key = claims.get("sid") or session_key
                    except JWTError:
                        pass  # fall back to IP-based limit
                elif request.headers.get("X-API-Key"):
                    x_api_key = request.headers.get("X-API-Key")
                    if x_api_key:
                        session_key = x_api_key

                session_limit_key = _rate_limit_key("session", session_key)

                if _is_rate_limited(session_limit_key, max_req=max_req, window=window):
                    raise HTTPException(
                        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                        detail=f"Rate limit exceeded for session {session_key}. Try again later.",
                    )

                # Record both limits (only reached when not limited)
                _record_rate_limit(ip_limit_key)
                _record_rate_limit(session_limit_key)

                return func(*args, **kwargs)

            return sync_wrapper

    return decorator

# ---------------------------------------------------------------------------
# JWT helpers
# ---------------------------------------------------------------------------
# JWT helpers
# ---------------------------------------------------------------------------

def _get_jwt_secret() -> str:
    """Return an explicit JWT secret or create a persistent first-run secret.

    An explicitly configured environment secret takes precedence. For normal
    installs ELARA creates a random secret once in its private data directory
    and reuses it across restarts. The file is created exclusively so parallel
    first starts cannot overwrite one another.
    """
    configured = os.environ.get("ELARA_JWT_SECRET", "").strip()
    if configured:
        return configured

    secret_path = get_data_dir() / "jwt_secret.key"
    secret_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(secret_path.parent, 0o700)
    except OSError:
        pass

    try:
        descriptor = os.open(
            secret_path,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL,
            0o600,
        )
    except FileExistsError:
        try:
            secret = secret_path.read_text(encoding="utf-8").strip()
        except OSError as exc:
            raise RuntimeError(
                f"Cannot read ELARA's persistent JWT secret at {secret_path}"
            ) from exc
        if not secret:
            raise RuntimeError(
                f"ELARA's persistent JWT secret is empty: {secret_path}. "
                "Restore the secret from backup; do not delete it while user "
                "sessions exist."
            )
        return secret
    except OSError as exc:
        raise RuntimeError(
            f"Cannot create ELARA's persistent JWT secret at {secret_path}: {exc}"
        ) from exc

    secret = secrets.token_urlsafe(48)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(secret + "\n")
            stream.flush()
            os.fsync(stream.fileno())
    except OSError as exc:
        try:
            secret_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise RuntimeError(
            f"Cannot persist ELARA's JWT secret at {secret_path}: {exc}"
        ) from exc

    try:
        os.chmod(secret_path, 0o600)
    except OSError:
        pass
    return secret


def _create_guest_access_token(guest_id: str) -> str:
    """Create a revocable session token for a server-persisted local guest."""
    from jose import jwt
    connection = _connect_users_db()
    try:
        row = connection.execute(
            "SELECT token_version FROM guest_identities WHERE guest_id=?",
            (guest_id,),
        ).fetchone()
    finally:
        connection.close()
    if row is None:
        raise HTTPException(status_code=401, detail="Guest identity no longer exists")
    now = int(time.time())
    return jwt.encode(
        {
            "sub": guest_id,
            "role": "reader",
            "identity_type": "guest",
            "ver": int(row["token_version"]),
            "iat": now,
            "exp": now + (30 * 24 * 60 * 60),
        },
        _get_jwt_secret(),
        algorithm="HS256",
    )


def _create_access_token(email: str, role: str) -> str:
    from jose import jwt
    normalized = email.strip().lower()
    connection = _connect_users_db()
    try:
        user = connection.execute(
            "SELECT token_version FROM users WHERE email=? COLLATE NOCASE",
            (normalized,),
        ).fetchone()
        linked_guest = connection.execute(
            "SELECT guest_id, token_version FROM guest_identities WHERE linked_google_email=? COLLATE NOCASE",
            (normalized,),
        ).fetchone()
    finally:
        connection.close()
    now = int(time.time())
    if linked_guest is not None:
        payload = {
            "sub": linked_guest["guest_id"],
            "email": normalized,
            "role": role,
            "identity_type": "guest_linked",
            "ver": int(linked_guest["token_version"]),
            "uver": int(user["token_version"]) if user else 0,
            "iat": now,
            "exp": now + (7 * 24 * 60 * 60),
        }
    else:
        payload = {
            "sub": normalized,
            "role": role,
            "ver": int(user["token_version"]) if user else 0,
            "iat": now,
            "exp": now + (7 * 24 * 60 * 60),
        }
    return jwt.encode(payload, _get_jwt_secret(), algorithm="HS256")


def _decode_access_token(token: str) -> dict[str, Any]:
    from jose import jwt
    try:
        return jwt.decode(token, _get_jwt_secret(), algorithms=["HS256"])
    except JWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
        ) from exc


# ---------------------------------------------------------------------------
# Pydantic models
# ---------------------------------------------------------------------------

class LoginRequest(BaseModel):
    email: str = Field(min_length=3)
    password: str = Field(min_length=1)


class RegisterRequest(BaseModel):
    email: str = Field(min_length=3)
    password: str = Field(min_length=6)
    name: str = Field(default="", min_length=0, max_length=200)
    role: str = Field(default="reader", pattern="^(admin|editor|reader)$")


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str
    email: str
    name: str


class UserResponse(BaseModel):
    email: str
    name: str
    role: str
    created_at: str
    identity_type: str = "google"


class ChangePasswordRequest(BaseModel):
    email: str = Field(min_length=3)
    current_password: str = Field(min_length=1)
    new_password: str = Field(min_length=1)

class GuestModeRequest(BaseModel):
    enabled: bool


class GuestRecoveryRequest(BaseModel):
    recovery_code: str = Field(min_length=32, max_length=128)


# ---------------------------------------------------------------------------
# Role-based permission helper
# ---------------------------------------------------------------------------

def has_permission(role: str | None, required: str) -> bool:
    if role == "admin":
        return True
    if role == "editor" and required in ("editor", "reader"):
        return True
    if role == "reader" and required == "reader":
        return True
    return False


# ---------------------------------------------------------------------------
# Dependency injection helpers
# ---------------------------------------------------------------------------


def validate_active_user_claims(claims: dict[str, Any]) -> dict[str, Any]:
    """Resolve current persisted account status/role for HTTP and WebSocket sessions."""
    identity_type = str(claims.get("identity_type", "google"))
    subject = str(claims.get("sub", "")).strip()
    if not subject:
        raise HTTPException(status_code=401, detail="Invalid token: missing subject")
    if identity_type in {"guest", "guest_linked"}:
        connection = _connect_users_db()
        try:
            guest = connection.execute(
                "SELECT token_version, linked_google_email FROM guest_identities WHERE guest_id=?",
                (subject,),
            ).fetchone()
            if guest is None:
                raise HTTPException(status_code=401, detail="Guest identity no longer exists")
            if int(claims.get("ver", 0)) != int(guest["token_version"]):
                raise HTTPException(status_code=401, detail="This ELARA guest session has been revoked")
            if identity_type == "guest":
                if not _guest_mode_enabled():
                    raise HTTPException(status_code=401, detail="Guest Mode is disabled by the household administrator")
                if guest["linked_google_email"]:
                    raise HTTPException(status_code=401, detail="This guest session has been linked to a Google account")
                return {**claims, "sub": subject, "role": "reader", "identity_type": "guest"}
            email = str(claims.get("email", "")).strip().lower()
            if not email or email != str(guest["linked_google_email"] or "").lower():
                raise HTTPException(status_code=401, detail="Linked Google identity does not match this guest")
            user = connection.execute(
                "SELECT role, account_status, token_version, google_verified FROM users WHERE email=? COLLATE NOCASE",
                (email,),
            ).fetchone()
            if user is None or not user["google_verified"] or user["account_status"] != "approved":
                raise HTTPException(status_code=403, detail="Linked Google account is not active")
            if int(claims.get("uver", -1)) != int(user["token_version"]):
                raise HTTPException(status_code=401, detail="Linked Google account session has been revoked")
            return {
                **claims, "sub": subject, "email": email,
                "role": user["role"], "identity_type": "guest_linked",
            }
        finally:
            connection.close()
    email = subject.lower()
    connection = _connect_users_db()
    try:
        row = connection.execute(
            "SELECT role, account_status, token_version FROM users WHERE email=? COLLATE NOCASE",
            (email,),
        ).fetchone()
    finally:
        connection.close()
    if row is None:
        _ensure_users_loaded()
        with _users_lock:
            user = _users.get(email)
        if user is None:
            raise HTTPException(status_code=401, detail="Account no longer exists")
        role = user.get("role", claims.get("role", ""))
        account_status = user.get("account_status", "approved")
    else:
        role = row["role"]
        account_status = row["account_status"]
        token_version = int(row["token_version"])
    if row is None:
        token_version = int(user.get("token_version", 0))
    if int(claims.get("ver", 0)) != token_version:
        raise HTTPException(status_code=401, detail="This ELARA session has been revoked")
    if account_status != "approved":
        raise HTTPException(status_code=403, detail="This ELARA account is not active")
    if not role:
        raise HTTPException(status_code=401, detail="Account role is unavailable")
    active_claims = dict(claims)
    active_claims["sub"] = email
    active_claims["role"] = role
    return active_claims


def set_browser_session_cookie(
    response: Response,
    request: Request,
    token: str,
    *,
    samesite: str = "strict",
) -> None:
    """Set a same-origin browser session cookie; bearer tokens remain available to API clients."""
    response.set_cookie(
        key="elara_access_token",
        value=token,
        max_age=30 * 24 * 60 * 60,
        httponly=True,
        secure=request.url.scheme == "https",
        samesite=samesite,
        path="/",
    )


def clear_browser_session_cookie(response: Response, request: Request) -> None:
    response.delete_cookie(
        key="elara_access_token",
        path="/",
        httponly=True,
        secure=request.url.scheme == "https",
        samesite="strict",
    )


def require_member_identity(claims: dict[str, Any]) -> dict[str, Any]:
    """Reject unlinked local guests from private member-data APIs."""
    if claims.get("identity_type") == "guest":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="A verified Google account is required for private account data",
        )
    return claims


def get_current_user(request: Request) -> dict[str, Any]:
    """Resolve and validate a browser cookie or API bearer JWT.

    Cookie-authenticated unsafe methods require a same-origin Origin header.
    Raises 401 on missing, malformed, expired or revoked credentials.
    """
    auth = request.headers.get("Authorization", "")
    token = ""
    cookie_authenticated = False
    if auth.startswith("Bearer "):
        token = auth[len("Bearer "):].strip()
    if not token:
        token = request.cookies.get("elara_access_token", "")
        cookie_authenticated = bool(token)
    if cookie_authenticated and request.method.upper() not in {"GET", "HEAD", "OPTIONS"}:
        origin = request.headers.get("origin", "")
        from urllib.parse import urlparse
        parsed_origin = urlparse(origin)
        if (
            not origin
            or parsed_origin.scheme != request.url.scheme
            or parsed_origin.netloc.lower() != request.headers.get("host", "").lower()
        ):
            raise HTTPException(status_code=403, detail="Same-origin Origin header required for cookie-authenticated requests")
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing authorization token",
        )
    claims = validate_active_user_claims(_decode_access_token(token))
    if not claims.get("sub"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token: missing subject",
        )
    if not claims.get("role"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token: missing role",
        )
    return claims


def get_current_identity(request: Request) -> dict | None:
    """Return identity dict resolved from the request, or None for public.

    This is a "soft" probe — it never raises 401. Used by audit middleware
    to attribute requests without enforcing auth.

    Returns:
        dict with keys: type, id, session, role
        - type: "user" | "service" | "public"
        - id: email or service identifier
        - session: session id (sid claim) or empty
        - role: role claim or empty
    """
    auth = request.headers.get("Authorization", "")
    token = auth[len("Bearer "):].strip() if auth.startswith("Bearer ") else ""
    if not token:
        token = request.cookies.get("elara_access_token", "")
    if not token:
        token = request.headers.get("X-API-Key", "")
    if not token:
        return {"type": "public", "id": "", "session": "", "role": ""}

    try:
        claims = _decode_access_token(token)
        return {
            "type": "guest" if claims.get("identity_type") in {"guest", "guest_linked"} else "user",
            "id": claims.get("sub", ""),
            "session": claims.get("sid", ""),
            "role": claims.get("role", ""),
        }
    except (JWTError, HTTPException):
        # Invalid token - treat as public
        return {"type": "public", "id": "", "session": "", "role": ""}


def require_voice_role(request: Request) -> None:
    """Require an editor/admin role for voice endpoints.

    Calls :func:`get_current_user` and checks ``has_permission`` for ``editor``.
    Raises 401 if the token is missing/invalid; 403 if the role is not editor/admin.
    """
    claims = get_current_user(request)
    role = claims.get("role")
    if not has_permission(role, "editor"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Voice editor role required",
        )


# ---------------------------------------------------------------------------
# Route registration
# ---------------------------------------------------------------------------

def register_routes(app: FastAPI) -> None:
    @app.post("/v1/auth/guest", status_code=status.HTTP_201_CREATED)
    def create_guest(request: Request, response: Response) -> dict[str, Any]:
        """Create a durable, isolated local identity only when the Admin enabled Guest Mode."""
        if not _guest_mode_enabled():
            raise HTTPException(status_code=403, detail="Guest Mode is disabled by the household administrator")
        guest_id = uuid.uuid4().hex
        created_at = datetime.now(timezone.utc).isoformat()
        connection = _connect_users_db()
        try:
            connection.execute(
                "INSERT INTO guest_identities(guest_id, name, created_at) VALUES (?, ?, ?)",
                (guest_id, "Guest", created_at),
            )
            connection.commit()
        finally:
            connection.close()
        token = _create_guest_access_token(guest_id)
        set_browser_session_cookie(response, request, token)
        return {
            "identity_type": "guest",
            "user_id": guest_id,
            "name": "Guest",
            "role": "reader",
            "created_at": created_at,
        }

    @app.post("/v1/auth/guest/recovery-code")
    def create_guest_recovery_code(request: Request) -> dict[str, str]:
        """Create or rotate a one-time-display recovery credential for a guest."""
        # register_routes also defines the /auth/me handler named get_current_user;
        # explicitly call the module-level auth dependency to obtain validated claims.
        claims = globals()["get_current_user"](request)
        if claims.get("identity_type") != "guest":
            raise HTTPException(status_code=403, detail="Recovery codes are only for unlinked guest profiles")
        guest_id = str(claims["sub"])
        recovery_code = secrets.token_urlsafe(32)
        code_hash = hashlib.sha256(recovery_code.encode("utf-8")).hexdigest()
        connection = _connect_users_db()
        try:
            connection.execute("BEGIN IMMEDIATE")
            guest = connection.execute(
                "SELECT linked_google_email FROM guest_identities WHERE guest_id=?",
                (guest_id,),
            ).fetchone()
            if guest is None or guest["linked_google_email"]:
                raise HTTPException(status_code=403, detail="This profile is not eligible for guest recovery")
            connection.execute(
                """INSERT INTO guest_recovery_codes(guest_id, code_hash, created_at)
                   VALUES (?, ?, ?)
                   ON CONFLICT(guest_id) DO UPDATE SET
                     code_hash=excluded.code_hash, created_at=excluded.created_at""",
                (guest_id, code_hash, datetime.now(timezone.utc).isoformat()),
            )
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()
        return {"recovery_code": recovery_code, "warning": "Save this code securely. It is shown only once and replaces any previous code."}

    @app.post("/v1/auth/guest/recover")
    def recover_guest(request: Request, response: Response, body: GuestRecoveryRequest) -> dict[str, Any]:
        """Consume a one-time recovery code and issue a fresh guest session."""
        if not _guest_mode_enabled():
            raise HTTPException(status_code=403, detail="Guest Mode is disabled by the household administrator")
        code_hash = hashlib.sha256(body.recovery_code.encode("utf-8")).hexdigest()
        connection = _connect_users_db()
        try:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                """SELECT r.guest_id FROM guest_recovery_codes r
                   JOIN guest_identities g ON g.guest_id=r.guest_id
                   WHERE r.code_hash=? AND g.linked_google_email IS NULL""",
                (code_hash,),
            ).fetchone()
            if row is None:
                raise HTTPException(status_code=401, detail="Invalid or already-used guest recovery code")
            guest_id = str(row["guest_id"])
            consumed = connection.execute(
                "DELETE FROM guest_recovery_codes WHERE guest_id=? AND code_hash=?",
                (guest_id, code_hash),
            ).rowcount
            if consumed != 1:
                raise HTTPException(status_code=401, detail="Invalid or already-used guest recovery code")
            connection.execute(
                "UPDATE guest_identities SET token_version=token_version+1 WHERE guest_id=?",
                (guest_id,),
            )
            guest = connection.execute(
                "SELECT name, created_at FROM guest_identities WHERE guest_id=?",
                (guest_id,),
            ).fetchone()
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()
        token = _create_guest_access_token(guest_id)
        set_browser_session_cookie(response, request, token)
        return {
            "identity_type": "guest",
            "user_id": guest_id,
            "name": guest["name"],
            "role": "reader",
            "created_at": guest["created_at"],
        }

    @app.post("/v1/auth/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
    def register(request: Request, response: Response, body: RegisterRequest) -> TokenResponse:
        email = body.email.strip().lower()
        _ensure_users_loaded()

        # Validate any supplied privilege elevation before entering the
        # transaction. The first account is bootstrapped as admin regardless
        # of the public registration payload; later elevations require an
        # already-authenticated administrator.
        admin_authorized = False
        auth_header = request.headers.get("Authorization", "")
        admin_token = auth_header[len("Bearer "):].strip() if auth_header.startswith("Bearer ") else ""
        cookie_admin_token = not admin_token and bool(request.cookies.get("elara_access_token"))
        if cookie_admin_token:
            # Registration is public for first-account bootstrap. Once an
            # administrator session exists, reject cross-origin cookie use
            # before allowing that cookie to grant elevated account roles.
            origin = request.headers.get("origin", "")
            from urllib.parse import urlparse
            parsed_origin = urlparse(origin)
            if (
                not origin
                or parsed_origin.scheme != request.url.scheme
                or parsed_origin.netloc.lower() != request.headers.get("host", "").lower()
            ):
                raise HTTPException(
                    status_code=403,
                    detail="Same-origin Origin header required for cookie-authenticated registration",
                )
        if not admin_token:
            admin_token = request.cookies.get("elara_access_token", "")
        if admin_token:
            try:
                claims = validate_active_user_claims(_decode_access_token(admin_token))
                admin_authorized = claims.get("role") == "admin"
            except HTTPException:
                admin_authorized = False

        connection = _connect_users_db()
        try:
            # BEGIN IMMEDIATE serializes first-account registration across
            # processes, not just threads in this Python worker.
            connection.execute("BEGIN IMMEDIATE")
            account_count = connection.execute(
                "SELECT COUNT(*) FROM users"
            ).fetchone()[0]
            if account_count == 0:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Google sign-in is required to establish the first household Admin.",
                )
            else:
                if body.role in {"admin", "editor"} and not admin_authorized:
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail="Elevated-role registration requires existing admin authorization. Contact an administrator.",
                    )
                assigned_role = body.role

            user = {
                "email": email,
                "password": _hash_password(body.password),
                "role": assigned_role,
                "name": body.name or email.split("@")[0],
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
            try:
                connection.execute(
                    """INSERT INTO users
                       (email, password, role, name, created_at,
                        password_change_required, migrated_from_default)
                       VALUES (?, ?, ?, ?, ?, 0, 0)""",
                    (user["email"], user["password"], user["role"],
                     user["name"], user["created_at"]),
                )
            except sqlite3.IntegrityError as exc:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Email already registered",
                ) from exc
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

        with _users_lock:
            _users[email] = user
        token = _create_access_token(email, assigned_role)
        logger.info("Registered new user: %s (role=%s)", email, assigned_role)
        set_browser_session_cookie(response, request, token)
        return TokenResponse(
            access_token=token,
            role=assigned_role,
            email=email,
            name=user["name"],
        )

    @app.post("/v1/auth/login", response_model=TokenResponse)
    def login(request: Request, response: Response, body: LoginRequest) -> TokenResponse:
        email = body.email.strip().lower()
        _ensure_users_loaded()
        with _users_lock:
            user = _users.get(email)
        if user is None or not _verify_password(body.password, user["password"]):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid email or password",
            )
        if user.get("account_status", "approved") != "approved":
            raise HTTPException(status_code=403, detail="This ELARA account is not active")
        # Migrated from the old default admin: force a password change before login
        import logging
        logger.debug("login guard: user=%r flags=%r", user.get("email"), user.get("password_change_required"))
        if user.get("password_change_required"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    "Password change required. Use POST /v1/auth/change-password "
                    "to set a new password."
                ),
            )
        token = _create_access_token(email, user["role"])
        logger.info("User logged in: %s", email)
        set_browser_session_cookie(response, request, token)
        return TokenResponse(
            access_token=token,
            role=user["role"],
            email=email,
            name=user.get("name", email),
        )

    @app.get("/v1/auth/me", response_model=UserResponse)
    def get_current_user(request: Request) -> UserResponse:
        # Accept browser HttpOnly cookie or API bearer credential.
        auth = request.headers.get("Authorization", "")
        token = auth[len("Bearer "):].strip() if auth.startswith("Bearer ") else ""
        if not token:
            token = request.cookies.get("elara_access_token", "")
        if not token:
            token = request.headers.get("X-API-Key", "")
        if not token:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Missing authorization token",
            )
        claims = validate_active_user_claims(_decode_access_token(token))
        if claims.get("identity_type") in {"guest", "guest_linked"}:
            connection = _connect_users_db()
            try:
                guest = connection.execute(
                    "SELECT guest_id, name, created_at, linked_google_email FROM guest_identities WHERE guest_id=?",
                    (claims["sub"],),
                ).fetchone()
                linked_user = None
                if guest and guest["linked_google_email"]:
                    linked_user = connection.execute(
                        "SELECT name, role FROM users WHERE email=? COLLATE NOCASE",
                        (guest["linked_google_email"],),
                    ).fetchone()
            finally:
                connection.close()
            if guest is None:
                raise HTTPException(status_code=404, detail="Guest identity not found")
            linked = claims.get("identity_type") == "guest_linked"
            return UserResponse(
                email=(guest["linked_google_email"] if linked else f"guest-{guest['guest_id']}@local.elara"),
                name=(linked_user["name"] if linked and linked_user else guest["name"]),
                role=(claims["role"] if linked else "reader"),
                created_at=guest["created_at"],
                identity_type=("guest_linked" if linked else "guest"),
            )
        email = claims.get("sub", "")
        _ensure_users_loaded()
        with _users_lock:
            user = _users.get(email)
        if user is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="User not found",
            )
        return UserResponse(
            email=user["email"],
            name=user.get("name", user["email"]),
            role=user["role"],
            created_at=user["created_at"],
        )

    @app.get("/v1/auth/household-status")
    def household_status() -> dict[str, bool]:
        connection = _connect_users_db()
        try:
            admin = connection.execute(
                "SELECT 1 FROM users WHERE role='admin' AND google_verified=1 AND account_status='approved' LIMIT 1"
            ).fetchone()
            admin_configured = admin is not None
        finally:
            connection.close()
        return {
            "admin_configured": admin_configured,
            "guest_mode_enabled": _guest_mode_enabled() if admin_configured else False,
        }

    @app.get("/v1/admin/guest-mode")
    def get_guest_mode(request: Request) -> dict[str, bool]:
        current = get_current_user(request)
        if current.role != "admin":
            raise HTTPException(status_code=403, detail="Administrator role required")
        return {"enabled": _guest_mode_enabled()}

    @app.put("/v1/admin/guest-mode")
    def set_guest_mode(request: Request, body: GuestModeRequest) -> dict[str, bool]:
        current = get_current_user(request)
        if current.role != "admin":
            raise HTTPException(status_code=403, detail="Administrator role required")
        _set_guest_mode_enabled(body.enabled, current.email)
        return {"enabled": _guest_mode_enabled()}

    @app.post(
        "/v1/auth/change-password",
        response_model=dict,
        status_code=status.HTTP_200_OK,
    )
    def change_password(request: Request, body: ChangePasswordRequest) -> dict[str, str]:
        """Set a new password for an account flagged by the migration script.

        Only reachable without a JWT: the migrated default admin cannot obtain
        an access token until the password is changed. Ownership is proven by
        supplying the current (old) password.
        """
        email = body.email.strip().lower()
        _ensure_users_loaded()
        with _users_lock:
            user = _users.get(email)
        if user is None or not user.get("password_change_required"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Password change required is not flagged for this account.",
            )
        if not _verify_password(body.current_password, user["password"]):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Current password is incorrect.",
            )
        with _users_lock:
            updated_user = dict(user)
            updated_user["password"] = _hash_password(body.new_password)
            updated_user["password_change_required"] = False
            updated_user["migrated_from_default"] = False
            _persist_user(updated_user)
            user.update(updated_user)
        logger.info("Password changed for migrated admin: %s", email)
        return {"message": "Password changed successfully"}

    @app.post("/v1/auth/logout", response_model=dict, status_code=status.HTTP_200_OK)
    def logout(request: Request, response: Response) -> dict[str, str]:
        """Revoke the current account's JWT version and clear its browser cookie."""
        if request.cookies.get("elara_access_token"):
            origin = request.headers.get("origin", "")
            from urllib.parse import urlparse
            parsed_origin = urlparse(origin)
            if (
                not origin
                or parsed_origin.scheme != request.url.scheme
                or parsed_origin.netloc.lower() != request.headers.get("host", "").lower()
            ):
                raise HTTPException(status_code=403, detail="Same-origin Origin header required for cookie-authenticated requests")
        # Use the soft identity probe to get the current user for audit
        identity = get_current_identity(request)
        email = identity.get("id", "") if identity else ""
        if email:
            connection = _connect_users_db()
            try:
                if identity and identity.get("type") == "guest":
                    connection.execute(
                        "UPDATE guest_identities SET token_version=token_version+1 WHERE guest_id=?",
                        (email,),
                    )
                else:
                    connection.execute(
                        "UPDATE users SET token_version=token_version+1 WHERE email=? COLLATE NOCASE",
                        (email,),
                    )
                connection.commit()
            finally:
                connection.close()
            if not identity or identity.get("type") != "guest":
                with _users_lock:
                    if email in _users:
                        _users[email]["token_version"] = int(_users[email].get("token_version", 0)) + 1
        clear_browser_session_cookie(response, request)
        logger.info("User logged out: %s", email)
        return {"message": "Logged out successfully"}

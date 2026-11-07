"""Auth API — JWT login/register/me with role-based access.

Real backend endpoints using python-jose for JWT.
Users stored in an in-memory dict (SQLite migration-ready).
"""
from __future__ import annotations

import hashlib
import logging
import os
import secrets
import threading
import time
from datetime import datetime, timezone
from typing import Any

from fastapi import FastAPI, HTTPException, Request, status
from pydantic import BaseModel, Field

from elara.config import ElaraSettings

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
# In-memory user store (thread-safe). Replace with SQLite in production.
# ---------------------------------------------------------------------------

_users_lock = threading.Lock()
_users: dict[str, dict[str, Any]] = {}

# Seed a default admin if none exist
def _ensure_default_users() -> None:
    with _users_lock:
        if not _users:
            _users["admin@elara.local"] = {
                "email": "admin@elara.local",
                "password": _hash_password("admin123"),  # hashed; change on first login
                "role": "admin",
                "name": "Admin",
                "created_at": datetime.now(timezone.utc).isoformat(),
            }

_ensure_default_users()


# ---------------------------------------------------------------------------
# JWT helpers
# ---------------------------------------------------------------------------

def _get_jwt_secret() -> str:
    secret = os.environ.get("ELARA_JWT_SECRET", "")
    if not secret:
        raise RuntimeError(
            "ELARA_JWT_SECRET environment variable is not set. "
            "Generate one with: python -c 'import secrets; print(secrets.token_hex(32))'"
        )
    return secret


def _create_access_token(email: str, role: str) -> str:
    from jose import jwt
    payload = {
        "sub": email,
        "role": role,
        "iat": int(time.time()),
        "exp": int(time.time()) + (7 * 24 * 60 * 60),  # 7 days
    }
    return jwt.encode(payload, _get_jwt_secret(), algorithm="HS256")


def _decode_access_token(token: str) -> dict[str, Any]:
    from jose import jwt, JWTError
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
    role: str = Field(default="viewer", pattern="^(admin|editor|viewer)$")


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


# ---------------------------------------------------------------------------
# Role-based permission helper
# ---------------------------------------------------------------------------

def has_permission(role: str | None, required: str) -> bool:
    if role == "admin":
        return True
    if role == "editor" and required in ("editor", "viewer"):
        return True
    if role == "viewer" and required == "viewer":
        return True
    return False


# ---------------------------------------------------------------------------
# Route registration
# ---------------------------------------------------------------------------

def register_routes(app: FastAPI) -> None:
    @app.post("/v1/auth/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
    def register(request: RegisterRequest) -> TokenResponse:
        email = request.email.strip().lower()
        # Block unauthenticated admin registration — only existing admins can create admins
        if request.role == "admin":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Admin registration requires existing admin authorization. Contact an administrator.",
            )
        with _users_lock:
            if email in _users:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Email already registered",
                )
            _users[email] = {
                "email": email,
                "password": _hash_password(request.password),
                "role": request.role,
                "name": request.name or email.split("@")[0],
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
        token = _create_access_token(email, request.role)
        logger.info("Registered new user: %s (role=%s)", email, request.role)
        return TokenResponse(
            access_token=token,
            role=request.role,
            email=email,
            name=_users[email]["name"],
        )

    @app.post("/v1/auth/login", response_model=TokenResponse)
    def login(request: LoginRequest) -> TokenResponse:
        email = request.email.strip().lower()
        with _users_lock:
            user = _users.get(email)
        if user is None or not _verify_password(request.password, user["password"]):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid email or password",
            )
        token = _create_access_token(email, user["role"])
        logger.info("User logged in: %s", email)
        return TokenResponse(
            access_token=token,
            role=user["role"],
            email=email,
            name=user.get("name", email),
        )

    @app.get("/v1/auth/me", response_model=UserResponse)
    def get_current_user(request: Request) -> UserResponse:
        # Extract token from Authorization header or X-API-Key fallback
        auth = request.headers.get("Authorization", "")
        token = ""
        if auth.startswith("Bearer "):
            token = auth[len("Bearer "):].strip()
        else:
            token = request.headers.get("X-API-Key", "")
        if not token:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Missing authorization token",
            )
        claims = _decode_access_token(token)
        email = claims.get("sub", "")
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
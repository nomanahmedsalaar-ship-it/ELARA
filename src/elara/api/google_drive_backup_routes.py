"""Per-account Google Drive OAuth connection for encrypted ELARA backups.

This module only establishes and securely stores the per-account Drive refresh
credential. Upload/list/restore operations are deliberately separate.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import sqlite3
import threading
import time
from pathlib import Path
from urllib.parse import urlencode

import requests
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import RedirectResponse

from elara.api import auth_routes
from elara.api.auth_routes import get_current_user
from elara.paths import get_data_dir
from elara.security.account_backup import account_directory_key
from elara.security.keyring import create_keyring_manager
from elara.security.vault import CredentialVault

_DRIVE_SCOPE = "https://www.googleapis.com/auth/drive.file"
_DRIVE_SITE = "google-drive"
_STATE_COOKIE = "elara_drive_oauth_state"
_VAULTS: dict[str, CredentialVault] = {}
_VAULTS_LOCK = threading.RLock()


def _verified_google_email(owner_id: str) -> str:
    """Resolve the current approved Google identity from the persistent account store."""
    if not owner_id or not auth_routes.is_google_verified_user(owner_id):
        raise HTTPException(
            status_code=403,
            detail="Google Drive backup requires an approved, Google-verified account",
        )
    connection = auth_routes._connect_users_db()
    try:
        row = connection.execute(
            "SELECT email FROM users WHERE email=? COLLATE NOCASE",
            (owner_id,),
        ).fetchone()
        if row is None:
            row = connection.execute(
                "SELECT linked_google_email AS email FROM guest_identities WHERE guest_id=?",
                (owner_id,),
            ).fetchone()
    finally:
        connection.close()
    email = str(row["email"] or "").strip().lower() if row else ""
    if not email:
        raise HTTPException(status_code=403, detail="A linked Google account is required for Drive backup")
    return email


def _owner_email(claims: dict) -> str:
    """Resolve the verified Google identity associated with this ELARA account."""
    return _verified_google_email(str(claims.get("sub") or "").strip())


def _token_vault(owner_id: str) -> CredentialVault:
    """Return an encrypted refresh-token vault isolated to one ELARA identity."""
    root = get_data_dir()
    users_root = root / "users"
    if users_root.is_symlink():
        raise ValueError("Account data root cannot be a symlink")
    users_root.mkdir(parents=True, exist_ok=True, mode=0o700)
    account_dir = users_root / account_directory_key(owner_id)
    if account_dir.is_symlink():
        raise ValueError("Account data directory cannot be a symlink")
    account_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    if account_dir.is_symlink():
        raise ValueError("Account data directory cannot be a symlink")
    key = account_directory_key(owner_id)
    with _VAULTS_LOCK:
        vault = _VAULTS.get(key)
        if vault is None:
            vault = CredentialVault(
                vault_path=account_dir / "google_drive.vault",
                keyring_manager=create_keyring_manager(),
            )
            _VAULTS[key] = vault
        return vault


def _get_refresh_token(owner_id: str) -> str | None:
    return _token_vault(owner_id).retrieve_credential(_DRIVE_SITE, owner_id)


def _store_refresh_token(owner_id: str, email: str, token: str) -> None:
    _token_vault(owner_id).store_credential(
        _DRIVE_SITE,
        owner_id,
        token,
        metadata={"google_email": email, "scope": "drive.file"},
    )


def _delete_refresh_token(owner_id: str) -> bool:
    return _token_vault(owner_id).delete_credential(_DRIVE_SITE, owner_id)


def _required_env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise HTTPException(status_code=503, detail=f"{name} is not configured")
    return value


def _state_db() -> sqlite3.Connection:
    connection = auth_routes._connect_users_db()
    connection.execute(
        """CREATE TABLE IF NOT EXISTS drive_oauth_states (
            state_hash TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL,
            expected_email TEXT NOT NULL,
            expires_at INTEGER NOT NULL
        )"""
    )
    connection.commit()
    return connection


def _consume_state(state: str, cookie_value: str) -> tuple[str, str]:
    digest = hashlib.sha256(state.encode()).hexdigest()
    if not cookie_value or not hmac.compare_digest(cookie_value, digest):
        raise HTTPException(status_code=400, detail="Google Drive OAuth state does not match this browser")
    connection = _state_db()
    try:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            "SELECT owner_id, expected_email, expires_at FROM drive_oauth_states WHERE state_hash=?",
            (digest,),
        ).fetchone()
        connection.execute("DELETE FROM drive_oauth_states WHERE state_hash=?", (digest,))
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()
    if row is None or int(row["expires_at"]) < int(time.time()):
        raise HTTPException(status_code=400, detail="Google Drive OAuth state is invalid or expired")
    return str(row["owner_id"]), str(row["expected_email"])


def _verify_identity(token_data: dict, client_id: str, expected_email: str) -> str:
    id_token = token_data.get("id_token")
    if not isinstance(id_token, str) or not id_token:
        raise HTTPException(status_code=401, detail="Google did not return a verifiable identity")
    try:
        response = requests.get(
            "https://oauth2.googleapis.com/tokeninfo",
            params={"id_token": id_token},
            timeout=15,
        )
        response.raise_for_status()
        identity = response.json()
        if identity.get("aud") != client_id:
            raise ValueError("audience mismatch")
        if identity.get("iss") not in {"accounts.google.com", "https://accounts.google.com"}:
            raise ValueError("issuer mismatch")
        if int(identity.get("exp", "0")) <= int(time.time()):
            raise ValueError("expired identity token")
        email = str(identity.get("email", "")).strip().lower()
        if identity.get("email_verified") not in {"true", True} or email != expected_email:
            raise ValueError("Google account does not match the ELARA account")
        return email
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=401, detail="Google Drive identity verification failed") from exc


def register_routes(app: FastAPI) -> None:
    @app.get("/v1/account/backup/google/status")
    def drive_backup_status(request: Request) -> dict:
        claims = get_current_user(request)
        email = _owner_email(claims)
        owner_id = str(claims["sub"])
        token = _get_refresh_token(owner_id)
        return {"connected": bool(token), "google_email": email if token else None}

    @app.get("/v1/account/backup/google/start")
    def drive_backup_start(request: Request) -> RedirectResponse:
        claims = get_current_user(request)
        owner_id = str(claims["sub"])
        email = _owner_email(claims)
        client_id = _required_env("ELARA_GOOGLE_CLIENT_ID")
        redirect_uri = _required_env("ELARA_GOOGLE_DRIVE_REDIRECT_URI")
        state = secrets.token_urlsafe(32)
        digest = hashlib.sha256(state.encode()).hexdigest()
        connection = _state_db()
        now = int(time.time())
        try:
            # Bound table growth while serializing cleanup and insertion so a
            # concurrent OAuth start cannot race the expiry sweep.
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                "DELETE FROM drive_oauth_states WHERE expires_at < ?",
                (now,),
            )
            connection.execute(
                "INSERT INTO drive_oauth_states(state_hash, owner_id, expected_email, expires_at) VALUES (?, ?, ?, ?)",
                (digest, owner_id, email, now + 600),
            )
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()
        params = urlencode({
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": f"openid email {_DRIVE_SCOPE}",
            "state": state,
            "access_type": "offline",
            "include_granted_scopes": "true",
            "prompt": "consent select_account",
        })
        response = RedirectResponse(
            f"https://accounts.google.com/o/oauth2/v2/auth?{params}",
            status_code=302,
        )
        response.set_cookie(
            _STATE_COOKIE,
            digest,
            max_age=600,
            httponly=True,
            secure=redirect_uri.lower().startswith("https://"),
            samesite="lax",
            path="/v1/account/backup/google/callback",
        )
        return response

    @app.get("/v1/account/backup/google/callback")
    def drive_backup_callback(
        request: Request,
        code: str = "",
        state: str = "",
        error: str | None = None,
    ) -> RedirectResponse:
        if error:
            raise HTTPException(status_code=401, detail="Google Drive access was not granted")
        if not code or len(code) > 4096 or not state or len(state) > 256:
            raise HTTPException(status_code=400, detail="Google Drive authorization response is invalid")
        owner_id, expected_email = _consume_state(
            state, request.cookies.get(_STATE_COOKIE, "")
        )
        # Re-check approval and account-to-Google binding at callback time; an
        # account may have been disabled or unlinked during the OAuth round trip.
        if not hmac.compare_digest(_verified_google_email(owner_id), expected_email):
            raise HTTPException(status_code=403, detail="Google identity binding changed during authorization")
        client_id = _required_env("ELARA_GOOGLE_CLIENT_ID")
        client_secret = _required_env("ELARA_GOOGLE_CLIENT_SECRET")
        redirect_uri = _required_env("ELARA_GOOGLE_DRIVE_REDIRECT_URI")
        try:
            response = requests.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "code": code,
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "redirect_uri": redirect_uri,
                    "grant_type": "authorization_code",
                },
                timeout=15,
            )
            response.raise_for_status()
            token_data = response.json()
        except Exception as exc:
            raise HTTPException(status_code=502, detail="Google Drive token exchange failed") from exc
        scope = set(str(token_data.get("scope", "")).split())
        if _DRIVE_SCOPE not in scope:
            raise HTTPException(status_code=403, detail="Google Drive file access scope was not granted")
        email = _verify_identity(token_data, client_id, expected_email)
        refresh_token = token_data.get("refresh_token")
        if not refresh_token:
            # Google may omit refresh_token for an already-consented grant.
            # Keep an existing credential, but never claim a new connection otherwise.
            refresh_token = _get_refresh_token(owner_id)
        if not refresh_token:
            raise HTTPException(
                status_code=409,
                detail="Google did not issue a refresh token; revoke ELARA access in Google Account and reconnect",
            )
        try:
            _store_refresh_token(owner_id, email, str(refresh_token))
        except Exception as exc:
            raise HTTPException(status_code=500, detail="Google Drive credential could not be stored securely") from exc
        result = RedirectResponse("/ui/?drive_backup=connected", status_code=303)
        result.delete_cookie(_STATE_COOKIE, path="/v1/account/backup/google/callback")
        return result

    @app.post("/v1/account/backup/google/disconnect")
    def drive_backup_disconnect(request: Request) -> dict:
        claims = get_current_user(request)
        _owner_email(claims)
        deleted = _delete_refresh_token(str(claims["sub"]))
        return {"disconnected": True}

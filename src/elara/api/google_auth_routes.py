"""Google OAuth and email OTP verification for ELARA account sign-in."""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import smtplib
import sqlite3
import time
from email.message import EmailMessage
from urllib.parse import urlencode
from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from elara.api import auth_routes as auth


class VerifyOTPRequest(BaseModel):
    challenge_id: str = Field(min_length=20, max_length=128)
    code: str = Field(pattern=r"^\d{6}$")


class AdminApprovalRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)


class AdminDeletionRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)


def _require_admin(request: Request) -> str:
    header = request.headers.get("Authorization", "")
    token = header[7:].strip() if header.startswith("Bearer ") else ""
    cookie_authenticated = False
    if not token:
        token = request.cookies.get("elara_access_token", "")
        cookie_authenticated = bool(token)
    if not token:
        raise HTTPException(status_code=401, detail="Administrator authentication required")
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
    try:
        claims = auth._decode_access_token(token)
    except Exception as exc:
        raise HTTPException(status_code=401, detail="Invalid administrator session") from exc
    claims = auth.validate_active_user_claims(claims)
    if claims.get("role") != "admin" or not claims.get("sub"):
        raise HTTPException(status_code=403, detail="Administrator role required")
    return str(claims.get("email") or claims["sub"])


def _db() -> sqlite3.Connection:
    connection = auth._connect_users_db()
    connection.execute(
        """CREATE TABLE IF NOT EXISTS oauth_states (
            state_hash TEXT PRIMARY KEY, nonce_hash TEXT NOT NULL DEFAULT '', expires_at INTEGER NOT NULL
        )"""
    )
    connection.execute(
        """CREATE TABLE IF NOT EXISTS email_otps (
            challenge_id TEXT PRIMARY KEY, email TEXT NOT NULL,
            code_salt TEXT NOT NULL, code_hash TEXT NOT NULL,
            expires_at INTEGER NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
            consumed INTEGER NOT NULL DEFAULT 0
        )"""
    )
    columns = {row["name"] for row in connection.execute("PRAGMA table_info(oauth_states)").fetchall()}
    if "nonce_hash" not in columns:
        connection.execute("ALTER TABLE oauth_states ADD COLUMN nonce_hash TEXT NOT NULL DEFAULT ''")
    connection.commit()
    return connection


def _required_env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise HTTPException(status_code=503, detail=f"{name} is not configured")
    return value


def _send_otp(email: str, code: str) -> None:
    host = _required_env("ELARA_SMTP_HOST")
    username = _required_env("ELARA_SMTP_USERNAME")
    password = _required_env("ELARA_SMTP_PASSWORD")
    sender = os.environ.get("ELARA_SMTP_FROM", username).strip()
    port = int(os.environ.get("ELARA_SMTP_PORT", "587"))
    message = EmailMessage()
    message["Subject"] = "Your ELARA sign-in code"
    message["From"] = sender
    message["To"] = email
    message.set_content(
        f"Your ELARA verification code is {code}. "
        "It expires in 10 minutes. If you did not request this, ignore this email."
    )
    with smtplib.SMTP(host, port, timeout=15) as smtp:
        smtp.ehlo()
        smtp.starttls()
        smtp.ehlo()
        smtp.login(username, password)
        smtp.send_message(message)


def register_google_auth_routes(app: FastAPI) -> None:
    @app.get("/v1/auth/google/start")
    def google_start():
        client_id = _required_env("ELARA_GOOGLE_CLIENT_ID")
        redirect_uri = _required_env("ELARA_GOOGLE_REDIRECT_URI")
        state = secrets.token_urlsafe(32)
        nonce = secrets.token_urlsafe(32)
        connection = _db()
        try:
            connection.execute(
                "INSERT INTO oauth_states(state_hash, nonce_hash, expires_at) VALUES (?, ?, ?)",
                (
                    hashlib.sha256(state.encode()).hexdigest(),
                    hashlib.sha256(nonce.encode()).hexdigest(),
                    int(time.time()) + 600,
                ),
            )
            connection.commit()
        finally:
            connection.close()
        params = urlencode({
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": "openid email profile",
            "state": state,
            "nonce": nonce,
            "prompt": "select_account",
        })
        response = RedirectResponse(
            f"https://accounts.google.com/o/oauth2/v2/auth?{params}",
            status_code=302,
        )
        response.set_cookie(
            "elara_oauth_state",
            hashlib.sha256(state.encode()).hexdigest(),
            max_age=600,
            httponly=True,
            secure=redirect_uri.lower().startswith("https://"),
            samesite="lax",
            path="/v1/auth/google/callback",
        )
        return response

    @app.get("/v1/auth/google/callback")
    def google_callback(
        request: Request,
        code: str | None = Query(default=None),
        state: str | None = Query(default=None),
        error: str | None = None,
    ):
        if error:
            response = RedirectResponse("/ui/?auth_error=google_cancelled", status_code=303)
            response.delete_cookie("elara_oauth_state", path="/v1/auth/google/callback")
            return response
        if not code or not state or len(state) < 20:
            raise HTTPException(status_code=400, detail="Google OAuth response is missing required parameters")
        state_hash = hashlib.sha256(state.encode()).hexdigest()
        browser_state = request.cookies.get("elara_oauth_state", "")
        if not browser_state or not hmac.compare_digest(browser_state, state_hash):
            raise HTTPException(status_code=400, detail="OAuth state does not match this browser session")
        connection = _db()
        try:
            # Serialize state consumption so concurrent callbacks cannot both
            # validate the same one-time OAuth state.
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT nonce_hash, expires_at FROM oauth_states WHERE state_hash=?",
                (state_hash,),
            ).fetchone()
            if row is None or row["expires_at"] < int(time.time()):
                raise HTTPException(status_code=400, detail="Invalid or expired OAuth state")
            expected_nonce_hash = str(row["nonce_hash"] or "")
            consumed = connection.execute(
                "DELETE FROM oauth_states WHERE state_hash=?",
                (state_hash,),
            )
            if consumed.rowcount != 1:
                raise HTTPException(status_code=400, detail="Invalid or expired OAuth state")
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

        client_id = _required_env("ELARA_GOOGLE_CLIENT_ID")
        client_secret = _required_env("ELARA_GOOGLE_CLIENT_SECRET")
        redirect_uri = _required_env("ELARA_GOOGLE_REDIRECT_URI")
        try:
            import requests
            token_response = requests.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "code": code,
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "redirect_uri": redirect_uri,
                    "grant_type": "authorization_code",
                },
                timeout=15,
                allow_redirects=False,
            )
            token_response.raise_for_status()
            id_token = token_response.json()["id_token"]
            identity_response = requests.get(
                "https://oauth2.googleapis.com/tokeninfo",
                params={"id_token": id_token},
                timeout=15,
                allow_redirects=False,
            )
            identity_response.raise_for_status()
            identity = identity_response.json()
        except Exception as exc:
            raise HTTPException(status_code=401, detail="Google identity verification failed") from exc

        if identity.get("aud") != client_id:
            raise HTTPException(status_code=401, detail="Google token audience mismatch")
        returned_nonce = str(identity.get("nonce", ""))
        if (
            not expected_nonce_hash
            or not returned_nonce
            or not hmac.compare_digest(
                expected_nonce_hash,
                hashlib.sha256(returned_nonce.encode()).hexdigest(),
            )
        ):
            raise HTTPException(status_code=401, detail="Google token nonce mismatch")
        if identity.get("iss") not in {"accounts.google.com", "https://accounts.google.com"}:
            raise HTTPException(status_code=401, detail="Invalid Google token issuer")
        try:
            if int(identity.get("exp", "0")) <= int(time.time()):
                raise ValueError("expired")
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=401, detail="Expired or invalid Google token") from exc
        email = str(identity.get("email", "")).strip().lower()
        if not email or identity.get("email_verified") not in {"true", True}:
            raise HTTPException(status_code=403, detail="A verified Google email is required")

        auth._ensure_users_loaded()
        user = auth._get_or_create_google_user(email, email.split("@")[0])
        if user.get("account_status", "approved") != "approved":
            raise HTTPException(status_code=403, detail="This ELARA account is disabled or unavailable.")

        # OAuth state is bound to this browser by the HttpOnly state cookie.
        # Preserve an existing guest identity only when its signed session is valid.
        guest_token = request.cookies.get("elara_access_token", "")
        if guest_token:
            try:
                guest_claims = auth.validate_active_user_claims(
                    auth._decode_access_token(guest_token)
                )
            except HTTPException:
                guest_claims = None
            if guest_claims and guest_claims.get("identity_type") == "guest":
                guest_id = str(guest_claims["sub"])
                link_connection = _db()
                try:
                    link_connection.execute("BEGIN IMMEDIATE")
                    guest_row = link_connection.execute(
                        "SELECT linked_google_email FROM guest_identities WHERE guest_id=?",
                        (guest_id,),
                    ).fetchone()
                    if guest_row is None:
                        raise HTTPException(status_code=401, detail="Guest identity no longer exists")
                    linked_email = str(guest_row["linked_google_email"] or "").strip().lower()
                    if linked_email and linked_email != email:
                        raise HTTPException(status_code=409, detail="This guest identity is already linked to another Google account")
                    try:
                        linked = link_connection.execute(
                            "UPDATE guest_identities SET linked_google_email=?, token_version=token_version+1 "
                            "WHERE guest_id=? AND (linked_google_email IS NULL OR linked_google_email=?)",
                            (email, guest_id, email),
                        )
                        if linked.rowcount != 1:
                            raise HTTPException(status_code=409, detail="This guest identity could not be linked")
                    except sqlite3.IntegrityError as exc:
                        raise HTTPException(status_code=409, detail="This Google account is already linked to another ELARA identity") from exc
                    link_connection.commit()
                except Exception:
                    link_connection.rollback()
                    raise
                finally:
                    link_connection.close()

        token = auth._create_access_token(email, user["role"])
        response = RedirectResponse("/ui/", status_code=303)
        auth.set_browser_session_cookie(response, request, token, samesite="lax")
        response.delete_cookie("elara_oauth_state", path="/v1/auth/google/callback")
        return response

    @app.get("/v1/admin/users/pending")
    def list_pending_google_users(request: Request):
        _require_admin(request)
        connection = _db()
        try:
            rows = connection.execute(
                "SELECT email, name, created_at FROM users WHERE account_status='pending' ORDER BY created_at"
            ).fetchall()
            return {"users": [dict(row) for row in rows]}
        finally:
            connection.close()

    @app.post("/v1/admin/users/approve")
    def approve_google_user(request: Request, body: AdminApprovalRequest):
        _require_admin(request)
        email = body.email.strip().lower()
        connection = _db()
        try:
            cursor = connection.execute(
                "UPDATE users SET account_status='approved' WHERE email=? COLLATE NOCASE AND account_status='pending'",
                (email,),
            )
            connection.commit()
            if cursor.rowcount != 1:
                raise HTTPException(status_code=404, detail="Pending account not found")
        finally:
            connection.close()
        auth._ensure_users_loaded()
        with auth._users_lock:
            if email in auth._users:
                auth._users[email]["account_status"] = "approved"
        return {"approved": True, "email": email}

    @app.get("/v1/admin/users/deletion-preview")
    def preview_account_deletion(request: Request, email: str = Query(min_length=3, max_length=320)):
        _require_admin(request)
        normalized = email.strip().lower()
        connection = _db()
        try:
            row = connection.execute(
                "SELECT email, role, account_status, created_at FROM users WHERE email=? COLLATE NOCASE",
                (normalized,),
            ).fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="Account not found")
        finally:
            connection.close()

        from elara.security.account_backup import AccountBackupManager
        try:
            inventory = AccountBackupManager().inventory(normalized)
        except (ValueError, OSError) as exc:
            raise HTTPException(status_code=409, detail="Account data inventory is unavailable") from exc

        service = getattr(request.app.state, "whatsapp_account_service", None)
        whatsapp_active = bool(service and service.runtime_for_user(normalized))
        whatsapp_auto_start = bool(
            service and normalized in service.opt_in_store.list_enabled()
        )
        return {
            "account": dict(row),
            "personal_data": {
                "files": inventory["files"],
                "bytes": inventory["bytes"],
            },
            "whatsapp": {
                "runtime_active": whatsapp_active,
                "auto_start_enabled": whatsapp_auto_start,
            },
            "purge_performed": False,
        }

    @app.post("/v1/admin/users/prepare-deletion")
    async def prepare_account_deletion(request: Request, body: AdminDeletionRequest):
        admin_email = _require_admin(request)
        email = body.email.strip().lower()
        if email == admin_email.lower():
            raise HTTPException(status_code=409, detail="You cannot prepare deletion of your own administrator account")
        connection = _db()
        try:
            connection.execute("BEGIN IMMEDIATE")
            target = connection.execute(
                "SELECT role, account_status FROM users WHERE email=? COLLATE NOCASE", (email,)
            ).fetchone()
            if target is None:
                raise HTTPException(status_code=404, detail="Account not found")
            if target["role"] == "admin" and target["account_status"] == "approved":
                admins = connection.execute(
                    "SELECT COUNT(*) FROM users WHERE role='admin' AND account_status='approved'"
                ).fetchone()[0]
                if admins <= 1:
                    raise HTTPException(status_code=409, detail="The last active administrator cannot be deleted")
            if target["account_status"] != "deletion_pending":
                connection.execute(
                    "UPDATE users SET account_status='deletion_pending', token_version=token_version+1 "
                    "WHERE email=? COLLATE NOCASE",
                    (email,),
                )
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

        auth._ensure_users_loaded()
        with auth._users_lock:
            if email in auth._users:
                auth._users[email]["account_status"] = "deletion_pending"

        worker_cleanup = "not_configured"
        service = getattr(request.app.state, "whatsapp_account_service", None)
        if service is not None:
            try:
                await service.stop_for_user(email)
                worker_cleanup = "stopped_and_auto_start_disabled"
            except Exception:
                # Keep the account blocked. Cleanup can be retried before purge.
                worker_cleanup = "pending_retry"

        return {
            "prepared": True,
            "email": email,
            "sessions_revoked": True,
            "account_data_preserved": True,
            "whatsapp_cleanup": worker_cleanup,
            "purge_performed": False,
            "message": "Account access is blocked and WhatsApp cleanup was attempted; personal data has not been deleted.",
        }

    @app.get("/v1/admin/users")
    def list_admin_users(request: Request):
        _require_admin(request)
        connection = _db()
        try:
            rows = connection.execute(
                "SELECT email, name, role, account_status, created_at FROM users ORDER BY created_at"
            ).fetchall()
            return {"users": [dict(row) for row in rows]}
        finally:
            connection.close()

    @app.post("/v1/admin/users/disable")
    def disable_user(request: Request, body: AdminApprovalRequest):
        admin_email = _require_admin(request)
        email = body.email.strip().lower()
        if email == admin_email.lower():
            raise HTTPException(status_code=409, detail="You cannot disable your own administrator account")
        connection = _db()
        try:
            connection.execute("BEGIN IMMEDIATE")
            target = connection.execute(
                "SELECT role, account_status FROM users WHERE email=? COLLATE NOCASE", (email,)
            ).fetchone()
            if target is None:
                raise HTTPException(status_code=404, detail="Account not found")
            if target["role"] == "admin" and target["account_status"] == "approved":
                admins = connection.execute(
                    "SELECT COUNT(*) FROM users WHERE role='admin' AND account_status='approved'"
                ).fetchone()[0]
                if admins <= 1:
                    raise HTTPException(status_code=409, detail="The last active administrator cannot be disabled")
            connection.execute(
                "UPDATE users SET account_status='disabled', token_version=token_version+1 WHERE email=? COLLATE NOCASE",
                (email,),
            )
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()
        auth._ensure_users_loaded()
        with auth._users_lock:
            if email in auth._users:
                auth._users[email]["account_status"] = "disabled"
        return {"disabled": True, "email": email}

    @app.post("/v1/admin/users/enable")
    def enable_user(request: Request, body: AdminApprovalRequest):
        _require_admin(request)
        email = body.email.strip().lower()
        connection = _db()
        try:
            cursor = connection.execute(
                "UPDATE users SET account_status='approved' WHERE email=? COLLATE NOCASE AND account_status='disabled'",
                (email,),
            )
            connection.commit()
            if cursor.rowcount != 1:
                raise HTTPException(status_code=404, detail="Disabled account not found")
        finally:
            connection.close()
        auth._ensure_users_loaded()
        with auth._users_lock:
            if email in auth._users:
                auth._users[email]["account_status"] = "approved"
        return {"enabled": True, "email": email}

    @app.post("/v1/auth/google/verify-otp")
    def verify_google_otp(request: Request, response: Response, body: VerifyOTPRequest):
        # When this verification also links an existing guest session, require
        # a same-origin browser request before accepting the account binding.
        if request.cookies.get("elara_access_token"):
            origin = request.headers.get("origin", "")
            from urllib.parse import urlparse
            parsed_origin = urlparse(origin)
            if (
                not origin
                or parsed_origin.scheme != request.url.scheme
                or parsed_origin.netloc.lower() != request.headers.get("host", "").lower()
            ):
                raise HTTPException(status_code=403, detail="Same-origin Origin header required for guest account linking")
        challenge_hash = hashlib.sha256(body.challenge_id.encode()).hexdigest()
        connection = _db()
        try:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT * FROM email_otps WHERE challenge_id=?",
                (challenge_hash,),
            ).fetchone()
            if (
                row is None or row["consumed"] or row["expires_at"] < int(time.time())
                or row["attempts"] >= 5
            ):
                raise HTTPException(status_code=401, detail="OTP challenge is invalid or expired")
            supplied_hash = hashlib.pbkdf2_hmac(
                "sha256", body.code.encode(), row["code_salt"].encode(), 200_000
            ).hex()
            if not hmac.compare_digest(supplied_hash, row["code_hash"]):
                connection.execute(
                    "UPDATE email_otps SET attempts=attempts+1 WHERE challenge_id=?",
                    (challenge_hash,),
                )
                connection.commit()
                raise HTTPException(status_code=401, detail="Incorrect verification code")
            connection.execute(
                "UPDATE email_otps SET consumed=1 WHERE challenge_id=?",
                (challenge_hash,),
            )
            connection.commit()
            email = row["email"]
        finally:
            connection.close()

        auth._ensure_users_loaded()
        user = auth._get_or_create_google_user(email, email.split("@")[0])
        if user.get("account_status", "approved") != "approved":
            raise HTTPException(
                status_code=403,
                detail="Google account verified. ELARA administrator approval is pending.",
            )

        # If this browser already has a valid guest session, attach the
        # verified Google account to that stable guest identity. All existing
        # user-scoped stores continue to use the unchanged guest ID.
        guest_token = request.cookies.get("elara_access_token", "")
        if guest_token:
            try:
                guest_claims = auth.validate_active_user_claims(
                    auth._decode_access_token(guest_token)
                )
            except HTTPException:
                guest_claims = None
            if guest_claims and guest_claims.get("identity_type") == "guest":
                guest_id = str(guest_claims["sub"])
                link_connection = _db()
                try:
                    link_connection.execute("BEGIN IMMEDIATE")
                    guest_row = link_connection.execute(
                        "SELECT linked_google_email FROM guest_identities WHERE guest_id=?",
                        (guest_id,),
                    ).fetchone()
                    if guest_row is None:
                        raise HTTPException(status_code=401, detail="Guest identity no longer exists")
                    linked_email = str(guest_row["linked_google_email"] or "").strip().lower()
                    if linked_email and linked_email != email:
                        raise HTTPException(status_code=409, detail="This guest identity is already linked to another Google account")
                    try:
                        linked = link_connection.execute(
                            "UPDATE guest_identities SET linked_google_email=?, token_version=token_version+1 "
                            "WHERE guest_id=? AND (linked_google_email IS NULL OR linked_google_email=?)",
                            (email, guest_id, email),
                        )
                        if linked.rowcount != 1:
                            raise HTTPException(status_code=409, detail="This guest identity could not be linked")
                    except sqlite3.IntegrityError as exc:
                        raise HTTPException(status_code=409, detail="This Google account is already linked to another ELARA identity") from exc
                    link_connection.commit()
                except Exception:
                    link_connection.rollback()
                    raise
                finally:
                    link_connection.close()

        token = auth._create_access_token(email, user["role"])
        auth.set_browser_session_cookie(response, request, token)
        return auth.TokenResponse(
            access_token=token,
            role=user["role"],
            email=email,
            name=user.get("name", email),
        )

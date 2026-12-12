"""Authenticated per-account encrypted backup download and restore endpoints."""
from __future__ import annotations

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field

from elara.api.auth_routes import get_current_user, require_member_identity
from elara.security.account_backup import AccountBackupError, AccountBackupManager

_MAX_UPLOAD_BYTES = 512 * 1024 * 1024 + 128


class BackupCreateRequest(BaseModel):
    passphrase: str = Field(min_length=12, max_length=1024)


def _manager() -> AccountBackupManager:
    return AccountBackupManager()


def register_routes(app: FastAPI) -> None:
    @app.get("/v1/account/backup/inventory")
    def account_backup_inventory(request: Request) -> dict:
        claims = require_member_identity(get_current_user(request))
        try:
            return _manager().inventory(str(claims["sub"]))
        except (ValueError, OSError) as exc:
            raise HTTPException(status_code=400, detail="Account data inventory unavailable") from exc

    @app.post("/v1/account/backup")
    def create_account_backup(request: Request, body: BackupCreateRequest) -> Response:
        claims = require_member_identity(get_current_user(request))
        try:
            archive = _manager().create_backup(str(claims["sub"]), body.passphrase)
        except AccountBackupError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except OSError as exc:
            raise HTTPException(status_code=500, detail="Account backup could not be created") from exc
        return Response(
            content=archive,
            media_type="application/vnd.elara.account-backup",
            headers={"Content-Disposition": 'attachment; filename="elara-account-backup.elarabk"'},
        )

    @app.post("/v1/account/backup/restore")
    async def restore_account_backup(request: Request) -> dict:
        claims = require_member_identity(get_current_user(request))
        passphrase = request.headers.get("X-Backup-Passphrase", "")
        if len(passphrase) < 12 or len(passphrase) > 1024:
            raise HTTPException(status_code=422, detail="A backup passphrase of 12 to 1024 characters is required")
        content_length = request.headers.get("content-length")
        if content_length:
            try:
                if int(content_length) > _MAX_UPLOAD_BYTES:
                    raise HTTPException(status_code=413, detail="Backup file exceeds the maximum size")
            except ValueError as exc:
                raise HTTPException(status_code=400, detail="Invalid Content-Length") from exc
        payload = await request.body()
        if len(payload) > _MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="Backup file exceeds the maximum size")
        try:
            return _manager().restore_backup(str(claims["sub"]), passphrase, payload)
        except AccountBackupError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except OSError as exc:
            raise HTTPException(status_code=500, detail="Account backup could not be restored") from exc

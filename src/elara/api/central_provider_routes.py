"""Admin-only API for the centrally shared AI provider configuration.

Secrets are accepted only on writes and are never returned by these routes.
"""
from __future__ import annotations

from dataclasses import replace
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field

from elara.api.auth_routes import get_current_user
from elara.brain import BrainRequest
from elara.config import ElaraSettings
from elara.providers import (
    CentralProviderConfigStore,
    FreeLLMAPIProvider,
    GeminiProvider,
    MagnitudeProvider,
    OllamaProvider,
)
from elara.providers.account_config import CENTRAL_PROVIDER_OWNER

_MAX_BACKUP_UPLOAD_BYTES = 512 * 1024 * 1024 + 128


class ProviderConfigRequest(BaseModel):
    config: dict[str, Any] = Field(default_factory=dict)


class AdminBackupCreateRequest(BaseModel):
    passphrase: str = Field(min_length=12, max_length=1024)


def register_routes(
    app: FastAPI,
    store: CentralProviderConfigStore | None = None,
    *,
    on_change=None,
) -> None:
    provider_store = store or CentralProviderConfigStore()

    def require_admin(request: Request) -> dict[str, Any]:
        claims = get_current_user(request)
        if claims.get("role") != "admin":
            raise HTTPException(status_code=403, detail="Administrator access required")
        return claims

    def backup_manager():
        from elara.security.account_backup import AccountBackupManager

        account_store = getattr(provider_store, "_store", None)
        data_dir = account_store._root.parent if account_store is not None else None
        return AccountBackupManager(
            data_dir=data_dir,
            provider_store=account_store,
        )

    @app.post("/v1/admin/backup/central-provider")
    def create_central_provider_backup(
        request: Request, body: AdminBackupCreateRequest
    ) -> Response:
        require_admin(request)
        try:
            archive = backup_manager().create_provider_backup(
                CENTRAL_PROVIDER_OWNER, body.passphrase
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except OSError as exc:
            raise HTTPException(status_code=500, detail="Central provider backup could not be created") from exc
        return Response(
            content=archive,
            media_type="application/vnd.elara.account-backup",
            headers={
                "Content-Disposition": 'attachment; filename="elara-central-provider-backup.elarabk"'
            },
        )

    @app.post("/v1/admin/backup/central-provider/restore")
    async def restore_central_provider_backup(request: Request) -> dict:
        require_admin(request)
        passphrase = request.headers.get("X-Backup-Passphrase", "")
        if len(passphrase) < 12 or len(passphrase) > 1024:
            raise HTTPException(
                status_code=422,
                detail="A backup passphrase of 12 to 1024 characters is required",
            )
        content_length = request.headers.get("content-length")
        if content_length:
            try:
                if int(content_length) > _MAX_BACKUP_UPLOAD_BYTES:
                    raise HTTPException(status_code=413, detail="Backup file exceeds the maximum size")
            except ValueError as exc:
                raise HTTPException(status_code=400, detail="Invalid Content-Length") from exc
        payload = await request.body()
        if len(payload) > _MAX_BACKUP_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="Backup file exceeds the maximum size")
        try:
            result = backup_manager().restore_provider_backup(
                CENTRAL_PROVIDER_OWNER, passphrase, payload
            )
            account_store = getattr(provider_store, "_store", None)
            if account_store is not None:
                account_store.invalidate_owner_cache(CENTRAL_PROVIDER_OWNER)
            if on_change is not None:
                on_change()
            return result
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except OSError as exc:
            raise HTTPException(status_code=500, detail="Central provider backup could not be restored") from exc

    @app.post("/v1/admin/provider/{provider}/test")
    def test_provider_connection(
        provider: str,
        body: ProviderConfigRequest,
        request: Request,
    ) -> dict[str, Any]:
        require_admin(request)
        name = provider.strip().lower()
        try:
            config = provider_store._store._validate(name, body.config)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        base = ElaraSettings()
        try:
            if name == "gemini":
                settings = replace(
                    base,
                    gemini_api_key=config["api_key"],
                    gemini_model=config.get("model") or base.gemini_model,
                )
                instance = GeminiProvider(settings)
            elif name == "freellm":
                settings = replace(
                    base,
                    freellm_base_url=config["base_url"].rstrip("/"),
                    freellm_model=config["model"],
                    freellm_api_key=config.get("api_key", ""),
                )
                instance = FreeLLMAPIProvider(settings)
            elif name == "magnitude":
                settings = replace(
                    base,
                    magnitude_url=config["url"].rstrip("/"),
                    default_model=config.get("model") or base.default_model,
                )
                instance = MagnitudeProvider(settings)
            elif name == "ollama":
                settings = replace(
                    base,
                    ollama_url=config.get("url", "http://127.0.0.1:11434").rstrip("/"),
                    default_model=config.get("model", ""),
                )
                instance = OllamaProvider(settings)
            else:
                raise HTTPException(status_code=422, detail="Unsupported AI provider")

            response = instance.generate(
                BrainRequest(message="Reply with exactly: ELARA connection successful.")
            )
            if not response.content or not response.content.strip():
                raise RuntimeError("Provider returned an empty response")
            return {
                "provider": name,
                "connected": True,
                "model": config.get("model") or (
                    settings.gemini_model if name == "gemini" else ""
                ),
                "secrets_exposed": False,
            }
        except HTTPException:
            raise
        except Exception as exc:
            # Provider exceptions can contain request headers or credentials.
            # Never echo their text into an API response.
            raise HTTPException(
                status_code=502,
                detail="Provider connection failed. Check the endpoint, model, credentials, and network.",
            ) from exc

    @app.get("/v1/admin/provider")
    def provider_status(request: Request) -> dict[str, Any]:
        require_admin(request)
        configured = provider_store.list_providers()
        return {
            "configured_providers": configured,
            "has_provider": bool(configured),
            "secrets_exposed": False,
        }

    @app.put("/v1/admin/provider/{provider}")
    def save_provider(
        provider: str,
        body: ProviderConfigRequest,
        request: Request,
    ) -> dict[str, Any]:
        require_admin(request)
        try:
            provider_store.set_provider(provider, body.config)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {
            "provider": provider.strip().lower(),
            "configured": True,
            "secrets_exposed": False,
        }

    @app.delete("/v1/admin/provider/{provider}")
    def remove_provider(provider: str, request: Request) -> dict[str, Any]:
        require_admin(request)
        try:
            deleted = provider_store.delete_provider(provider)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"provider": provider.strip().lower(), "deleted": deleted}

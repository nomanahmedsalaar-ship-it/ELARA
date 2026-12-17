"""Admin-only API for the centrally shared AI provider configuration.

Secrets are accepted only on writes and are never returned by these routes.
"""
from __future__ import annotations

from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field

from elara.api.auth_routes import get_current_user
from elara.providers import CentralProviderConfigStore
from elara.providers.account_config import CENTRAL_PROVIDER_OWNER

_MAX_BACKUP_UPLOAD_BYTES = 512 * 1024 * 1024 + 128


class ProviderConfigRequest(BaseModel):
    config: dict[str, Any] = Field(default_factory=dict)


class AdminBackupCreateRequest(BaseModel):
    passphrase: str = Field(min_length=12, max_length=1024)


def _test_provider_connection(provider: str, config: dict[str, Any]) -> None:
    """Make one bounded real inference request; never return provider output."""
    from dataclasses import replace

    from elara.brain import BrainRequest
    from elara.config import ElaraSettings
    from elara.providers.freellm import FreeLLMAPIProvider
    from elara.providers.gemini import GeminiProvider
    from elara.providers.magnitude import MagnitudeProvider
    from elara.providers.ollama import OllamaProvider

    settings = replace(
        ElaraSettings.from_environment(),
        default_provider=provider,
        ollama_url=str(config.get("url", "http://127.0.0.1:11434")),
        ollama_timeout=20,
        default_model=str(config.get("model", "")),
        gemini_api_key=str(config.get("api_key", "")),
        gemini_model=str(config.get("model", "gemini-2.5-flash")),
        freellm_base_url=str(config.get("base_url", "")),
        freellm_model=str(config.get("model", "")),
        freellm_api_key=str(config.get("api_key", "")),
        freellm_timeout=20,
        magnitude_url=str(config.get("url", "")),
    )
    providers = {
        "gemini": GeminiProvider,
        "freellm": FreeLLMAPIProvider,
        "magnitude": MagnitudeProvider,
        "ollama": OllamaProvider,
    }
    implementation = providers[provider](settings)
    response = implementation.generate(
        BrainRequest(message="Reply with exactly: ELARA_CONNECTION_OK")
    )
    if not getattr(response, "content", "").strip():
        raise RuntimeError("Provider returned an empty response")


def register_routes(
    app: FastAPI,
    store: CentralProviderConfigStore | None = None,
    *,
    on_change=None,
) -> None:
    provider_store = store or CentralProviderConfigStore()
    # Shared with the guest bootstrap route so guest access can be gated by
    # the same persisted provider-verification state used by setup readiness.
    app.state.central_provider_store = provider_store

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

    @app.get("/v1/setup/readiness")
    def setup_readiness(request: Request) -> dict[str, Any]:
        claims = get_current_user(request)
        configured = provider_store.list_providers()
        verified = []
        for name in configured:
            config = provider_store.get_provider(name) or {}
            if config.get("_elara_connection_verified") is True:
                verified.append(name)
        ready = bool(verified)
        role = str(claims.get("role", ""))
        if ready:
            next_step = "ready"
        elif role == "admin":
            next_step = "configure_provider"
        else:
            next_step = "waiting_for_admin"
        return {
            "ready": ready,
            "role": role,
            "next_step": next_step,
            "verified_providers": verified,
            "secrets_exposed": False,
        }

    @app.get("/v1/admin/provider")
    def provider_status(request: Request) -> dict[str, Any]:
        require_admin(request)
        configured = provider_store.list_providers()
        verified = []
        for name in configured:
            config = provider_store.get_provider(name) or {}
            if config.get("_elara_connection_verified") is True:
                verified.append(name)
        return {
            "configured_providers": configured,
            "verified_providers": verified,
            "has_provider": bool(verified),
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
            clean_config = dict(body.config)
            clean_config.pop("_elara_connection_verified", None)
            provider_store.set_provider(provider, clean_config)
            if on_change is not None:
                on_change()
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {
            "provider": provider.strip().lower(),
            "configured": True,
            "secrets_exposed": False,
        }

    @app.post("/v1/admin/provider/{provider}/test")
    def test_provider(provider: str, request: Request) -> dict[str, Any]:
        require_admin(request)
        name = str(provider or "").strip().lower()
        try:
            config = provider_store.get_provider(name)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        if config is None:
            raise HTTPException(status_code=409, detail="Provider is not configured")
        try:
            _test_provider_connection(name, config)
            verified_config = dict(config)
            verified_config["_elara_connection_verified"] = True
            provider_store.set_provider(name, verified_config)
        except Exception as exc:
            # Provider SDK/network errors may contain URLs, request bodies or
            # credentials. Keep those details in server logs, never in API output.
            import logging
            logging.getLogger(__name__).warning(
                "Central provider connection test failed for %s: %s",
                name,
                type(exc).__name__,
            )
            raise HTTPException(
                status_code=502,
                detail="Provider connection test failed. Verify the configuration and try again.",
            ) from exc
        return {"provider": name, "connected": True, "secrets_exposed": False}

    @app.delete("/v1/admin/provider/{provider}")
    def remove_provider(provider: str, request: Request) -> dict[str, Any]:
        require_admin(request)
        try:
            deleted = provider_store.delete_provider(provider)
            if on_change is not None:
                on_change()
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"provider": provider.strip().lower(), "deleted": deleted}

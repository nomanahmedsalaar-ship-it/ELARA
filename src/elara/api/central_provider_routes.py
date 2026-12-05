"""Admin-only API for the centrally shared AI provider configuration.

Secrets are accepted only on writes and are never returned by these routes.
"""
from __future__ import annotations

from typing import Any

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from elara.api.auth_routes import get_current_user
from elara.providers import CentralProviderConfigStore


class ProviderConfigRequest(BaseModel):
    config: dict[str, Any] = Field(default_factory=dict)


def register_routes(app: FastAPI, store: CentralProviderConfigStore | None = None) -> None:
    provider_store = store or CentralProviderConfigStore()

    def require_admin(request: Request) -> dict[str, Any]:
        claims = get_current_user(request)
        if claims.get("role") != "admin":
            raise HTTPException(status_code=403, detail="Administrator access required")
        return claims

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

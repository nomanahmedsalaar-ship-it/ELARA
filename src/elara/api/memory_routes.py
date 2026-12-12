"""Memory API — REST endpoints for per-account memory layer management."""

from __future__ import annotations

import hashlib
import logging
import os
import threading
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Query, Request, HTTPException
from pydantic import BaseModel

from elara.api.auth_routes import get_current_user, require_member_identity
from elara.paths import get_data_dir
from elara.memory import LayeredMemory, MemoryLayer

logger = logging.getLogger("elara.api.memory")

# Each account gets a separate workspace and LayeredMemory instance. The
# account identifier is hashed so email addresses never become path segments.
_layered_memories: dict[str, LayeredMemory] = {}
_layered_memory_lock = threading.RLock()


def get_memory(user_id: str) -> LayeredMemory:
    """Return the isolated memory workspace for one authenticated account."""
    normalized_user_id = user_id.strip().lower()
    if not normalized_user_id:
        raise ValueError("A non-empty authenticated user ID is required")

    with _layered_memory_lock:
        memory = _layered_memories.get(normalized_user_id)
        if memory is None:
            account_key = hashlib.sha256(
                normalized_user_id.encode("utf-8")
            ).hexdigest()
            data_root = get_data_dir()
            workspace = data_root / "users" / account_key
            memory = LayeredMemory(
                workspace_path=str(workspace),
                working_max_entries=20,
                episodic_max_events=10000,
                semantic_max_entries=50000,
            )
            _layered_memories[normalized_user_id] = memory
        return memory


def _memory_for_request(request: Request) -> LayeredMemory:
    """Resolve memory strictly from the verified JWT subject."""
    claims = require_member_identity(get_current_user(request))
    user_id = claims.get("sub")
    if not isinstance(user_id, str) or not user_id.strip():
        from fastapi import HTTPException, status

        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authenticated account identity is missing",
        )
    return get_memory(user_id)


class MemoryLayerInfo(BaseModel):
    layer: str
    enabled: bool
    count: int


class MemoryLayersResponse(BaseModel):
    layers: list[MemoryLayerInfo]


class WorkingEntryResponse(BaseModel):
    role: str
    content: str
    timestamp: str
    metadata: dict[str, Any]


class WorkingMemoryResponse(BaseModel):
    entries: list[WorkingEntryResponse]
    total: int


class SemanticSearchResult(BaseModel):
    id: str
    content: str
    similarity: float
    metadata: dict[str, Any]
    created_at: str


class SemanticSearchResponse(BaseModel):
    query: str
    results: list[SemanticSearchResult]


class ConsolidateResponse(BaseModel):
    consolidated: int
    skipped: int


class ClearMemoryResponse(BaseModel):
    cleared: bool
    counts: dict[str, int]


class RevokeMemoryConsentResponse(BaseModel):
    revoked: bool
    layer: str


class GrantMemoryConsentResponse(BaseModel):
    granted: bool
    layer: str


def register_routes(app: FastAPI) -> None:
    """Register authenticated memory management routes."""

    @app.delete("/v1/memory", response_model=ClearMemoryResponse)
    def clear_account_memory(request: Request) -> ClearMemoryResponse:
        """Clear all personal memory for the authenticated account only.

        Tasks and memory-consent preferences are intentionally preserved.
        """
        mem = _memory_for_request(request)
        counts = mem.clear_all()
        return ClearMemoryResponse(cleared=True, counts=counts)

    @app.post(
        "/v1/memory/consent/{layer}",
        response_model=GrantMemoryConsentResponse,
    )
    def grant_memory_consent(
        request: Request,
        layer: MemoryLayer,
    ) -> GrantMemoryConsentResponse:
        """Explicitly enable one account's memory layer."""
        if layer == MemoryLayer.TASK:
            raise HTTPException(
                status_code=422,
                detail="Task records are operational data, not a consent-managed memory layer",
            )
        mem = _memory_for_request(request)
        mem.grant_consent(layer)
        return GrantMemoryConsentResponse(granted=True, layer=layer.value)

    @app.delete(
        "/v1/memory/consent/{layer}",
        response_model=RevokeMemoryConsentResponse,
    )
    def revoke_memory_consent(
        request: Request,
        layer: MemoryLayer,
    ) -> RevokeMemoryConsentResponse:
        """Revoke consent and erase existing data in that memory layer."""
        mem = _memory_for_request(request)
        mem.revoke_consent(layer)
        return RevokeMemoryConsentResponse(revoked=True, layer=layer.value)

    @app.get("/v1/memory/layers", response_model=MemoryLayersResponse)
    def list_memory_layers(request: Request) -> MemoryLayersResponse:
        """Return memory-layer stats for the authenticated account only."""
        mem = _memory_for_request(request)
        layers = [
            MemoryLayerInfo(
                layer=MemoryLayer.WORKING.value,
                enabled=mem.check_consent(MemoryLayer.WORKING),
                count=len(mem.working),
            ),
            MemoryLayerInfo(
                layer=MemoryLayer.EPISODIC.value,
                enabled=mem.check_consent(MemoryLayer.EPISODIC),
                count=len(mem.episodic),
            ),
            MemoryLayerInfo(
                layer=MemoryLayer.SEMANTIC.value,
                enabled=mem.check_consent(MemoryLayer.SEMANTIC),
                count=len(mem.semantic),
            ),
            MemoryLayerInfo(
                layer=MemoryLayer.TASK.value,
                enabled=mem.task_store is not None,
                count=0,
            ),
            MemoryLayerInfo(
                layer=MemoryLayer.USER_APPROVED.value,
                enabled=mem.check_consent(MemoryLayer.USER_APPROVED),
                count=len(mem.store.all()),
            ),
        ]
        return MemoryLayersResponse(layers=layers)

    @app.get("/v1/memory/working", response_model=WorkingMemoryResponse)
    def get_working_memory(request: Request) -> WorkingMemoryResponse:
        """Return working-memory entries for the authenticated account."""
        mem = _memory_for_request(request)
        entries = [
            WorkingEntryResponse(
                role=entry.role,
                content=entry.content,
                timestamp=entry.timestamp.isoformat(),
                metadata=entry.metadata or {},
            )
            for entry in mem.working.get_entries()
        ]
        return WorkingMemoryResponse(entries=entries, total=len(entries))

    @app.get("/v1/memory/semantic", response_model=SemanticSearchResponse)
    def search_semantic(
        request: Request,
        q: str = Query(..., min_length=1),
    ) -> SemanticSearchResponse:
        """Search semantic memory belonging to the authenticated account."""
        mem = _memory_for_request(request)
        results = mem.search_semantic(q, top_k=10)
        return SemanticSearchResponse(
            query=q,
            results=[
                SemanticSearchResult(
                    id=result["id"],
                    content=result["content"],
                    similarity=result["similarity"],
                    metadata=result.get("metadata", {}),
                    created_at=result["created_at"],
                )
                for result in results
            ],
        )

    @app.post("/v1/memory/consolidate", response_model=ConsolidateResponse)
    def consolidate_memory(request: Request) -> ConsolidateResponse:
        """Consolidate memory only inside the authenticated account workspace."""
        mem = _memory_for_request(request)
        result = mem.auto_consolidate_if_needed()
        return ConsolidateResponse(
            consolidated=result.get("consolidated", 0),
            skipped=result.get("skipped", 1),
        )

    @app.get("/v1/memory/stats")
    def memory_stats(request: Request) -> dict[str, Any]:
        """Return memory statistics for the authenticated account only."""
        mem = _memory_for_request(request)
        try:
            raw = mem.get_stats()
        except Exception:
            raw = {}
        layers = {
            "working": {"count": len(mem.working), "entries": len(mem.working)},
            "episodic": {"count": len(mem.episodic), "events": len(mem.episodic)},
            "semantic": {"count": len(mem.semantic), "entries": len(mem.semantic)},
            "user_approved": {"count": len(mem.store.all())},
        }
        total = sum(layer.get("count", 0) for layer in layers.values())
        oldest = None
        candidates = []
        for entry in mem.working.get_entries():
            timestamp = entry.timestamp
            if oldest is None or timestamp < oldest:
                oldest = timestamp
            candidates.append({
                "id": getattr(entry, "id", str(timestamp)),
                "timestamp": timestamp.isoformat(),
            })
        for event in mem.episodic.get_events():
            timestamp = getattr(event, "timestamp", None)
            if timestamp and (oldest is None or timestamp < oldest):
                oldest = timestamp
            if timestamp:
                candidates.append({
                    "id": getattr(event, "id", str(timestamp)),
                    "timestamp": timestamp.isoformat(),
                })
        return {
            "total_entries": total,
            "layers": layers,
            "oldest_entry": oldest.isoformat() if oldest else None,
            "pruning_candidates": candidates[:50],
            "raw_stats": raw,
        }

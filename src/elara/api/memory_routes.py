"""Memory API — REST endpoints for memory layer management."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from fastapi import FastAPI, HTTPException, Query, status
from pydantic import BaseModel, Field

from elara.memory import (
    EpisodicMemory,
    EpisodicEvent,
    LayeredMemory,
    MemoryLayer,
    SemanticMemory,
    WorkingMemory,
    WorkingMemoryEntry,
)

logger = logging.getLogger("elara.api.memory")


# ---------------------------------------------------------------------------
# Global memory store (initialized at server startup)
# ---------------------------------------------------------------------------

_layered_memory: LayeredMemory | None = None


def get_memory() -> LayeredMemory:
    """Return the shared LayeredMemory instance."""
    global _layered_memory
    if _layered_memory is None:
        _layered_memory = LayeredMemory(
            workspace_path=".",
            working_max_entries=20,
            episodic_max_events=10000,
            semantic_max_entries=50000,
        )
    return _layered_memory


# ---------------------------------------------------------------------------
# Pydantic Models
# ---------------------------------------------------------------------------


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


# ---------------------------------------------------------------------------
# Route Registration
# ---------------------------------------------------------------------------


def register_routes(app: FastAPI) -> None:
    """Register memory management routes."""

    @app.get("/v1/memory/layers", response_model=MemoryLayersResponse)
    def list_memory_layers() -> MemoryLayersResponse:
        """Return all memory layers with their stats."""
        mem = get_memory()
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
    def get_working_memory() -> WorkingMemoryResponse:
        """Return current working memory entries."""
        mem = get_memory()
        entries = [
            WorkingEntryResponse(
                role=e.role,
                content=e.content,
                timestamp=e.timestamp.isoformat(),
                metadata=e.metadata or {},
            )
            for e in mem.working.get_entries()
        ]
        return WorkingMemoryResponse(entries=entries, total=len(entries))

    @app.get("/v1/memory/semantic", response_model=SemanticSearchResponse)
    def search_semantic(q: str = Query(..., min_length=1)) -> SemanticSearchResponse:
        """Search semantic memory by similarity."""
        mem = get_memory()
        results = mem.search_semantic(q, top_k=10)
        return SemanticSearchResponse(
            query=q,
            results=[
                SemanticSearchResult(
                    id=r["id"],
                    content=r["content"],
                    similarity=r["similarity"],
                    metadata=r.get("metadata", {}),
                    created_at=r["created_at"],
                )
                for r in results
            ],
        )

    @app.post("/v1/memory/consolidate", response_model=ConsolidateResponse)
    def consolidate_memory() -> ConsolidateResponse:
        """Run episodic -> semantic consolidation."""
        mem = get_memory()
        result = mem.auto_consolidate_if_needed()
        return ConsolidateResponse(
            consolidated=result.get("consolidated", 0),
            skipped=result.get("skipped", 1),
        )

    @app.get("/v1/memory/stats")
    def memory_stats() -> dict[str, Any]:
        """Return memory layer statistics including counts, sizes, oldest entry, and pruning candidates."""
        mem = get_memory()
        try:
            raw = mem.get_stats()
        except Exception:
            raw = {}
        # Enrich with size info where available
        layers = {
            "working": {
                "count": len(mem.working),
                "entries": len(mem.working),
            },
            "episodic": {
                "count": len(mem.episodic),
                "events": len(mem.episodic),
            },
            "semantic": {
                "count": len(mem.semantic),
                "entries": len(mem.semantic),
            },
            "user_approved": {
                "count": len(mem.store.all()),
            },
        }
        total = sum(v.get("count", 0) for v in layers.values())
        # Estimate oldest entry from working + episodic timestamps
        oldest = None
        candidates = []
        try:
            for entry in mem.working.get_entries():
                ts = entry.timestamp
                if oldest is None or ts < oldest:
                    oldest = ts
                candidates.append({"id": getattr(entry, "id", str(ts)), "timestamp": ts.isoformat() if hasattr(ts, "isoformat") else str(ts)})
        except Exception:
            pass
        try:
            for ev in mem.episodic.get_events():
                ts = getattr(ev, "timestamp", None)
                if ts and (oldest is None or ts < oldest):
                    oldest = ts
                candidates.append({"id": getattr(ev, "id", str(ts)), "timestamp": ts.isoformat() if hasattr(ts, "isoformat") else str(ts)})
        except Exception:
            pass
        return {
            "total_entries": total,
            "layers": layers,
            "oldest_entry": oldest.isoformat() if oldest else None,
            "pruning_candidates": candidates[:50],
            "raw_stats": raw,
        }

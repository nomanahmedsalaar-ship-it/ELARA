"""Hippocampus cell — layered memory management for the ELARA colony.

HippocampusCell is a BioCell of kind ``CellKind.HIPPOCAMPUS`` that wraps the
existing ``elara.memory`` package layers behind a single cell interface:

- One ``MemoryOrganelle`` per memory layer (working / episodic / semantic /
  user_approved), used for utilization/health tracking.
- Per-layer **consent enforcement**: writes and searches are blocked on any
  layer whose consent has not been granted.
- **Consolidation pipeline**: episodic events are summarized into semantic
  entries and marked as consolidated so they are not reprocessed.
- **Cross-layer search** returning a structured ``MemoryQueryResult``.
- **Pruning / archival**: age-based removal per layer; removed entries are
  moved to a per-layer archive rather than destroyed.

Only pure stdlib plus the existing ``elara.memory`` package are used.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any
import threading

from elara.bio.cell import BioCell, CellKind
from elara.bio.organelle import MemoryOrganelle
from elara.memory import (
    EpisodicEvent,
    EpisodicMemory,
    Memory,
    MemoryLayer,
    MemoryStore,
    SemanticMemory,
    WorkingMemory,
    WorkingMemoryEntry,
)
from elara.memory.consolidated import ConsentStatus

#: Layers the hippocampus manages, in canonical order.
DEFAULT_LAYERS: list[MemoryLayer] = [
    MemoryLayer.WORKING,
    MemoryLayer.EPISODIC,
    MemoryLayer.SEMANTIC,
    MemoryLayer.USER_APPROVED,
]


@dataclass
class MemoryQueryResult:
    """Structured result of a cross-layer memory query."""

    query: str
    layers: dict[str, list[dict]] = field(default_factory=dict)

    @property
    def total(self) -> int:
        """Total number of hits across all layers."""
        return sum(len(v) for v in self.layers.values())

    def as_dict(self) -> dict[str, Any]:
        """Plain-dict representation (JSON-serializable)."""
        return {"query": self.query, "layers": self.layers, "total": self.total}


class HippocampusCell(BioCell):
    """Layered memory management cell for the ELARA colony.

    Wraps the ``elara.memory`` layers (working, episodic, semantic,
    user-approved) with consent enforcement, consolidation, cross-layer
    search, and age-based pruning with archival.

    Parameters
    ----------
    id:
        Unique cell id.
    name:
        Human-readable cell name.
    working_max_entries:
        Window size for the working memory layer.
    episodic_max_events:
        Maximum number of episodic events retained.
    semantic_max_entries:
        Maximum number of semantic entries retained.
    embedding_provider:
        Optional embedding provider for semantic memory (falls back to
        a deterministic hash embedding when None).
    metadata:
        Arbitrary cell metadata.
    """

    def __init__(
        self,
        id: str,
        name: str = "hippocampus",
        working_max_entries: int = 20,
        episodic_max_events: int = 10000,
        semantic_max_entries: int = 50000,
        embedding_provider: Any | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            id=id,
            name=name,
            kind=CellKind.HIPPOCAMPUS.value,
            metadata=metadata or {},
        )

        # --- memory layers (backed by elara.memory) ---
        self._working = WorkingMemory(max_entries=working_max_entries)
        self._episodic = EpisodicMemory(max_events=episodic_max_events)
        self._semantic = SemanticMemory(
            embedding_provider=embedding_provider,
            max_entries=semantic_max_entries,
        )
        # In-memory store (no persistence path) for user-approved memories.
        self._user_store = MemoryStore(None)

        # Lock for consent check + write atomicity
        self._lock = threading.RLock()

        # --- consent tracking (per layer) ---
        self._consent: dict[MemoryLayer, ConsentStatus] = {
            layer: ConsentStatus.NOT_REQUESTED for layer in DEFAULT_LAYERS
        }
        self._consent_scopes: dict[MemoryLayer, str] = {}

        # --- archival store for pruned entries (layer value -> entries) ---
        self._archive: dict[str, list[dict]] = {
            layer.value: [] for layer in DEFAULT_LAYERS
        }

        # --- one memory organelle per layer (utilization tracking) ---
        for layer in DEFAULT_LAYERS:
            organelle = MemoryOrganelle(
                id=f"{self.id}_memory_{layer.value}",
                name=f"memory_{layer.value}",
                kind="memory",
                capacity=1.0,
            )
            organelle.metadata["layer"] = layer.value
            self.add_organelle(organelle)

    # ------------------------------------------------------------------ consent

    def request_consent(self, layer: MemoryLayer | str, scope: str = "all") -> bool:
        """Request consent for a memory layer. Returns True if already granted, else marks pending and returns False."""
        layer = self._coerce_layer(layer)
        if self._consent.get(layer) == ConsentStatus.GRANTED:
            return True
        self._consent[layer] = ConsentStatus.PENDING
        self._consent_scopes[layer] = scope
        return False

    def grant_consent(self, layer: MemoryLayer | str, scope: str = "all") -> bool:
        """Explicitly grant consent for a memory layer.

        Returns True for convenience.
        """
        layer = self._coerce_layer(layer)
        self._consent[layer] = ConsentStatus.GRANTED
        self._consent_scopes[layer] = scope
        return True

    def revoke_consent(self, layer: MemoryLayer | str) -> None:
        """Revoke consent for a memory layer (blocks writes and reads)."""
        layer = self._coerce_layer(layer)
        self._consent[layer] = ConsentStatus.DENIED

    def check_consent(self, layer: MemoryLayer | str) -> bool:
        """Return True only when consent is explicitly granted."""
        layer = self._coerce_layer(layer)
        return self._consent.get(layer) is ConsentStatus.GRANTED

    # ------------------------------------------------------------------ writes

    def add_working(self, role: str, content: str, metadata: dict | None = None) -> None:
        """Add an entry to working memory.

        Working memory is in-context only, so writes are always allowed
        (matching ``LayeredMemory.add_to_working`` semantics).
        """
        self._working.add(role, content, metadata)
        self._bump(MemoryLayer.WORKING)

    def record_event(
        self,
        event_type: str,
        description: str,
        metadata: dict | None = None,
        related_task_id: str | None = None,
        agent_name: str | None = None,
    ) -> EpisodicEvent | None:
        """Record an episodic event; returns None when consent is blocked."""
        with self._lock:
            if not self.check_consent(MemoryLayer.EPISODIC):
                return None
            event = self._episodic.record(
                event_type=event_type,
                description=description,
                metadata=metadata,
                related_task_id=related_task_id,
                agent_name=agent_name,
            )
            self._bump(MemoryLayer.EPISODIC)
            return event

    def add_semantic(self, content: str, metadata: dict | None = None) -> str | None:
        """Add a semantic memory entry; returns None when consent is blocked."""
        with self._lock:
            if not self.check_consent(MemoryLayer.SEMANTIC):
                return None
            entry_id = self._semantic.add(content, metadata)
            self._bump(MemoryLayer.SEMANTIC)
            return entry_id

    def write_user_approved(self, content: str, category: str = "profile") -> bool:
        """Write to user-approved memory; returns False when consent is blocked."""
        with self._lock:
            if not self.check_consent(MemoryLayer.USER_APPROVED):
                return False
            self._user_store.save(
                Memory(content=content, memory_type="long_term", category=category)
            )
            self._bump(MemoryLayer.USER_APPROVED)
            return True

    # ------------------------------------------------------------------ consolidation

    def consolidate(self) -> dict[str, Any]:
        """Consolidate episodic events into semantic memory.

        Each un-consolidated episodic event becomes a semantic entry tagged
        with ``source="consolidation"`` and the originating event id. The
        event's metadata is then flagged ``consolidated=True`` so a second
        run produces no duplicates.

        Returns ``{"consolidated": n, "blocked": bool}``.
        """
        if not (
            self.check_consent(MemoryLayer.EPISODIC)
            and self.check_consent(MemoryLayer.SEMANTIC)
        ):
            return {"consolidated": 0, "blocked": True}

        consolidated = 0
        for event in list(self._episodic._events):
            if event.metadata.get("consolidated"):
                continue
            content = f"{event.event_type}: {event.description}"
            if event.metadata.get("result"):
                content += f" Result: {event.metadata['result']}"
            self._semantic.add(
                content=content,
                metadata={
                    "source": "consolidation",
                    "source_event_id": event.id,
                    "event_type": event.event_type,
                    "related_task_id": event.related_task_id,
                },
                source_memory_id=event.related_task_id,
            )
            event.metadata["consolidated"] = True
            consolidated += 1

        if consolidated:
            self._bump(MemoryLayer.EPISODIC)
            self._bump(MemoryLayer.SEMANTIC)
        return {"consolidated": consolidated, "blocked": False}

    # ------------------------------------------------------------------ query

    def search(
        self,
        query: str,
        layers: list[MemoryLayer | str] | None = None,
        top_k: int = 5,
    ) -> MemoryQueryResult:
        """Search across memory layers.

        Only layers with granted consent are searched. Returns a
        ``MemoryQueryResult`` whose ``layers`` dict is keyed by layer value
        and holds the hit dicts for that layer.
        """
        targets = [self._coerce_layer(l) for l in (layers or DEFAULT_LAYERS)]
        results: dict[str, list[dict]] = {layer.value: [] for layer in targets}
        needle = query.lower()

        for layer in targets:
            if not self.check_consent(layer):
                continue
            if layer is MemoryLayer.WORKING:
                for e in self._working.get_entries():
                    if needle in e.content.lower():
                        results[layer.value].append(
                            {
                                "content": e.content,
                                "role": e.role,
                                "timestamp": e.timestamp.isoformat(),
                            }
                        )
                    if len(results[layer.value]) >= top_k:
                        break
            elif layer is MemoryLayer.EPISODIC:
                for event in self._episodic.get_events(limit=100):
                    if needle in event["description"].lower():
                        results[layer.value].append(event)
                    if len(results[layer.value]) >= top_k:
                        break
            elif layer is MemoryLayer.SEMANTIC:
                for entry in self._semantic.search(query, top_k=top_k):
                    if needle in entry["content"].lower():
                        results[layer.value].append(entry)
            elif layer is MemoryLayer.USER_APPROVED:
                for m in self._user_store.all():
                    if needle in m.content.lower():
                        results[layer.value].append(
                            {"content": m.content, "category": m.category}
                        )
                    if len(results[layer.value]) >= top_k:
                        break

        self._bump(MemoryLayer.WORKING, cost=0.02)
        return MemoryQueryResult(query=query, layers=results)

    def query(self, *args, **kwargs) -> MemoryQueryResult:
        """Alias of :meth:`search` (cross-layer query interface)."""
        return self.search(*args, **kwargs)

    # ------------------------------------------------------------------ pruning / archival

    def prune(
        self,
        max_age_hours: float = 24.0,
        layers: list[MemoryLayer | str] | None = None,
    ) -> dict[str, int]:
        """Remove entries older than ``max_age_hours`` from the given layers.

        Removed entries are moved to the per-layer archive (see
        :meth:`get_archive`). Returns a mapping of layer value -> removed
        count.
        """
        now = datetime.now(timezone.utc)
        max_age = timedelta(hours=max_age_hours)
        targets = [self._coerce_layer(l) for l in (layers or DEFAULT_LAYERS)]
        removed: dict[str, int] = {}
        for layer in targets:
            removed[layer.value] = self._prune_layer(layer, now, max_age)
        return removed

    def _prune_layer(self, layer: MemoryLayer, now: datetime, max_age: timedelta) -> int:
        """Prune a single layer; returns the number of entries removed."""
        archived_before = len(self._archive[layer.value])
        if layer is MemoryLayer.WORKING:
            keep: list[WorkingMemoryEntry] = []
            for e in self._working.get_entries():
                if now - e.timestamp > max_age:
                    self._archive[layer.value].append(
                        {
                            "content": e.content,
                            "role": e.role,
                            "timestamp": e.timestamp.isoformat(),
                        }
                    )
                else:
                    keep.append(e)
            self._working.clear()
            for e in keep:
                self._working.add(e.role, e.content, e.metadata)
        elif layer is MemoryLayer.EPISODIC:
            # Same-package maintenance: the episodic layer has no public
            # deletion API, so we rewrite the internal event list.
            events = self._episodic._events
            keep_events = []
            for e in events:
                if now - e.timestamp > max_age:
                    self._archive[layer.value].append(
                        {
                            "id": e.id,
                            "timestamp": e.timestamp.isoformat(),
                            "event_type": e.event_type,
                            "description": e.description,
                            "metadata": dict(e.metadata),
                            "related_task_id": e.related_task_id,
                            "agent_name": e.agent_name,
                        }
                    )
                else:
                    keep_events.append(e)
            self._episodic._events[:] = keep_events
        elif layer is MemoryLayer.SEMANTIC:
            # Same-package maintenance: the semantic layer has no public
            # deletion API, so we pop stale entries from the dict.
            entries = self._semantic._entries
            stale_ids = [
                eid
                for eid, entry in entries.items()
                if now - entry.created_at > max_age
            ]
            for eid in stale_ids:
                entry = entries.pop(eid)
                self._archive[layer.value].append(
                    {
                        "id": entry.id,
                        "content": entry.content,
                        "created_at": entry.created_at.isoformat(),
                        "metadata": dict(entry.metadata),
                    }
                )
        else:  # USER_APPROVED
            memories = self._user_store.all()
            keep_memories: list[Memory] = []
            for m in memories:
                if now - m.created_at > max_age:
                    self._archive[layer.value].append(
                        {
                            "content": m.content,
                            "category": m.category,
                            "created_at": m.created_at.isoformat(),
                        }
                    )
                else:
                    keep_memories.append(m)
            self._user_store.clear()
            for m in keep_memories:
                self._user_store.save(m)

        # Return number removed from this layer
        return len(self._archive[layer.value]) - archived_before

    # ------------------------------------------------------------------ archival / stats

    def get_archive(self, layer: MemoryLayer | str) -> list[dict]:
        """Return archived (pruned) entries for a layer."""
        layer = self._coerce_layer(layer)
        return list(self._archive.get(layer.value, []))

    def get_stats(self) -> dict[str, Any]:
        """Summary statistics for the cell's memory layers."""
        return {
            "cell_id": self.id,
            "kind": self.kind,
            "working_entries": len(self._working),
            "episodic_events": len(self._episodic),
            "semantic_entries": len(self._semantic),
            "user_approved_memories": len(self._user_store.all()),
            "archived": {
                layer: len(entries)
                for layer, entries in self._archive.items()
            },
            "consents": {
                layer.value: status.value
                for layer, status in self._consent.items()
            },
        }

    # ------------------------------------------------------------------ internals

    def _coerce_layer(self, layer: MemoryLayer | str) -> MemoryLayer:
        if isinstance(layer, MemoryLayer):
            return layer
        return MemoryLayer(layer)

    def _bump(self, layer: MemoryLayer | str, cost: float = 0.05) -> None:
        """Adjust the utilization of the layer's memory organelle."""
        layer = self._coerce_layer(layer)
        organelles = self.find_organelle("memory")
        for o in organelles:
            if o.metadata.get("layer") == layer.value:
                o._adjust_workload(cost)
                break
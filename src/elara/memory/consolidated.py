import json
import os
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from enum import StrEnum

from elara.memory import (
    Memory,
    MemoryStore,
    MemoryProfile,
    MemoryProfileService,
    MemoryProfileFormatter,
    MemoryRetriever,
    MemoryWriter,
    WorkingMemory,
    WorkingMemoryEntry,
    EpisodicMemory,
    EpisodicEvent,
    SemanticMemory,
    SemanticMemoryEntry,
)
from elara.tasks.models import Task, TaskStatus


class MemoryLayer(StrEnum):
    """Memory layer types."""
    WORKING = "working"
    EPISODIC = "episodic"
    SEMANTIC = "semantic"
    TASK = "task"
    USER_APPROVED = "user_approved"


class ConsentStatus(StrEnum):
    """User consent status for memory storage."""
    GRANTED = "granted"
    DENIED = "denied"
    PENDING = "pending"
    NOT_REQUESTED = "not_requested"


@dataclass
class MemoryConsent:
    """User consent for memory storage."""
    layer: MemoryLayer
    status: ConsentStatus = ConsentStatus.NOT_REQUESTED
    granted_at: datetime | None = None
    denied_at: datetime | None = None
    scope: str = "all"  # "all" | "specific_categories"


class LayeredMemory:
    """Unified layered memory system with all memory layers."""

    def __init__(
            self,
            workspace_path: str = ".",
            embedding_provider: Any = None,
            embedding_dim: int = 384,
            working_max_entries: int = 20,
            episodic_max_events: int = 10000,
            semantic_max_entries: int = 50000,
        ) -> None:
        # Paths
        self.workspace_path = workspace_path

        # Lock for consent check + write atomicity
        self._lock = threading.RLock()

        # Consent tracking
        self._consents: dict[MemoryLayer, MemoryConsent] = {
            layer: MemoryConsent(layer=layer)
            for layer in MemoryLayer
        }
        # Load persisted consents if present (overwrites defaults)
        self.load_consent()

        # Memory layers
        self.working = WorkingMemory(max_entries=working_max_entries)
        self.episodic = EpisodicMemory(max_events=10000)
        self.semantic = SemanticMemory(
            embedding_provider=embedding_provider,
            embedding_dim=embedding_dim,
            max_entries=50000,
        )

        # Existing persistent stores
        self.store = MemoryStore(f"{workspace_path}/data/memories.json")
        self.profile_service = MemoryProfileService(self.store)
        self.retriever = MemoryRetriever(self.store)
        self.writer = MemoryWriter(self.store)

        # Task memory (uses existing task store)
        self.task_store = None  # Set via set_task_store()

        # Consolidation state
        self._last_consolidation: datetime | None = None
        self._consolidation_interval_hours = 24

    # ==================== CONSENT MANAGEMENT ====================

    def request_consent(self, layer: MemoryLayer, scope: str = "all") -> bool:
        """Request user consent for a memory layer. Returns True only if
        consent is already granted; otherwise marks the layer as PENDING
        and returns False.

        Use ``grant_consent()`` to explicitly grant after the user approves.
        """
        consent = self._consents[layer]
        if consent.status == ConsentStatus.GRANTED:
            return True
        consent.status = ConsentStatus.PENDING
        consent.scope = scope
        return False

    def grant_consent(self, layer: MemoryLayer, scope: str = "all") -> bool:
        """Explicitly grant consent for a memory layer and persist it."""
        consent = self._consents[layer]
        consent.status = ConsentStatus.GRANTED
        consent.granted_at = datetime.now(timezone.utc)
        consent.scope = scope
        self._persist_consent()
        return True

    def check_consent(self, layer: MemoryLayer) -> bool:
        """Check if user has granted consent for a layer."""
        consent = self._consents.get(layer)
        return consent is not None and consent.status == ConsentStatus.GRANTED

    def revoke_consent(self, layer: MemoryLayer) -> None:
        """Revoke consent, erase that layer's existing data, and persist denial."""
        with self._lock:
            consent = self._consents[layer]
            consent.status = ConsentStatus.DENIED
            consent.denied_at = datetime.now(timezone.utc)

            # Revocation is retroactive: data collected under the consent is
            # removed from that layer. Task records are operational records,
            # not memory, and are deliberately preserved.
            if layer == MemoryLayer.WORKING:
                self.working.clear()
            elif layer == MemoryLayer.EPISODIC:
                self.episodic.clear()
            elif layer == MemoryLayer.SEMANTIC:
                self.semantic.clear()
            elif layer == MemoryLayer.USER_APPROVED:
                self.store.clear()

            self._persist_consent()

    # ==================== WORKING MEMORY ====================

    def add_to_working(self, role: str, content: str, metadata: dict | None = None) -> None:
        """Add transient context unless the user has explicitly revoked it."""
        with self._lock:
            consent = self._consents[MemoryLayer.WORKING]
            if consent.status == ConsentStatus.DENIED:
                return
            self.working.add(role, content, metadata)

    def get_working_context(self) -> str:
        with self._lock:
            if not self.check_consent(MemoryLayer.WORKING):
                return ""
            return self.working.to_context_string()

    def clear_working(self) -> None:
        self.working.clear()

    # ==================== EPISODIC MEMORY ====================

    def record_episode(
        self,
        event_type: str,
        description: str,
        metadata: dict | None = None,
        related_task_id: str | None = None,
        agent_name: str | None = None,
    ) -> None:
        """Record an episodic event."""
        with self._lock:
            if not self.check_consent(MemoryLayer.EPISODIC):
                return
            self.episodic.record(
                event_type=event_type,
                description=description,
                metadata=metadata,
                related_task_id=related_task_id,
                agent_name=agent_name,
            )

    def get_episodes(
        self,
        event_type: str | None = None,
        related_task_id: str | None = None,
        agent_name: str | None = None,
        limit: int = 100,
    ) -> list[dict]:
        with self._lock:
            if not self.check_consent(MemoryLayer.EPISODIC):
                return []
            return self.episodic.get_events(
                event_type=event_type,
                related_task_id=related_task_id,
                agent_name=agent_name,
                limit=limit,
            )

    # ==================== SEMANTIC MEMORY ====================

    def add_semantic(
        self,
        content: str,
        metadata: dict | None = None,
        source_memory_id: str | None = None,
    ) -> str | None:
        """Add to semantic memory with embedding."""
        with self._lock:
            if not self.check_consent(MemoryLayer.SEMANTIC):
                return None
            return self.semantic.add(content, metadata, source_memory_id)

    def add_from_memory(self, memory) -> str | None:
        """Add from existing Memory object."""
        with self._lock:
            if not self.check_consent(MemoryLayer.SEMANTIC):
                return None
            return self.semantic.add_from_memory(memory)

    def search_semantic(
        self,
        query: str,
        top_k: int = 10,
        threshold: float = 0.0,
        filter_metadata: dict | None = None,
    ) -> list[dict]:
        with self._lock:
            if not self.check_consent(MemoryLayer.SEMANTIC):
                return []
            return self.semantic.search(query, top_k, threshold, filter_metadata)

    # ==================== TASK MEMORY ====================

    def set_task_store(self, task_store) -> None:
        """Set the task store for task memory operations."""
        self.task_store = task_store

    def get_task_memory(self, task_id: str) -> dict | None:
        """Get task context for memory."""
        if self.task_store is None:
            return None
        task = self.task_store.get(task_id)
        if task is None:
            return None
        return {
            "id": task.id,
            "goal": task.goal,
            "status": task.status.value,
            "priority": task.priority,
            "created_at": task.created_at.isoformat(),
            "started_at": task.started_at.isoformat() if task.started_at else None,
            "completed_at": task.completed_at.isoformat() if task.completed_at else None,
            "result": task.result,
            "error": task.error,
            "metadata": task.metadata,
        }

    def get_recoverable_tasks(self) -> list[dict]:
        """Get tasks that can be recovered after restart."""
        if self.task_store is None:
            return []
        return [
            {
                "id": t.id,
                "goal": t.goal,
                "status": t.status.value,
                "priority": t.priority,
                "created_at": t.created_at.isoformat(),
            }
            for t in self.task_store.get_recoverable_tasks()
        ]

    # ==================== USER-APPROVED MEMORY ====================

    def write_user_approved(
        self,
        content: str,
        category: str = "profile",
    ) -> bool:
        """Write to user-approved memory (explicit consent required)."""
        with self._lock:
            if not self.check_consent(MemoryLayer.USER_APPROVED):
                return False
            self.writer.save(content, category=category)
            return True

    def _persist_consent(self) -> None:
        """Persist consent records to the workspace data directory."""
        filename = Path(self.workspace_path) / "data" / "consent.json"
        filename.parent.mkdir(parents=True, exist_ok=True)
        try:
            data = {layer.value: {
                "status": consent.status.value,
                "scope": consent.scope,
                "granted_at": consent.granted_at.isoformat() if consent.granted_at else None,
                "denied_at": consent.denied_at.isoformat() if consent.denied_at else None
            } for layer, consent in self._consents.items()}
        except Exception:
            # Ensure no failure if storing
            return
        json.dump({"schema_version": 1, "consents": data}, filename.open("w", encoding="utf-8"), indent=2)

    def load_consent(self) -> None:
        """Load existing consent records if persistence file exists."""
        filename = Path(self.workspace_path) / "data" / "consent.json"
        if not filename.exists():
            return
        try:
            with filename.open("r", encoding="utf-8") as f:
                payload = json.load(f)
            for layer_str, props in payload.get("consents", {}).items():
                layer = MemoryLayer(layer_str)
                cons = self._consents.get(layer)
                if cons:
                    cons.status = ConsentStatus(props.get("status", "not_requested"))
                    cons.scope = props.get("scope", "all")
                    granted_str = props.get("granted_at")
                    cons.granted_at = datetime.fromisoformat(granted_str) if granted_str else None
                    denied_str = props.get("denied_at")
                    cons.denied_at = datetime.fromisoformat(denied_str) if denied_str else None
        except Exception:
            # If load fails silently, use defaults
            pass

    # ==================== UNIFIED RETRIEVAL ====================

    def search_all(
        self,
        query: str,
        layers: list[MemoryLayer] | None = None,
        top_k: int = 10,
    ) -> dict[MemoryLayer, list[dict]]:
        with self._lock:

            """Search across all memory layers."""
            if layers is None:
                layers = [
                    MemoryLayer.WORKING,
                    MemoryLayer.EPISODIC,
                    MemoryLayer.SEMANTIC,
                    MemoryLayer.TASK,
                    MemoryLayer.USER_APPROVED,
                ]

            results = {}

            if MemoryLayer.WORKING in layers and self.check_consent(MemoryLayer.WORKING):
                # Search working memory (simple text match)
                entries = self.working.get_entries()
                matches = [
                    {"content": e.content, "role": e.role, "timestamp": e.timestamp.isoformat()}
                    for e in entries
                    if query.lower() in e.content.lower()
                ]
                results[MemoryLayer.WORKING] = matches[:5]

            if MemoryLayer.EPISODIC in layers and self.check_consent(MemoryLayer.EPISODIC):
                episodes = self.episodic.get_events(limit=5)
                results[MemoryLayer.EPISODIC] = episodes

            if MemoryLayer.SEMANTIC in layers and self.check_consent(MemoryLayer.SEMANTIC):
                semantic_results = self.semantic.search(query, top_k=5)
                results[MemoryLayer.SEMANTIC] = semantic_results

            if MemoryLayer.TASK in layers and self.task_store is not None:
                # Search task goals
                tasks = self.task_store.list(limit=20)
                matches = [
                    {"id": t.id, "goal": t.goal, "status": t.status.value}
                    for t in tasks
                    if query.lower() in t.goal.lower()
                ]
                results[MemoryLayer.TASK] = matches[:5]

            if MemoryLayer.USER_APPROVED in layers and self.check_consent(MemoryLayer.USER_APPROVED):
                # Search user-approved memory
                memories = self.store.all()
                matches = [
                    {"content": m.content, "category": m.category}
                    for m in memories
                    if query.lower() in m.content.lower()
                ]
                results[MemoryLayer.USER_APPROVED] = matches[:5]

            return results

    def clear_all(self) -> dict[str, int]:
        """Clear all personal memory layers without deleting tasks or consent."""
        with self._lock:
            counts = {
                "working": len(self.working),
                "episodic": len(self.episodic),
                "semantic": len(self.semantic),
                "user_approved": len(self.store.all()),
            }
            self.working.clear()
            self.episodic.clear()
            self.semantic.clear()
            self.store.clear()
            return counts

    # ==================== CONSOLIDATION ====================

    def should_consolidate(self) -> bool:
        """Check if consolidation should run."""
        if self._last_consolidation is None:
            return True
        elapsed = datetime.now(timezone.utc) - self._last_consolidation
        return elapsed.total_seconds() > self._consolidation_interval_hours * 3600

    def consolidate(self) -> dict[str, int]:
        """
        Consolidate episodic memories into semantic memory.
        Revocation and consolidation are serialized so a completed
        revocation cannot be followed by a late semantic write.
        """
        with self._lock:
            if not self.check_consent(MemoryLayer.SEMANTIC) or not self.check_consent(MemoryLayer.EPISODIC):
                return {"consolidated": 0, "skipped": 1}

            episodes = self.episodic.get_events(
                event_type="task_completed",
                limit=50,
            )

            consolidated = 0
            for ep in episodes:
                meta = ep.get("metadata", {})
                if not meta.get("consolidated", False):
                    content = f"Task completed: {ep['description']}"
                    if ep.get("metadata", {}).get("result"):
                        content += f" Result: {ep['metadata']['result']}"

                    self.semantic.add(
                        content=content,
                        metadata={
                            "source": "consolidation",
                            "original_event_id": ep["id"],
                            "task_id": ep.get("related_task_id"),
                        },
                        source_memory_id=ep.get("related_task_id"),
                    )
                    ep["metadata"]["consolidated"] = True
                    consolidated += 1

            self._last_consolidation = datetime.now(timezone.utc)
            return {"consolidated": consolidated}

    def auto_consolidate_if_needed(self) -> dict[str, int]:
        """Run consolidation if interval has passed."""
        if self.should_consolidate():
            return self.consolidate()
        return {"consolidated": 0, "skipped": 1}

    # ==================== CONTEXT BUILDING ====================

    def build_context(self, query: str | None = None) -> str:
        with self._lock:

            """Build full context string for LLM."""
            parts = []

            # Working memory
            if self.check_consent(MemoryLayer.WORKING):
                working_ctx = self.get_working_context()
                if working_ctx:
                    parts.append(f"=== WORKING MEMORY ===\n{working_ctx}")

            # Semantic memory (relevant to query)
            if query and self.check_consent(MemoryLayer.SEMANTIC):
                semantic_results = self.search_semantic(query, top_k=3)
                if semantic_results:
                    parts.append("=== RELEVANT SEMANTIC MEMORY ===")
                    for r in semantic_results:
                        parts.append(f"- {r['content'][:200]}")

            # User-approved profile
            if self.check_consent(MemoryLayer.USER_APPROVED):
                profile = self.profile_service.recall()
                if profile and profile != "I don't have any stored information about you.":
                    parts.append(f"=== USER PROFILE ===\n{profile}")

            return "\n\n".join(parts)

    def get_stats(self) -> dict:
        """Get memory system statistics."""
        return {
            "working_entries": len(self.working),
            "episodic_events": len(self.episodic),
            "semantic_entries": len(self.semantic),
            "user_approved_memories": len(self.store.all()),
            "consents": {
                layer.value: consent.status.value
                for layer, consent in self._consents.items()
            },
            "last_consolidation": self._last_consolidation.isoformat() if self._last_consolidation else None,
        }
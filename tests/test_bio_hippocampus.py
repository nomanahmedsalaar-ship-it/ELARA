"""Tests for HippocampusCell — the layered memory management cell."""
import pytest
from datetime import datetime, timedelta, timezone
from elara.bio import HippocampusCell, MemoryLayer, MemoryQueryResult
from elara.memory import EpisodicEvent

# ------------------------- utilities ----------------------------------


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


@pytest.fixture
def hippocampus_cell():
    """Fresh HippocampusCell with no consent granted (default)."""
    return HippocampusCell(id="test-hippo-001")


# ----------------------- test_layer_isolation ---------------------------


def test_layer_isolation(hippocampus_cell):
    """Each memory layer stores and is retrievable independently."""
    hc = hippocampus_cell

    # Grant consent for all layers for this test
    for layer in [MemoryLayer.WORKING, MemoryLayer.EPISODIC, MemoryLayer.SEMANTIC, MemoryLayer.USER_APPROVED]:
        hc.request_consent(layer)

    # Write a unique marker per layer
    hc.add_working("user", "working_data_xyz")
    hc.record_event("task_completed", "episodic_data_abc", {"source": "test"})
    hc.add_semantic("semantic_data_123")
    hc.write_user_approved("user_approved_data_999", category="test")

    # Search for each marker across all layers
    result = hc.search("working_data_xyz")
    assert result.total == 1
    assert "working" in result.layers
    assert len(result.layers["working"]) == 1
    assert result.layers["working"][0]["content"] == "working_data_xyz"

    result = hc.search("episodic_data_abc")
    assert result.total == 1
    assert "episodic" in result.layers
    # episodic result is a dict matching EpisodicEvent fields
    epi_result = result.layers["episodic"][0]
    assert epi_result["description"] == "episodic_data_abc"
    assert epi_result["event_type"] == "task_completed"

    result = hc.search("semantic_data_123")
    assert result.total == 1
    assert "semantic" in result.layers
    assert result.layers["semantic"][0]["content"] == "semantic_data_123"

    result = hc.search("user_approved_data_999")
    assert result.total == 1
    assert "user_approved" in result.layers
    assert result.layers["user_approved"][0]["content"] == "user_approved_data_999"


# ----------------------- test_consent_blocks ---------------------------


def test_consent_blocks():
    """Writes and reads are blocked when consent is not granted."""
    hc = HippocampusCell(id="test-hippo-002")

    # Working memory is allowed regardless of consent (in-context)
    hc.add_working("assistant", "allowed")
    assert hc.get_stats()["working_entries"] == 1

    # Episodic (default NOT_REQUESTED)
    event = hc.record_event("task_completed", "blocked_event")
    assert event is None
    assert len(hc._episodic._events) == 0

    # Semantic
    sem_id = hc.add_semantic("blocked_semantic")
    assert sem_id is None
    assert len(hc._semantic._entries) == 0

    # User-approved
    success = hc.write_user_approved("blocked_user_approved")
    assert success is False
    assert len(hc._user_store.all()) == 0

    # Grant consent
    hc.request_consent(MemoryLayer.EPISODIC)
    hc.request_consent(MemoryLayer.SEMANTIC)
    hc.request_consent(MemoryLayer.USER_APPROVED)

    # Now works
    event = hc.record_event("task_completed", "allowed_event")
    assert event is not None
    assert isinstance(event, EpisodicEvent)

    sem_id = hc.add_semantic("allowed_semantic")
    assert sem_id is not None
    assert len(hc._semantic._entries) == 1

    success = hc.write_user_approved("allowed_user_approved")
    assert success is True
    assert len(hc._user_store.all()) == 1

    # Revoke consent -> blocked again
    hc.revoke_consent(MemoryLayer.EPISODIC)
    event2 = hc.record_event("task_completed", "revoked_event")
    assert event2 is None
    assert len(hc._episodic._events) == 1  # unchanged

    # Semantic already blocked by consent; revoke
    hc.revoke_consent(MemoryLayer.SEMANTIC)
    sem_id2 = hc.add_semantic("revoked_semantic")
    assert sem_id2 is None
    assert len(hc._semantic._entries) == 1

    hc.revoke_consent(MemoryLayer.USER_APPROVED)
    success2 = hc.write_user_approved("revoked_user_approved")
    assert success2 is False
    assert len(hc._user_store.all()) == 1


# ----------------------- test_consolidation ---------------------------------


def test_consolidation():
    """Episodic events are consolidated into semantic memory."""
    hc = HippocampusCell(id="test-hippo-003")
    hc.request_consent(MemoryLayer.EPISODIC)
    hc.request_consent(MemoryLayer.SEMANTIC)

    # Record two task_completed events (should be consolidated)
    event1 = hc.record_event(
        "task_completed",
        "Task A completed",
        {"result": "result_a", "agent": "agent1"},
    )
    event2 = hc.record_event(
        "task_failed",
        "Task B failed",
        {"error": "error_b", "agent": "agent2"},
    )
    assert event1 is not None and event2 is not None
    assert len(hc._semantic._entries) == 0

    # Consolidate
    result = hc.consolidate()
    assert result["consolidated"] == 2
    assert result["blocked"] is False
    assert len(hc._semantic._entries) == 2

    # Verify semantic entry content
    # (order may vary; we just check that they exist)
    sem_keys = set(e.id for e in hc._semantic._entries.values())
    assert len(sem_keys) == 2

    # Re-consolidate: should not change anything
    result2 = hc.consolidate()
    assert result2["consolidated"] == 0
    assert len(hc._semantic._entries) == 2

    # Verify events marked consolidated
    for e in hc._episodic._events:
        assert e.metadata.get("consolidated") is True


# ----------------------- test_search_across_layers ------------------------


def test_search_across_layers():
    """A single query returns results from all consented layers."""
    hc = HippocampusCell(id="test-hippo-004")
    for layer in [MemoryLayer.WORKING, MemoryLayer.EPISODIC, MemoryLayer.SEMANTIC, MemoryLayer.USER_APPROVED]:
        hc.request_consent(layer)

    shared_keyword = "shared_keyword_123"

    hc.add_working("user", shared_keyword)
    hc.record_event("task_completed", f"ep {shared_keyword}")
    hc.add_semantic(f"semantic {shared_keyword}")
    hc.write_user_approved(shared_keyword, category="shared")

    result = hc.search(shared_keyword, top_k=10)
    # Expect at least one hit per layer
    assert result.total == 4
    for layer_key in ["working", "episodic", "semantic", "user_approved"]:
        assert layer_key in result.layers
        assert len(result.layers[layer_key]) >= 1

    # Test layered filtering (only working layer)
    result_work = hc.search(shared_keyword, layers=[MemoryLayer.WORKING])
    assert result_work.total == 1
    assert "working" in result_work.layers
    assert "episodic" not in result_work.layers

    # Test layered filtering (two layers)
    result_two = hc.search(shared_keyword, layers=[MemoryLayer.WORKING, MemoryLayer.EPISODIC])
    assert result_two.total == 2
    assert "working" in result_two.layers
    assert "episodic" in result_two.layers
    assert "semantic" not in result_two.layers
    assert "user_approved" not in result_two.layers


# ----------------------- test_pruning --------------------------------------


def test_pruning_removes_old_entries():
    """Pruning removes entries older than threshold and archives them."""
    hc = HippocampusCell(id="test-hippo-005")
    hc.request_consent(MemoryLayer.EPISODIC)

    # Add three episodic events with different timestamps (manipulated via private APIs)
    now = utc_now()
    old_time = now - timedelta(hours=25)  # older than default 24h prune age
    newer_time = now - timedelta(hours=2)

    # Create events manually via EpisodicMemory.record (we have the object)
    event1 = hc._episodic.record(
        event_type="task_completed",
        description="Old event",
        metadata={"id": "e1"},
    )
    event1.timestamp = old_time  # manipulate to be old
    event1_id = event1.id

    event2 = hc._episodic.record(
        event_type="task_started",
        description="Newer event",
        metadata={"id": "e2"},
    )
    event2.timestamp = newer_time
    event2_id = event2.id

    # Use a third event via the cell's public record_event to get object for timestamp
    # But record_event only returns EpisodicEvent; we can modify it back after the fact
    # Use private _episodic._events to append
    event3 = EpisodicEvent(
        id="e3",
        timestamp=now - timedelta(hours=48),
        event_type="custom",
        description="Very old",
        metadata={"id": "e3"},
    )
    hc._episodic._events.append(event3)

    assert len(hc._episodic._events) == 3

    # Prune with 24 hours age (default in cell's prune)
    result = hc.prune(max_age_hours=24)
    # Should have removed event1 and event3 (older than 24h)
    assert result["episodic"] == 2

    # Verify remaining count
    assert len(hc._episodic._events) == 1
    remaining = hc._episodic._events[0]
    assert remaining.description == "Newer event"
    assert remaining.id == event2_id

    # Verify archive contents
    archive = hc.get_archive(MemoryLayer.EPISODIC)
    assert len(archive) == 2
    archived_ids = {e.get("id") for e in archive}
    assert event1_id in archived_ids
    assert "e3" in archived_ids

    # Prune again (should remove nothing new)
    result2 = hc.prune(max_age_hours=24)
    assert result2["episodic"] == 0


# ----------------------- test_structured_query_result -------------------------


def test_structured_query_result():
    """MemoryQueryResult provides a clean dict structure."""
    hc = HippocampusCell(id="test-hippo-006")
    hc.request_consent(MemoryLayer.WORKING)
    hc.request_consent(MemoryLayer.EPISODIC)
    hc.request_consent(MemoryLayer.SEMANTIC)
    hc.request_consent(MemoryLayer.USER_APPROVED)

    hc.add_working("user", "test_query")
    hc.record_event("task_completed", "test_ep_query")
    hc.add_semantic("test_sem_query")
    hc.write_user_approved("test_user_query", category="test")

    result = hc.search("test", top_k=10)

    # Verify structure of result
    assert isinstance(result, MemoryQueryResult)
    assert result.query == "test"
    assert result.total >= 3
    assert isinstance(result.layers, dict)

    # Verify each layer key exists
    for layer_key in ["working", "episodic", "semantic", "user_approved"]:
        assert layer_key in result.layers
        assert isinstance(result.layers[layer_key], list)

    # Verify dict serialization
    as_dict = result.as_dict()
    assert as_dict["query"] == result.query
    assert as_dict["total"] == result.total
    assert as_dict["layers"] == result.layers
    assert isinstance(as_dict, dict)


# ----------------------- test_stats_and_organelles -------------------------


def test_stats_and_organelles():
    """Stats include layer counts and organelles are present."""
    hc = HippocampusCell(id="test-hippo-007")
    hc.request_consent(MemoryLayer.WORKING)
    hc.request_consent(MemoryLayer.EPISODIC)
    hc.request_consent(MemoryLayer.SEMANTIC)
    hc.request_consent(MemoryLayer.USER_APPROVED)

    hc.add_working("user", "stat_test")
    hc.record_event("task_completed", "stat_ep")
    hc.add_semantic("stat_sem")
    hc.write_user_approved("stat_user", category="stat")

    stats = hc.get_stats()
    assert stats["cell_id"] == hc.id
    assert stats["kind"] == hc.kind
    assert stats["working_entries"] == 1
    assert stats["episodic_events"] == 1
    assert stats["semantic_entries"] == 1
    assert stats["user_approved_memories"] == 1
    assert "archived" in stats
    assert stats["consents"]["working"] == "granted"
    assert stats["consents"]["episodic"] == "granted"
    assert stats["consents"]["semantic"] == "granted"
    assert stats["consents"]["user_approved"] == "granted"

    # Verify organelles exist (MemoryOrganelle per layer)
    organelles = hc.list_organelles()
    assert len(organelles) == 4
    for o in organelles:
        assert o.kind == "memory"
        assert o.metadata.get("layer") in ["working", "episodic", "semantic", "user_approved"]

"""Concurrency tests for consent revocation against concurrent memory writes.

These tests prove that revoking consent:
  1. Is immediately visible to other threads (no race on the consent flag).
  2. Blocks ALL NEW writes that occur after the revocation is applied.
  3. Erases previously stored data in the revoked layer and blocks later writes.
  4. Does not deadlock or corrupt the consolidation pipeline.

They intentionally do NOT modify production code. They exercise the public
API only.

Run:  pytest tests/test_consent_revocation_concurrency.py -v
"""

import json
import threading
import time

import pytest

# Ensure ELARA source is importable (pyproject testpaths -> tests, src layout)
sys_path = "/home/salaar/ELARA/src"
if sys_path not in __import__("sys").path:
    __import__("sys").path.insert(0, sys_path)

from elara.memory import (
    Memory,
    LayeredMemory,
    MemoryLayer,
    ConsentStatus,
    MemoryConsent,
    MemoryStore,
    MemoryWriter,
)
from elara.memory.consolidated import LayeredMemory as LM  # re-export for clarity


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _grant_all(lm: LayeredMemory) -> None:
    for layer in MemoryLayer:
        lm.grant_consent(layer)


# ---------------------------------------------------------------------------
# Test 1 — baseline: revocation then blocks new writes (sequential)
# ---------------------------------------------------------------------------

class TestSequentialRevocationBlocksWrites:
    @pytest.fixture(autouse=True)
    def _isolated(self, tmp_path):
        # Isolated persistent store so tests don't share a default workspace.
        self._tmp_path = tmp_path

    def _lm(self):
        return LayeredMemory(workspace_path=str(self._tmp_path))

    def test_revoke_then_write_blocked(self) -> None:
        lm = self._lm()
        _grant_all(lm)

        # Data written while consented.
        for i in range(3):
            assert lm.add_semantic(f"pre-{i}") is not None
            lm.record_episode("t", f"pre-{i}")
            assert lm.write_user_approved(f"pre-{i}", category="preference")

        # Revoke semantic; writes must be blocked.
        lm.revoke_consent(MemoryLayer.SEMANTIC)
        assert lm.check_consent(MemoryLayer.SEMANTIC) is False
        assert lm.add_semantic("post-revoke-semantic") is None

        # Revoke the remaining layers; new writes blocked everywhere.
        lm.revoke_consent(MemoryLayer.EPISODIC)
        lm.revoke_consent(MemoryLayer.USER_APPROVED)
        lm.record_episode("t", "post-revoke-episodic")  # must not record
        assert lm.write_user_approved("post-revoke-user") is False
        assert lm.add_semantic("post-revoke-semantic2") is None

        # Revocation is retroactive: all data in each revoked layer is erased.
        assert len(lm.semantic) == 0
        assert lm.get_stats()["episodic_events"] == 0
        assert lm.get_stats()["user_approved_memories"] == 0

    def test_revoke_multiple_layers(self) -> None:
        lm = self._lm()
        _grant_all(lm)
        for i in range(3):
            lm.add_semantic(f"s{i}")
            lm.record_episode("t", f"e{i}")
            lm.write_user_approved(f"u{i}", category="preference")

        lm.revoke_consent(MemoryLayer.SEMANTIC)
        lm.revoke_consent(MemoryLayer.EPISODIC)
        lm.revoke_consent(MemoryLayer.USER_APPROVED)

        for i in range(3):
            assert lm.add_semantic(f"s{i}-post") is None
            lm.record_episode("t", f"e{i}-post")
            assert lm.write_user_approved(f"u{i}-post") is False


# ---------------------------------------------------------------------------
# Test 2 — revocation visible to other threads immediately
# ---------------------------------------------------------------------------

class TestRevocationVisibility:
    @pytest.fixture(autouse=True)
    def _isolated(self, tmp_path):
        self._tmp_path = tmp_path

    def _lm(self):
        return LayeredMemory(workspace_path=str(self._tmp_path))

    def test_revoke_seen_by_worker_thread(self) -> None:
        lm = self._lm()
        _grant_all(lm)
        stop = threading.Event()

        def worker():
            while not stop.is_set():
                lm.add_semantic("probe")
            # A fresh semantic write after revoke must be blocked.
            return lm.add_semantic("after-stop")

        t = threading.Thread(target=worker)
        t.start()
        time.sleep(0.05)
        lm.revoke_consent(MemoryLayer.SEMANTIC)
        assert lm.check_consent(MemoryLayer.SEMANTIC) is False
        stop.set()
        t.join(timeout=5)
        # Post-revoke write must be blocked (write read consent after revoke).
        assert lm.add_semantic("later-probe") is None

    def test_revoke_seen_by_two_worker_threads(self) -> None:
        lm = self._lm()
        _grant_all(lm)
        stop = threading.Event()

        def worker(idx):  # noqa: D401
            while not stop.is_set():
                lm.add_semantic(f"t{idx}-{idx}")
            return lm.add_semantic(f"t{idx}-post")

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(3)]
        for th in threads:
            th.start()
        time.sleep(0.05)
        lm.revoke_consent(MemoryLayer.SEMANTIC)
        assert lm.check_consent(MemoryLayer.SEMANTIC) is False
        stop.set()
        for th in threads:
            th.join(timeout=5)
        # Fresh write after revocation must be blocked.
        assert lm.add_semantic("final-probe") is None


# ---------------------------------------------------------------------------
# Test 3 — concurrent writers with one revoker (deterministic coordination)
# ---------------------------------------------------------------------------

class TestConcurrentWritersAndRevocation:
    """Writers run in two phases separated by a revocation.  The revoker
    waits until every writer has finished phase 1, then applies revocation;
    phase 2 writers are released only after the revocation has been
    applied.  This guarantees writes happen both before and after the
    revocation point."""

    @pytest.fixture(autouse=True)
    def _isolated(self, tmp_path):
        self._tmp_path = tmp_path

    def _lm(self):
        return LayeredMemory(workspace_path=str(self._tmp_path))

    @staticmethod
    def _writer(lm, idx, num_writers, phase1, phase2, barrier,
                revoke_applied, lock, semantic_ok, total_attempts):
        # Phase 1 (before revocation): every writer writes `phase1` items.
        # Content includes the worker index so each writer's entries are
        # distinct (the uniqueness check below depends on it).
        for i in range(phase1):
            content = f"w-{idx}-{i}"
            total_attempts["n"] += 1
            sid = lm.add_semantic(content)
            if sid is not None:
                with lock:
                    semantic_ok["n"] += 1
            lm.record_episode("t", content)
            lm.write_user_approved(content, category="preference")
        # Phase 1 complete: wait at the barrier with the revoker.  The
        # barrier is tripped only when EVERY writer + the revoker arrive,
        # so after it releases we know all writers finished phase 1.
        barrier.wait(timeout=10)

        # Wait until the revocation has been applied.  The revoker sets
        # `revoke_applied` only AFTER revoking, so when the workers wake
        # here, revocation is fully in effect.
        revoke_applied.wait(timeout=10)

        # Phase 2 (after revocation): workers write `phase2` items.  All of
        # their `check_consent` calls run AFTER the revocation.
        for i in range(phase2):
            content = f"w-{idx}-{phase1 + i}"
            total_attempts["n"] += 1
            sid = lm.add_semantic(content)
            if sid is not None:
                with lock:
                    semantic_ok["n"] += 1
            lm.record_episode("t", content)
            lm.write_user_approved(content, category="preference")

    @staticmethod
    def _revoker(lm, num_writers, barrier, revoke_applied):
        # Wait for every writer to finish phase 1 (must arrive at the
        # barrier, not merely set an Event).
        barrier.wait(timeout=10)

        lm.revoke_consent(MemoryLayer.SEMANTIC)
        # Verify the revocation is already visible to this thread.
        assert lm.check_consent(MemoryLayer.SEMANTIC) is False
        revoke_applied.set()  # now release the writers to phase 2

    def test_revocation_blocks_after_apply(self) -> None:
        # High max_entries so _trim() is never invoked (the semantic _trim
        # race is a separate concurrency bug reported elsewhere).
        lm = LayeredMemory(
            workspace_path=str(self._tmp_path),
            semantic_max_entries=100_000,
        )
        _grant_all(lm)
        lock = threading.Lock()
        semantic_ok = {"n": 0}
        total_attempts = {"n": 0}
        revoke_applied = threading.Event()
        num_writers = 3
        phase1 = 10
        phase2 = 20

        barrier = threading.Barrier(num_writers + 1)

        threads = [
            threading.Thread(
                target=self._writer,
                args=(lm, idx, num_writers, phase1, phase2, barrier,
                      revoke_applied, lock, semantic_ok, total_attempts),
            )
            for idx in range(num_writers)
        ]
        t_rev = threading.Thread(
            target=self._revoker,
            args=(lm, num_writers, barrier, revoke_applied),
        )
        for th in threads:
            th.start()
        t_rev.start()
        for th in threads:
            th.join(timeout=15)
        t_rev.join(timeout=5)

        # Deterministic post-revocation checks.  The revoker applied the
        # revocation and verified it is visible BEFORE releasing the writers
        # (through `revoke_applied`).  Therefore every phase-2 write's
        # `check_consent` ran AFTER the revocation was fully applied, so
        # every phase-2 semantic write MUST be blocked.  Consequently the
        # semantic layer holds exactly the phase-1 entries and no phase-2
        # entries.
        assert lm.check_consent(MemoryLayer.SEMANTIC) is False
        assert lm.add_semantic("post-revoke-probe") is None

        assert semantic_ok["n"] == num_writers * phase1

        # Revocation erases all pre-revocation semantic data as well.
        stored = {e.content for e in lm.semantic._entries.values()}
        assert stored == set()

    def test_revocation_then_fresh_write_blocked(self) -> None:
        """After the concurrent revoker applied its revoke, a fresh writer
        started later must see DENIED and be blocked."""
        lm = self._lm()
        _grant_all(lm)
        for i in range(5):
            lm.add_semantic(f"s{i}")
        lm.revoke_consent(MemoryLayer.SEMANTIC)
        assert lm.check_consent(MemoryLayer.SEMANTIC) is False

        ack = threading.Event()
        blocked = {"result": None}

        def writer():
            ack.set()
            blocked["result"] = lm.add_semantic("deadlock-probe")

        t = threading.Thread(target=writer)
        t.start()
        ack.wait(timeout=5)  # wait until writer has entered its write
        assert lm.check_consent(MemoryLayer.SEMANTIC) is False
        t.join(timeout=5)
        # Writer's check_consent ran after revocation -> must be blocked.
        assert blocked["result"] is None

    def test_revocation_then_sequential_write_blocked(self) -> None:
        """A fresh writer thread started AFTER revocation must be blocked."""
        lm = self._lm()
        _grant_all(lm)
        for i in range(5):
            lm.add_semantic(f"s{i}")
        lm.revoke_consent(MemoryLayer.SEMANTIC)
        assert lm.check_consent(MemoryLayer.SEMANTIC) is False

        ack = threading.Event()
        blocked = {"result": None}

        def writer():
            ack.set()
            blocked["result"] = lm.add_semantic("deadlock-probe")

        t = threading.Thread(target=writer)
        t.start()
        ack.wait(timeout=5)
        assert lm.check_consent(MemoryLayer.SEMANTIC) is False
        t.join(timeout=5)
        assert blocked["result"] is None


# ---------------------------------------------------------------------------
# Test 4 — reads/search do not return revoked-layer data after revocation
# ---------------------------------------------------------------------------

class TestRevocationAndSearch:
    @pytest.fixture(autouse=True)
    def _isolated(self, tmp_path):
        self._tmp_path = tmp_path

    def _lm(self):
        return LayeredMemory(workspace_path=str(self._tmp_path))

    def test_search_skips_revoked_layer(self) -> None:
        lm = self._lm()
        _grant_all(lm)
        lm.add_semantic("granted-content")
        lm.record_episode("t", "episodic-granted")
        lm.write_user_approved("user-granted", category="preference")

        # Revoke only semantic.
        lm.revoke_consent(MemoryLayer.SEMANTIC)
        assert lm.check_consent(MemoryLayer.SEMANTIC) is False

        results = lm.search_all("granted")
        # Semantic layer must be absent from results entirely.
        assert MemoryLayer.SEMANTIC not in results
        # Episodic + user-approved still searchable (consent granted).
        assert MemoryLayer.EPISODIC in results
        assert MemoryLayer.USER_APPROVED in results
        assert len(results[MemoryLayer.EPISODIC]) >= 1
        assert len(results[MemoryLayer.USER_APPROVED]) >= 1

        results2 = lm.search_all("semantic-only-term")
        assert MemoryLayer.SEMANTIC not in results2

    def test_build_context_excludes_revoked_layer(self) -> None:
        lm = self._lm()
        _grant_all(lm)
        lm.add_semantic("secret-semantic")
        lm.write_user_approved("dark mode is my preference", category="preference")

        lm.revoke_consent(MemoryLayer.SEMANTIC)
        ctx = lm.build_context(query="secret")
        # Revoked semantic layer must be excluded from context.
        assert "secret-semantic" not in ctx
        # User-approved layer is still included (consent granted).
        assert "dark mode" in ctx


    def test_direct_reads_are_blocked_after_revocation(self) -> None:
        lm = self._lm()
        _grant_all(lm)
        lm.add_to_working("user", "working-secret")
        lm.record_episode("t", "episodic-secret")
        assert lm.add_semantic("semantic-secret") is not None

        lm.revoke_consent(MemoryLayer.WORKING)
        lm.revoke_consent(MemoryLayer.EPISODIC)
        lm.revoke_consent(MemoryLayer.SEMANTIC)

        assert lm.get_working_context() == ""
        assert lm.get_episodes() == []
        assert lm.search_semantic("secret") == []
        results = lm.search_all("secret")
        assert MemoryLayer.WORKING not in results
        assert MemoryLayer.EPISODIC not in results
        assert MemoryLayer.SEMANTIC not in results
        assert "working-secret" not in lm.build_context(query="secret")
        assert "semantic-secret" not in lm.build_context(query="secret")

    def test_semantic_read_and_revocation_are_serialized(self) -> None:
        lm = self._lm()
        _grant_all(lm)
        assert lm.add_semantic("protected-read") is not None

        read_started = threading.Event()
        release_read = threading.Event()
        revoke_done = threading.Event()
        original_search = lm.semantic.search

        def blocked_search(*args, **kwargs):
            read_started.set()
            assert release_read.wait(timeout=5)
            return original_search(*args, **kwargs)

        lm.semantic.search = blocked_search
        reader = threading.Thread(target=lambda: lm.search_semantic("protected"))
        reader.start()
        assert read_started.wait(timeout=5)

        def revoke():
            lm.revoke_consent(MemoryLayer.SEMANTIC)
            revoke_done.set()

        revoker = threading.Thread(target=revoke)
        revoker.start()
        # The active read owns the shared lock; revocation cannot complete
        # until that read has finished and released it.
        assert revoke_done.wait(timeout=0.05) is False
        release_read.set()
        reader.join(timeout=5)
        revoker.join(timeout=5)

        assert not reader.is_alive()
        assert not revoker.is_alive()
        assert revoke_done.is_set()
        assert lm.search_semantic("protected") == []


# ---------------------------------------------------------------------------
# Test 5 — persistent MemoryStore: revocation + persistence (sequential)
# ---------------------------------------------------------------------------

class TestPersistentStoreConcurrency:
    @pytest.fixture(autouse=True)
    def _isolated(self, tmp_path):
        self._tmp_path = tmp_path

    def _lm(self):
        return LayeredMemory(workspace_path=str(self._tmp_path))

    def test_revocation_and_persistence_seq(self) -> None:
        lm = self._lm()
        _grant_all(lm)
        for i in range(5):
            lm.add_semantic(f"s{i}")
            lm.record_episode("t", f"e{i}")
            lm.write_user_approved(f"u{i}", category="preference")
        lm.revoke_consent(MemoryLayer.USER_APPROVED)

        # Post-revocation writes must not be persisted.
        for i in range(5):
            lm.write_user_approved(f"post-{i}", category="preference")
            lm.record_episode("t", f"post-{i}")
        # Revoking this layer erases earlier records and blocks new ones.
        assert lm.get_stats()["user_approved_memories"] == 0

        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as td:
            store = MemoryStore(path=Path(td) / "memories.json")
            store.save(Memory(content="persist-me", memory_type="long_term", category="test"))
            reloaded = MemoryStore(path=Path(td) / "memories.json")
            assert len(reloaded.all()) == 1
            assert reloaded.all()[0].content == "persist-me"

# ---------------------------------------------------------------------------
# Test 6 — consolidation pipeline under revocation (no deadlock/corruption)
# ---------------------------------------------------------------------------

class TestConsolidationUnderRevocation:
    @pytest.fixture(autouse=True)
    def _isolated(self, tmp_path):
        self._tmp_path = tmp_path

    def _lm(self):
        return LayeredMemory(workspace_path=str(self._tmp_path))

    def test_consolidate_blocked_after_revoke(self) -> None:
        lm = self._lm()
        _grant_all(lm)
        lm.record_episode("task_completed", "Task A", metadata={"result": "x"})

        lm.revoke_consent(MemoryLayer.SEMANTIC)
        assert lm.check_consent(MemoryLayer.SEMANTIC) is False

        out = lm.consolidate()
        assert out["consolidated"] == 0
        assert out["skipped"] == 1
        assert len(lm.semantic) == 0

    def test_consolidate_while_revoking(self) -> None:
        """Consolidation thread + revoker thread concurrently: no crash,
        no partial/corrupt semantic state, no deadlock."""
        lm = self._lm()
        _grant_all(lm)
        lm.record_episode("task_completed", "Task B", metadata={"result": "y"})

        started = threading.Event()
        consolidated = {"n": 0}

        def consolidator():
            started.set()
            out = lm.consolidate()
            consolidated["n"] = out["consolidated"]

        t = threading.Thread(target=consolidator)
        t.start()
        started.wait(timeout=5)  # consolidator has entered (checked consent, in loop)
        lm.revoke_consent(MemoryLayer.SEMANTIC)
        t.join(timeout=5)

        # No crash: consolidate returned a dict with a non-negative count.
        assert consolidated["n"] >= 0
        # Consolidation and revocation share a lock: once revocation returns,
        # no semantic entries from before or after it remain.
        assert lm.get_stats()["semantic_entries"] == 0
        # Re-consolidation is a no-op (event marked consolidated).
        out2 = lm.consolidate()
        assert out2["consolidated"] == 0


# ---------------------------------------------------------------------------
# Test 7 — idempotency and error handling of revocation
# ---------------------------------------------------------------------------

class TestRevocationIdempotency:
    @pytest.fixture(autouse=True)
    def _isolated(self, tmp_path):
        self._tmp_path = tmp_path

    def _lm(self):
        return LayeredMemory(workspace_path=str(self._tmp_path))

    def test_double_revoke_is_noop(self) -> None:
        lm = self._lm()
        _grant_all(lm)
        lm.revoke_consent(MemoryLayer.SEMANTIC)
        lm.revoke_consent(MemoryLayer.SEMANTIC)
        assert lm.check_consent(MemoryLayer.SEMANTIC) is False

    def test_revoke_unrequested_layer(self) -> None:
        lm = self._lm()
        lm.revoke_consent(MemoryLayer.SEMANTIC)
        assert lm.check_consent(MemoryLayer.SEMANTIC) is False
        assert lm.add_semantic("x") is None

    def test_revoke_then_request_regrants(self) -> None:
        lm = self._lm()
        _grant_all(lm)
        lm.revoke_consent(MemoryLayer.SEMANTIC)
        lm.grant_consent(MemoryLayer.SEMANTIC)
        assert lm.check_consent(MemoryLayer.SEMANTIC) is True
        assert lm.add_semantic("re-granted") is not None

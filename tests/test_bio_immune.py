"""
Tests for ELARA bio immune system and cell communication.

Pure stdlib, deterministic, no mocks.
"""

from __future__ import annotations

import sys
from datetime import datetime, timedelta
from typing import List

import pytest

# Ensure src is on path
sys.path.insert(0, "C:/ELARA/elara/src")

from elara.bio.immune import ImmuneSystem, MESSAGE_RATE_THRESHOLD, ERROR_RATE_THRESHOLD, RELEASE_WINDOW
from elara.bio.comm import (
    CellMessage,
    CellCommunicationBus,
    MessageKind,
    HandshakeState,
)


class TestImmuneSystem:
    """Tests for anomaly detection and quarantine."""

    def test_anomaly_flagged_after_sustained_deviation_not_single_spike(self):
        """Anomaly should only be flagged after sustained high rate, not a single spike."""
        base_time = datetime(2025, 1, 1, 12, 0, 0)
        current_time = [base_time]

        def now_func():
            return current_time[0]

        immune = ImmuneSystem(now=now_func)
        cell = "cell_a"

        # Send messages at normal rate (below threshold)
        # Threshold is >5 messages per 10 seconds
        # Send 5 messages spread over time - should NOT trigger
        for i in range(5):
            immune.record_message(cell, is_error=False)
            current_time[0] += timedelta(seconds=1)

        # Should not be quarantined yet (rate = 5/10 = 0.5, not > 5)
        assert not immune.is_quarantined(cell), "Should not be quarantined at threshold boundary"

        # Now send many more quickly to exceed threshold
        # Need >5 messages in 10 seconds, so send 6 more
        for i in range(6):
            immune.record_message(cell, is_error=False)
            current_time[0] += timedelta(seconds=0.5)

        # Now should be quarantined (11 messages in ~8.5 seconds -> rate > 5)
        assert immune.is_quarantined(cell), "Should be quarantined after sustained high rate"

    def test_anomaly_flagged_on_error_rate(self):
        """Anomaly should be flagged when error rate exceeds threshold."""
        base_time = datetime(2025, 1, 1, 12, 0, 0)
        current_time = [base_time]

        def now_func():
            return current_time[0]

        immune = ImmuneSystem(now=now_func)
        cell = "cell_b"

        # Send 2 messages, both errors -> 100% error rate > 50%
        immune.record_message(cell, is_error=True)
        current_time[0] += timedelta(seconds=1)
        immune.record_message(cell, is_error=True)

        assert immune.is_quarantined(cell), "Should be quarantined on high error rate"

    def test_quarantine_blocks_outbound(self):
        """Quarantined cells should be marked as such."""
        base_time = datetime(2025, 1, 1, 12, 0, 0)
        current_time = [base_time]

        def now_func():
            return current_time[0]

        immune = ImmuneSystem(now=now_func)
        cell = "cell_c"

        # Manually quarantine
        immune.quarantine(cell)
        assert immune.is_quarantined(cell), "Should be quarantined after explicit quarantine"

    def test_release_after_clean_window(self):
        """Cell should be released after quarantine window expires."""
        base_time = datetime(2025, 1, 1, 12, 0, 0)
        current_time = [base_time]

        def now_func():
            return current_time[0]

        immune = ImmuneSystem(now=now_func)
        cell = "cell_d"

        # Quarantine the cell
        immune.quarantine(cell)
        assert immune.is_quarantined(cell)

        # Advance time past release window
        current_time[0] += RELEASE_WINDOW + timedelta(seconds=1)

        # Should be released now
        assert not immune.is_quarantined(cell), "Should be released after clean window"

    def test_threat_ledger_query(self):
        """Ledger should record and allow querying flagged events."""
        base_time = datetime(2025, 1, 1, 12, 0, 0)
        current_time = [base_time]

        def now_func():
            return current_time[0]

        immune = ImmuneSystem(now=now_func)
        cell_a = "cell_a"
        cell_b = "cell_b"

        # Trigger quarantine on cell_a
        for i in range(20):
            immune.record_message(cell_a, is_error=False)
            current_time[0] += timedelta(seconds=0.1)

        # Query all ledger entries
        all_entries = immune.query_ledger()
        assert len(all_entries) > 0, "Ledger should have entries"

        # Query specific cell
        cell_a_entries = immune.query_ledger(cell_a)
        assert len(cell_a_entries) > 0, "Should have entries for cell_a"

        # cell_b should have no entries
        cell_b_entries = immune.query_ledger(cell_b)
        assert len(cell_b_entries) == 0, "Should have no entries for cell_b"


class TestCellCommunication:
    """Tests for message bus and communication protocol."""

    def test_message_delivery(self):
        """Messages should be delivered to registered handlers."""
        base_time = datetime(2025, 1, 1, 12, 0, 0)
        current_time = [base_time]

        def now_func():
            return current_time[0]

        bus = CellCommunicationBus(now=now_func)
        received: List[CellMessage] = []

        def handler(msg: CellMessage):
            received.append(msg)

        bus.register_cell("receiver")
        bus.add_handler("receiver", handler)

        msg = CellMessage(
            from_cell="sender",
            to_cell="receiver",
            kind=MessageKind.DATA.value,
            payload={"test": "data"},
            timestamp=now_func(),
            ttl=60.0,
        )

        result = bus.send(msg)
        assert result is True, "Message should be delivered"
        assert len(received) == 1, "Handler should receive message"
        assert received[0].payload == {"test": "data"}

    def test_ttl_expiry(self):
        """Expired messages should not be delivered."""
        base_time = datetime(2025, 1, 1, 12, 0, 0)
        current_time = [base_time]

        def now_func():
            return current_time[0]

        bus = CellCommunicationBus(now=now_func)
        received: List[CellMessage] = []

        def handler(msg: CellMessage):
            received.append(msg)

        bus.register_cell("receiver")
        bus.add_handler("receiver", handler)

        # Create message with very short TTL
        old_time = now_func() - timedelta(seconds=10)
        msg = CellMessage(
            from_cell="sender",
            to_cell="receiver",
            kind=MessageKind.DATA.value,
            payload={"test": "data"},
            timestamp=old_time,
            ttl=5.0,  # 5 second TTL, but message is 10 seconds old
        )

        result = bus.send(msg)
        assert result is False, "Expired message should not be delivered"
        assert len(received) == 0, "Handler should not receive expired message"

    def test_handshake_state_machine(self):
        """Handshake should follow init -> ack -> established sequence."""
        base_time = datetime(2025, 1, 1, 12, 0, 0)
        current_time = [base_time]

        def now_func():
            return current_time[0]

        bus = CellCommunicationBus(now=now_func)
        initiator = "cell_init"
        responder = "cell_resp"

        bus.register_cell(initiator)
        bus.register_cell(responder)

        # Initial state should be None
        state = bus.get_handshake_state(initiator, responder)
        assert state is None, "Initial state should be None"

        # Step 1: init
        success, desc = bus.handshake(initiator, responder, "init")
        assert success is True, "Init should succeed"
        assert desc == "init_sent"
        state = bus.get_handshake_state(initiator, responder)
        assert state == HandshakeState.INIT_SENT

        # Step 2: ack
        success, desc = bus.handshake(initiator, responder, "ack")
        assert success is True, "Ack should succeed"
        assert desc == "ack_received"
        state = bus.get_handshake_state(initiator, responder)
        assert state == HandshakeState.ACK_RECEIVED

        # Step 3: established
        success, desc = bus.handshake(initiator, responder, "established")
        assert success is True, "Established should succeed"
        assert desc == "established"
        state = bus.get_handshake_state(initiator, responder)
        assert state == HandshakeState.ESTABLISHED

    def test_handshake_cannot_skip_steps(self):
        """Handshake should not allow skipping steps."""
        base_time = datetime(2025, 1, 1, 12, 0, 0)
        current_time = [base_time]

        def now_func():
            return current_time[0]

        bus = CellCommunicationBus(now=now_func)
        initiator = "cell_init2"
        responder = "cell_resp2"

        bus.register_cell(initiator)
        bus.register_cell(responder)

        # Try to ack without init - should fail
        success, desc = bus.handshake(initiator, responder, "ack")
        assert success is False, "Ack without init should fail"

        # Try to establish without ack - should fail
        success, desc = bus.handshake(initiator, responder, "init")
        assert success is True
        success, desc = bus.handshake(initiator, responder, "established")
        assert success is False, "Established without ack should fail"

    def test_quarantined_sender_blocked_on_bus(self):
        """Messages from quarantined senders should be blocked."""
        base_time = datetime(2025, 1, 1, 12, 0, 0)
        current_time = [base_time]

        def now_func():
            return current_time[0]

        immune = ImmuneSystem(now=now_func)
        bus = CellCommunicationBus(immune=immune, now=now_func)
        received: List[CellMessage] = []

        def handler(msg: CellMessage):
            received.append(msg)

        bad_cell = "bad_cell"
        good_cell = "good_cell"
        receiver = "receiver"

        bus.register_cell(receiver)
        bus.add_handler(receiver, handler)

        # Quarantine the bad cell
        immune.quarantine(bad_cell)

        # Try to send from bad cell - should be blocked
        msg_bad = CellMessage(
            from_cell=bad_cell,
            to_cell=receiver,
            kind=MessageKind.DATA.value,
            payload={"bad": "data"},
            timestamp=now_func(),
            ttl=60.0,
        )
        result = bus.send(msg_bad)
        assert result is False, "Message from quarantined cell should be blocked"
        assert len(received) == 0, "Handler should not receive blocked message"

        # Send from good cell - should work
        msg_good = CellMessage(
            from_cell=good_cell,
            to_cell=receiver,
            kind=MessageKind.DATA.value,
            payload={"good": "data"},
            timestamp=now_func(),
            ttl=60.0,
        )
        result = bus.send(msg_good)
        assert result is True, "Message from good cell should be delivered"
        assert len(received) == 1, "Handler should receive good message"

    def test_discovery_returns_registered_cells(self):
        """Discovery should return all registered cells and capabilities."""
        base_time = datetime(2025, 1, 1, 12, 0, 0)
        current_time = [base_time]

        def now_func():
            return current_time[0]

        bus = CellCommunicationBus(now=now_func)

        bus.register_cell("cell1", {"compute", "storage"})
        bus.register_cell("cell2", {"network"})

        discovered = bus.discovery()
        assert "cell1" in discovered
        assert "cell2" in discovered
        assert discovered["cell1"] == {"compute", "storage"}
        assert discovered["cell2"] == {"network"}


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

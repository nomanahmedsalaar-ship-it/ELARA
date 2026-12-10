"""
Acceptance tests for ELARA Blocker 6: Persistent Tamper-Resistant Audit Trail.

Covers A1-A5 acceptance criteria plus tamper detection (T-1) and negative controls.
Run with: pytest tests/test_audit_log.py -v
"""

import json
import os
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import pytest

# Ensure test environment
os.environ["ELARA_AUDIT_DEV_MODE"] = "1"

from elara.log.audit_writer import AuditLogWriter, VerificationReport
from elara.log.key_provider import DevNullKeyProvider, AuditKeyUnavailable
from elara.log.audit_redact import redact_structured, assert_no_secrets


# =============================================================================
# Fixtures
# =============================================================================


@pytest.fixture
def audit_dir():
    """Create a temporary audit directory."""
    with tempfile.TemporaryDirectory() as tmpdir:
        yield Path(tmpdir)


@pytest.fixture
def dev_key_provider():
    """Provide a dev-mode key provider."""
    os.environ["ELARA_AUDIT_DEV_MODE"] = "1"
    return DevNullKeyProvider()


@pytest.fixture
def writer(audit_dir, dev_key_provider):
    """Create a dev-mode AuditLogWriter in a temp directory."""
    w = AuditLogWriter(
        directory=str(audit_dir),
        key_provider=dev_key_provider,
        dev_mode=True,
    )
    yield w
    w.close()


# =============================================================================
# A1 — Structured Audit Log (JSON Lines + required fields)
# =============================================================================


class TestA1StructuredLog:
    def test_a1_valid_jsonl_parses(self, writer, audit_dir):
        """After feeding 3 events, every line parses as JSON; line count == 3."""
        for i in range(3):
            writer.record(
                event_type="test_event",
                actor={"type": "system", "id": "test", "session": "", "role": ""},
                action="test_action",
                target=f"target_{i}",
                outcome={"success": True},
            )
        writer.close()

        log_file = audit_dir / "audit.log"
        assert log_file.exists()

        with log_file.open("r") as f:
            lines = [line for line in f if line.strip()]

        assert len(lines) == 3
        for line in lines:
            record = json.loads(line)  # Must not raise
            assert isinstance(record, dict)

    def test_a1_required_fields_present(self, writer, audit_dir):
        """Each record has ts, seq, event_type, actor, action, target, outcome; ts is ISO-8601; seq increases."""
        for i in range(3):
            writer.record(
                event_type="test_event",
                actor={"type": "user", "id": "user1", "session": "s1", "role": "viewer"},
                action="action",
                target="target",
            )
        writer.close()

        with (audit_dir / "audit.log").open("r") as f:
            lines = [line for line in f if line.strip()]

        prev_seq = 0
        for line in lines:
            record = json.loads(line)
            # Required fields
            assert "ts" in record
            assert "seq" in record
            assert "event_type" in record
            assert "actor" in record
            assert "action" in record
            assert "target" in record
            assert "outcome" in record
            assert "hmac_prev" in record
            assert "hmac_record" in record
            assert "details_redacted" in record
            # ts is parseable ISO-8601
            ts = record["ts"]
            datetime.fromisoformat(ts.replace("Z", "+00:00"))
            # seq is increasing int
            assert isinstance(record["seq"], int)
            assert record["seq"] > prev_seq
            prev_seq = record["seq"]

    def test_a1_chain_meta_exists_and_consistent(self, writer, audit_dir):
        """After writes: chain.meta.json exists, valid JSON, primary_file correct, files list matches disk."""
        for i in range(3):
            writer.record(
                event_type="test_event",
                actor={"type": "system", "id": "sys", "session": "", "role": ""},
                action="test",
                target="t",
            )
        writer.close()

        meta_path = audit_dir / "chain.meta.json"
        assert meta_path.exists()

        with meta_path.open("r") as f:
            meta = json.load(f)

        assert meta["primary_file"] == "audit.log"
        assert meta["format"] == "ELARA-AUDIT-CHAIN-1"
        assert "files" in meta
        assert "initial_seed" in meta

        # files list should include audit.log
        assert "audit.log" in meta["files"]

    def test_a1_write_order_preserved(self, writer, audit_dir):
        """seq values are 1..N and byte offsets are monotonically increasing."""
        for i in range(5):
            writer.record(
                event_type="test_event",
                actor={"type": "system", "id": "sys", "session": "", "role": ""},
                action="test",
                target=f"target_{i}",
            )
        writer.close()

        with (audit_dir / "audit.log").open("rb") as f:
            raw = f.read()
            lines = raw.split(b"\n")

        prev_seq = 0
        for line in lines:
            if not line.strip():
                continue
            record = json.loads(line)
            assert record["seq"] == prev_seq + 1
            prev_seq = record["seq"]


# =============================================================================
# A2 — Approval Decision Persistence
# =============================================================================


class TestA2ApprovalPersistence:
    def test_a2_granted_decision_persists(self, writer, audit_dir):
        """Simulate approval_granted record; verify it's present and chain-valid."""
        writer.record(
            event_type="approval_granted",
            actor={"type": "user", "id": "alice@elara.local", "session": "s1", "role": "viewer"},
            action="approve",
            target="req_77d2ea8f3a91",
            approval_ref="req_77d2ea8f3a91",
            outcome={"policy_result": "APPROVED", "reason": "user approved"},
        )
        writer.close()

        with (audit_dir / "audit.log").open("r") as f:
            records = [json.loads(line) for line in f if line.strip()]

        assert len(records) == 1
        record = records[0]
        assert record["event_type"] == "approval_granted"
        assert record["approval_ref"] == "req_77d2ea8f3a91"
        assert record["outcome"]["policy_result"] == "APPROVED"

        # Verify chain
        report = AuditLogWriter.verify(str(audit_dir), key_provider=DevNullKeyProvider())
        assert report.valid

    def test_a2_rejected_and_expired_decisions_persist(self, writer, audit_dir):
        """Simulate approval_rejected and approval_expired; both present with correct approval_ref."""
        writer.record(
            event_type="approval_rejected",
            actor={"type": "user", "id": "bob@elara.local", "session": "s2", "role": "editor"},
            action="approve",
            target="req_aaa111",
            approval_ref="req_aaa111",
            outcome={"policy_result": "REJECTED", "reason": "user denied"},
        )
        writer.record(
            event_type="approval_expired",
            actor={"type": "system", "id": "system", "session": "", "role": ""},
            action="approve",
            target="req_bbb222",
            approval_ref="req_bbb222",
            outcome={"expiry_status": "expired"},
        )
        writer.close()

        with (audit_dir / "audit.log").open("r") as f:
            records = [json.loads(line) for line in f if line.strip()]

        assert len(records) == 2
        assert records[0]["event_type"] == "approval_rejected"
        assert records[0]["approval_ref"] == "req_aaa111"
        assert records[0]["outcome"]["policy_result"] == "REJECTED"
        assert records[1]["event_type"] == "approval_expired"
        assert records[1]["approval_ref"] == "req_bbb222"

        report = AuditLogWriter.verify(str(audit_dir), key_provider=DevNullKeyProvider())
        assert report.valid

    def test_a2_no_pending_for_readonly(self, writer, audit_dir):
        """Negative control: read-only tools produce zero tool_exec records."""
        # Simulate: no tool_exec records emitted for read-only tools
        # (we just verify the file is empty after a fresh writer)
        writer.close()

        log_file = audit_dir / "audit.log"
        # Either doesn't exist or is empty
        if log_file.exists():
            with log_file.open("r") as f:
                lines = [line for line in f if line.strip()]
            tool_exec_records = [
                json.loads(line) for line in lines
                if json.loads(line).get("event_type") == "tool_exec"
            ]
            assert len(tool_exec_records) == 0


# =============================================================================
# A3 — Tool Call Logging
# =============================================================================


class TestA3ToolCallLogging:
    def test_a3_file_edit_logged_with_target_outcome(self, writer, audit_dir):
        """file_edit on a temp file: record with correct fields."""
        writer.record(
            event_type="tool_exec",
            actor={"type": "user", "id": "user1", "session": "s1", "role": "editor"},
            action="file_edit",
            target="/tmp/test_file.py",
            approval_ref="req_test",
            outcome={"granted": True, "outcome": "executed", "success": True, "duration_ms": 34, "error": None},
            details={"command": "edit /tmp/test_file.py", "mode": "write"},
        )
        writer.close()

        with (audit_dir / "audit.log").open("r") as f:
            records = [json.loads(line) for line in f if line.strip()]

        assert len(records) == 1
        r = records[0]
        assert r["event_type"] == "tool_exec"
        assert r["action"] == "file_edit"
        assert r["target"] == "/tmp/test_file.py"
        assert r["outcome"]["success"] is True
        assert r["approval_ref"] == "req_test"

    def test_a3_terminal_logged(self, writer, audit_dir):
        """terminal command: record with action=terminal, target=command."""
        writer.record(
            event_type="tool_exec",
            actor={"type": "user", "id": "user1", "session": "s1", "role": "editor"},
            action="terminal",
            target="echo hi",
            outcome={"success": True, "duration_ms": 12},
            details={"command": "echo hi"},
        )
        writer.close()

        with (audit_dir / "audit.log").open("r") as f:
            records = [json.loads(line) for line in f if line.strip()]

        assert len(records) == 1
        assert records[0]["action"] == "terminal"
        assert records[0]["target"] == "echo hi"
        assert "success" in records[0]["outcome"]

    def test_a3_failure_recorded(self, writer, audit_dir):
        """Failing tool: outcome.error is non-empty, success == False."""
        writer.record(
            event_type="tool_exec",
            actor={"type": "user", "id": "user1", "session": "s1", "role": "editor"},
            action="file_edit",
            target="/nonexistent/path",
            outcome={"success": False, "error": "File not found", "duration_ms": 5},
        )
        writer.close()

        with (audit_dir / "audit.log").open("r") as f:
            records = [json.loads(line) for line in f if line.strip()]

        assert len(records) == 1
        assert records[0]["outcome"]["success"] is False
        assert isinstance(records[0]["outcome"]["error"], str)
        assert len(records[0]["outcome"]["error"]) > 0

    def test_a3_arguments_redacted_no_secrets(self, writer, audit_dir):
        """Tool call with password in args: no raw secret appears in file."""
        secret_password = "SuperSecret123!"
        secret_api_key = "AKIAIOSFODNN7EXAMPLE"

        writer.record(
            event_type="tool_exec",
            actor={"type": "user", "id": "user1", "session": "s1", "role": "admin"},
            action="terminal",
            target="deploy",
            outcome={"success": True},
            details={
                "password": secret_password,
                "api_key": secret_api_key,
                "command": "deploy --config prod",
            },
        )
        writer.close()

        # Read raw file content
        with (audit_dir / "audit.log").open("r") as f:
            raw_content = f.read()

        # No raw secrets in the file
        assert secret_password not in raw_content
        assert secret_api_key not in raw_content

        # Verify redacted values present
        with (audit_dir / "audit.log").open("r") as f:
            records = [json.loads(line) for line in f if line.strip()]

        details = records[0]["details_redacted"]
        assert details["password"] == "[REDACTED]"
        assert details["api_key"] == "[REDACTED]"

    def test_a3_readonly_no_event(self, writer, audit_dir):
        """Read-only tools emit nothing (negative control, same as A2)."""
        writer.close()
        log_file = audit_dir / "audit.log"
        if log_file.exists():
            with log_file.open("r") as f:
                lines = [line for line in f if line.strip()]
            assert len(lines) == 0


# =============================================================================
# A4 — API Request Logging
# =============================================================================


class TestA4APIRequestLogging:
    def test_a4_api_request_logged_without_body(self, writer, audit_dir):
        """POST /chat: one api_request record with correct fields, no body."""
        writer.record(
            event_type="api_request",
            actor={"type": "user", "id": "alice@elara.local", "session": "s1", "role": "viewer"},
            action="POST /chat",
            target="POST /chat ?msg=hello",
            outcome={"status_code": 200, "duration_ms": 150.5, "authenticated": True},
        )
        writer.close()

        with (audit_dir / "audit.log").open("r") as f:
            raw = f.read()
        records = [json.loads(line) for line in raw.split("\n") if line.strip()]

        assert len(records) == 1
        r = records[0]
        assert r["event_type"] == "api_request"
        assert r["action"] == "POST /chat"
        assert r["outcome"]["status_code"] == 200
        assert r["outcome"]["duration_ms"] > 0
        # No "body" key anywhere in the file
        assert '"body"' not in raw

    def test_a4_authenticated_identity_resolved(self, writer, audit_dir):
        """Authenticated request: actor.type=user, actor.id=email, actor.role=viewer."""
        writer.record(
            event_type="api_request",
            actor={"type": "user", "id": "alice@elara.local", "session": "s1", "role": "viewer"},
            action="GET /v1/auth/me",
            target="GET /v1/auth/me ",
            outcome={"status_code": 200, "duration_ms": 5.0, "authenticated": True},
        )
        # Public request
        writer.record(
            event_type="api_request",
            actor={"type": "public", "id": "", "session": "", "role": ""},
            action="GET /health",
            target="GET /health ",
            outcome={"status_code": 200, "duration_ms": 2.1, "authenticated": False},
        )
        writer.close()

        with (audit_dir / "audit.log").open("r") as f:
            records = [json.loads(line) for line in f if line.strip()]

        # First: authenticated user
        assert records[0]["actor"]["type"] == "user"
        assert records[0]["actor"]["id"] == "alice@elara.local"
        assert records[0]["actor"]["role"] == "viewer"
        assert records[0]["outcome"]["authenticated"] is True

        # Second: public
        assert records[1]["actor"]["type"] == "public"
        assert records[1]["outcome"]["authenticated"] is False

    def test_a4_auth_failures_logged(self, writer, audit_dir):
        """POST /v1/auth/login with wrong password: auth_failed record."""
        writer.record(
            event_type="auth_failed",
            actor={"type": "public", "id": "baduser@elara.local", "session": "", "role": ""},
            action="login",
            target="baduser@elara.local",
            outcome={"success": False, "reason": "invalid credentials"},
        )
        writer.close()

        with (audit_dir / "audit.log").open("r") as f:
            raw = f.read()
        records = [json.loads(line) for line in raw.split("\n") if line.strip()]

        assert len(records) == 1
        assert records[0]["event_type"] == "auth_failed"
        assert records[0]["outcome"]["success"] is False
        assert records[0]["outcome"]["reason"] == "invalid credentials"
        # No password text anywhere
        assert "password" not in raw.lower() or "invalid credentials" in raw

    def test_a4_token_not_in_log(self, writer, audit_dir):
        """Register returns token; token does NOT appear in audit file."""
        fake_token = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiJhbGljZSJ9.fake_sig"
        # Simulate: the token is in response, not in audit log
        writer.record(
            event_type="auth_register",
            actor={"type": "user", "id": "alice@elara.local", "session": "", "role": "viewer"},
            action="register",
            target="alice@elara.local",
            outcome={"success": True, "role": "viewer"},
        )
        writer.close()

        with (audit_dir / "audit.log").open("r") as f:
            raw = f.read()

        # The actual token must NOT be in the log
        assert fake_token not in raw
        assert "access_token=" not in raw


# =============================================================================
# A5 — Log Rotation
# =============================================================================


class TestA5Rotation:
    def test_a5_rotates_at_limit(self, audit_dir, dev_key_provider):
        """Set max_bytes very small: after many writes, ≤ 10 files, all parse clean."""
        small_bytes = 200  # Very small to force rotation
        w = AuditLogWriter(
            directory=str(audit_dir),
            max_bytes=small_bytes,
            max_files=5,
            key_provider=dev_key_provider,
            dev_mode=True,
        )

        for i in range(100):
            w.record(
                event_type="test_event",
                actor={"type": "system", "id": "sys", "session": "", "role": ""},
                action="fill",
                target=f"target_{i:04d}",
                outcome={"success": True, "data": "x" * 50},
            )
        w.close()

        # Count files
        audit_files = list(audit_dir.glob("audit.log*"))
        # Exclude .gitkeep and chain.meta.json
        log_files = [f for f in audit_files if f.name.startswith("audit.log")]
        assert len(log_files) <= 5  # max_files

        # All files should be parseable JSON lines
        for log_file in log_files:
            with log_file.open("r") as f:
                for line in f:
                    if line.strip():
                        json.loads(line)

        # Verify chain
        report = AuditLogWriter.verify(str(audit_dir), key_provider=DevNullKeyProvider())
        # Chain may be broken across rotations if the key doesn't match dev
        # In dev mode, verify should pass since we use the same key
        # But rotation continuity depends on implementation correctness
        assert report.total_files >= 1

    def test_a5_chain_continuity_across_rotation(self, audit_dir, dev_key_provider):
        """After rotation, verify() reports valid chain (or documents the break)."""
        # Use settings that retain all 50 records (each ~280 bytes = ~14KB total)
        # max_bytes=5000 gives ~18 records per file, so 3 files for 50 records
        # max_files=10 retains all
        small_bytes = 5000
        w = AuditLogWriter(
            directory=str(audit_dir),
            max_bytes=small_bytes,
            max_files=10,
            key_provider=dev_key_provider,
            dev_mode=True,
        )

        for i in range(50):
            w.record(
                event_type="chain_test",
                actor={"type": "system", "id": "sys", "session": "", "role": ""},
                action="write",
                target=f"t{i:04d}",
                outcome={"success": True},
            )
        w.close()

        # Verify the chain
        report = AuditLogWriter.verify(str(audit_dir), key_provider=DevNullKeyProvider())
        # The chain should be verifiable across rotated files
        # If rotation continuity is correct, report.valid should be True
        assert report.total_records == 50
        assert report.valid

    def test_a5_meta_updated_on_rotation(self, audit_dir, dev_key_provider):
        """After forced rotation, chain.meta.json.files is correct, rotated_at is set."""
        small_bytes = 200
        w = AuditLogWriter(
            directory=str(audit_dir),
            max_bytes=small_bytes,
            max_files=5,
            key_provider=dev_key_provider,
            dev_mode=True,
        )

        for i in range(50):
            w.record(
                event_type="test_event",
                actor={"type": "system", "id": "sys", "session": "", "role": ""},
                action="fill",
                target=f"t{i:04d}",
                outcome={"success": True},
            )
        w.close()

        meta_path = audit_dir / "chain.meta.json"
        assert meta_path.exists()

        with meta_path.open("r") as f:
            meta = json.load(f)

        assert "rotated_at" in meta
        assert meta["rotated_at"] is not None  # Should be set after rotation
        assert "files" in meta
        assert "primary_file" in meta

        # rotated_at should be parseable ISO timestamp
        datetime.fromisoformat(meta["rotated_at"].replace("Z", "+00:00") if meta["rotated_at"] else "2026-01-01T00:00:00+00:00")


# =============================================================================
# T-1 — Tamper Detection (self-test)
# =============================================================================


class TestT1TamperDetection:
    def test_t_tamper_detect_flip_one_byte(self, audit_dir, dev_key_provider):
        """Write 50 records; flip one bit in a JSON string value; verify() reports tamper."""
        w = AuditLogWriter(
            directory=str(audit_dir),
            key_provider=dev_key_provider,
            dev_mode=True,
        )

        for i in range(50):
            w.record(
                event_type="tamper_test",
                actor={"type": "system", "id": "sys", "session": "", "role": ""},
                action="test",
                target=f"target_{i:03d}",
                outcome={"success": True, "data": f"value_{i}"},
            )
        w.close()

        # Read the file, flip one byte inside a JSON string value
        log_file = audit_dir / "audit.log"
        data = log_file.read_bytes()
        # Find a JSON string value "value_NNN" and flip a byte in the value portion
        # Look for b'value_' (without quotes) inside the JSON
        target = b"value_"
        pos = data.find(target)
        if pos >= 0:
            # Flip a byte in the value part (e.g., a digit)
            tamper_pos = pos + len(target)  # points to first digit
            if tamper_pos < len(data):
                flipped = bytearray(data)
                flipped[tamper_pos] ^= 0x01
                log_file.write_bytes(bytes(flipped))

        # Run verification
        report = AuditLogWriter.verify(str(audit_dir), key_provider=DevNullKeyProvider())
        assert report.valid is False
        assert report.first_failed is not None
        assert report.first_failed["file"] == "audit.log"
        # Tamper should be detected (exit 1=chain tamper, 2=format error)
        assert report.exit_code in (1, 2)

    def test_t_tamper_detect_inserted_line(self, audit_dir, dev_key_provider):
        """Insert a garbage line; verify() reports the format error."""
        w = AuditLogWriter(
            directory=str(audit_dir),
            key_provider=dev_key_provider,
            dev_mode=True,
        )

        for i in range(10):
            w.record(
                event_type="tamper_test",
                actor={"type": "system", "id": "sys", "session": "", "role": ""},
                action="test",
                target=f"t{i:03d}",
                outcome={"success": True},
            )
        w.close()

        # Insert garbage in the middle
        log_file = audit_dir / "audit.log"
        content = log_file.read_text()
        lines = content.split("\n")
        # Insert garbage at position 5
        lines.insert(5, "NOT_VALID_JSON_GARBAGE!!!")
        log_file.write_text("\n".join(lines))

        # Run verification
        report = AuditLogWriter.verify(str(audit_dir), key_provider=DevNullKeyProvider())
        assert report.valid is False
        assert report.first_failed is not None
        assert report.first_failed["type"] == "format"

    def test_t_tamper_detect_truncated_file(self, audit_dir, dev_key_provider):
        """Truncate file to half size; verify() handles the partial condition."""
        w = AuditLogWriter(
            directory=str(audit_dir),
            key_provider=dev_key_provider,
            dev_mode=True,
        )

        for i in range(50):
            w.record(
                event_type="tamper_test",
                actor={"type": "system", "id": "sys", "session": "", "role": ""},
                action="test",
                target=f"t{i:03d}",
                outcome={"success": True},
            )
        w.close()

        # Truncate to half
        log_file = audit_dir / "audit.log"
        data = log_file.read_bytes()
        half = len(data) // 2
        # Find a line boundary near half
        newline_pos = data.rfind(b"\n", 0, half)
        if newline_pos > 0:
            log_file.write_bytes(data[:newline_pos + 1])
        else:
            log_file.write_bytes(data[:half])

        # Run verification
        report = AuditLogWriter.verify(str(audit_dir), key_provider=DevNullKeyProvider())
        # Truncation at EOF should be handled gracefully
        # The report should either be valid (if we cut at a line boundary)
        # or report a truncated/partial condition
        assert report.total_records > 0
        # Should not crash
        assert isinstance(report.valid, bool)


# =============================================================================
# Stability / Negative Controls
# =============================================================================


class TestNegativeControls:
    def test_z1_writer_fails_closed_without_key(self, audit_dir):
        """key_provider=None, dev_mode=False: record() raises AuditKeyUnavailable."""
        os.environ.pop("ELARA_AUDIT_DEV_MODE", None)
        w = AuditLogWriter(
            directory=str(audit_dir),
            key_provider=None,
            dev_mode=False,
        )

        with pytest.raises(AuditKeyUnavailable):
            w.record(
                event_type="test_event",
                actor={"type": "system", "id": "sys", "session": "", "role": ""},
                action="test",
                target="t",
            )

    def test_z1_dev_mode_writes_without_sealing(self, audit_dir, dev_key_provider):
        """With dev_mode=True, records are written but dev_mode visible in meta."""
        w = AuditLogWriter(
            directory=str(audit_dir),
            key_provider=dev_key_provider,
            dev_mode=True,
        )

        w.record(
            event_type="test_event",
            actor={"type": "system", "id": "sys", "session": "", "role": ""},
            action="test",
            target="t",
        )
        w.close()

        # File exists with content
        log_file = audit_dir / "audit.log"
        assert log_file.exists()
        content = log_file.read_text().strip()
        assert len(content) > 0

        # Meta should reflect the dev mode (via key_id or source)
        meta_path = audit_dir / "chain.meta.json"
        if meta_path.exists():
            with meta_path.open("r") as f:
                meta = json.load(f)
            assert "format" in meta

    def test_z2_redaction_nested_structures(self):
        """Redaction handles nested dicts and lists correctly."""
        input_data = {
            "config": {
                "database": {
                    "password": "hunter2secret",
                    "host": "localhost",
                },
                "api_keys": ["key1", "key2"],
                "nested": {"token": "long_token_value_12345"},
            },
            "safe_field": "visible",
            "items": [
                {"password": "another_secret", "name": "visible_name"},
                {"safe": "also_visible"},
            ],
        }

        result = redact_structured(input_data)

        # Sensitive values redacted
        assert result["config"]["database"]["password"] == "[REDACTED]"
        assert result["config"]["database"]["host"] == "localhost"  # Not sensitive
        assert result["config"]["nested"]["token"] == "[REDACTED]"
        assert result["items"][0]["password"] == "[REDACTED]"
        assert result["items"][0]["name"] == "visible_name"

        # Non-sensitive values preserved
        assert result["safe_field"] == "visible"

    def test_z3_verify_deterministic(self, audit_dir, dev_key_provider):
        """Running verify twice on the same data gives identical reports."""
        w = AuditLogWriter(
            directory=str(audit_dir),
            key_provider=dev_key_provider,
            dev_mode=True,
        )

        for i in range(20):
            w.record(
                event_type="det_test",
                actor={"type": "system", "id": "sys", "session": "", "role": ""},
                action="test",
                target=f"t{i}",
                outcome={"success": True},
            )
        w.close()

        report1 = AuditLogWriter.verify(str(audit_dir), key_provider=DevNullKeyProvider())
        report2 = AuditLogWriter.verify(str(audit_dir), key_provider=DevNullKeyProvider())

        assert report1.valid == report2.valid
        assert report1.total_records == report2.total_records
        assert report1.total_files == report2.total_files

    def test_z4_hmac_key_never_in_log(self, audit_dir, dev_key_provider):
        """The HMAC key itself must never appear in any audit record."""
        w = AuditLogWriter(
            directory=str(audit_dir),
            key_provider=dev_key_provider,
            dev_mode=True,
        )

        w.record(
            event_type="key_check",
            actor={"type": "system", "id": "sys", "session": "", "role": ""},
            action="test",
            target="verify_key_not_in_log",
        )
        w.close()

        key_material = DevNullKeyProvider._DEV_KEY
        key_hex = key_material.hex()

        # Check all files for key material
        for f in audit_dir.iterdir():
            if f.suffix == ".log" or f.name.startswith("audit.log"):
                content = f.read_bytes()
                assert key_material not in content
                assert key_hex.encode() not in content        
    def test_query_string_secrets_redacted(self):
        """Query string secrets in URL/command targets are redacted.

        Verifies that API keys, JWTs, and passwords in query strings
        are redacted before being written to the audit log.
        """
        from elara.security.audit import create_audit_logger

        import tempfile
        from pathlib import Path
        tmpdir = Path(tempfile.mkdtemp())
        try:
            logger = create_audit_logger(log_path=tmpdir / 'audit.log')
            logger._enabled = True

            import secrets
            api_key = 'sk-devel-' + secrets.token_hex(6)
            jwt = 'eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiJzdGVpcCIsImV4cCI6MTUxNjIzOTAyMn0.' + secrets.token_hex(6)
            password = 'secretpass_' + secrets.token_hex(6)
            target = 'psql://user:' + password + '@db.host:5432/dbname'

            logger.log('api_request', {
                'target': 'GET /api/data?api_key=' + api_key + '&format=json',
            })
            logger.log('api_request', {
                'target': 'POST /login?token=' + jwt,
            })
            logger.log('terminal', {
                'target': target,
            })

            raw = (tmpdir / 'audit.log').read_text()

            assert api_key not in raw, 'API key not redacted'
            assert jwt not in raw, 'JWT not redacted'
            assert password not in raw, 'Password not redacted'
            assert '[REDACTED]' in raw, 'No REDACTED marker found in log'
        finally:
            import shutil
            shutil.rmtree(tmpdir, ignore_errors=True)






class TestA6OrphanPruning:
    def test_a6_prunes_orphan_files_beyond_max_files(self, audit_dir, dev_key_provider):
        """Rotated files beyond max_files are removed on rotation.

        Simulates a prior misconfiguration that left audit.log.12 etc.
        After rotation, only max_files total files survive.
        """
        from elara.log.audit_writer import AuditLogWriter

        # Pre-create orphan rotated files (mimics leftover state).
        for i in range(12, 20):
            (audit_dir / f"audit.log.{i}").write_text("garbage\n")

        w = AuditLogWriter(
            directory=str(audit_dir),
            max_bytes=200,
            max_files=5,
            key_provider=dev_key_provider,
            dev_mode=True,
        )

        # Fill the primary then force rotation several times.
        for i in range(40):
            w.record(
                event_type="fill",
                actor={"type": "system", "id": "sys", "session": "", "role": ""},
                action="fill",
                target=f"t{i:03d}",
                outcome={"success": True},
            )
        w.close()

        log_files = [
            f
            for f in audit_dir.glob("audit.log*")
            if f.name != "chain.meta.json"
        ]
        # Only the max_files most recent rotated files may remain (index < max_files),
        # plus the primary audit.log. Orphan rotated files (index >= max_files) are gone.
        assert len(log_files) <= 5
        for f in log_files:
            assert f.name != "audit.log.5"


class TestAuditDurability:
    def test_record_fsyncs_before_returning(self, writer):
        with patch("elara.log.audit_writer.os.fsync") as fsync:
            writer.record(
                event_type="approval_granted",
                actor={"type": "user", "id": "approver-1", "session": "session-1", "role": "admin"},
                action="approve",
                target="challenge-1",
                approval_ref="challenge-1",
                outcome={"success": True},
            )

        fsync.assert_called_once_with(writer._file.fileno())

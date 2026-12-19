"""Regression tests for GuardianIPC silent-exception handling.

Verifies that every IPC path returns a structured JSON-RPC error (fail-closed)
and never silently swallows an exception that would block an authorization
decision on the client side.
"""

from __future__ import annotations

import asyncio
import json
import hashlib
import hmac
import os
import tempfile
import uuid
from pathlib import Path

import pytest

from elara.security.guardian import GuardianConfig, GuardianIPC


@pytest.fixture
def guardian_socket():
    fd, path = tempfile.mkstemp(suffix=".sock")
    os.close(fd)
    os.unlink(path)
    yield path
    try:
        os.unlink(path)
    except FileNotFoundError:
        pass


async def _open_guardian_connection(path: str):
    """Connect using the platform transport published by GuardianIPC."""
    if os.name == "nt":
        endpoint = json.loads(Path(path).read_text(encoding="utf-8"))
        assert endpoint["transport"] == "tcp"
        assert endpoint["host"] == "127.0.0.1"
        return await asyncio.open_connection(endpoint["host"], endpoint["port"])
    return await asyncio.open_unix_connection(path)


async def _read_message(reader: asyncio.StreamReader) -> dict:
    raw_len = int.from_bytes(await reader.readexactly(4), "little")
    return json.loads((await reader.readexactly(raw_len)).decode("utf-8"))


async def _send_challenge(ipc: GuardianIPC, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
    # Perform the real daemon challenge-response using the configured shared token.
    raw_len = int.from_bytes(await reader.readexactly(4), "little")
    nonce = await reader.readexactly(raw_len)
    key = ipc._generate_key("")
    digest = hmac.new(key, nonce, hashlib.sha256).digest()
    payload = json.dumps(
        {"nonce": nonce.hex(), "hmac": digest.hex()}
    ).encode("utf-8")
    writer.write(len(payload).to_bytes(4, "little"))
    writer.write(payload)
    await writer.drain()


@pytest.mark.asyncio
async def test_handler_exception_returns_structured_error(guardian_socket):
    """A raised handler must yield a JSON-RPC error, not a silent block."""
    config = GuardianConfig(socket_path=Path(guardian_socket), token="test-token")
    ipc = GuardianIPC(config)
    await ipc.start()

    err_count = {"n": 0}

    async def _boom(request_id, params, _ipc):
        err_count["n"] += 1
        raise RuntimeError("boom")

    ipc._handle_get_decision = _boom

    try:
        reader, writer = await _open_guardian_connection(guardian_socket)
        try:
            await _send_challenge(ipc, reader, writer)

            request_id = str(uuid.uuid4())
            msg = {
                "jsonrpc": "2.0",
                "id": request_id,
                "method": "get_decision",
                "params": {"action_id": "x"},
            }
            msg_bytes = json.dumps(msg).encode("utf-8")
            writer.write(len(msg_bytes).to_bytes(4, "little"))
            writer.write(msg_bytes)
            await writer.drain()

            resp = await _read_message(reader)
            assert "error" in resp, "Expected a structured JSON-RPC error"
            assert resp["error"]["code"] == -32603
            assert "boom" in resp["error"]["message"]
            assert err_count["n"] == 1
        finally:
            writer.close()
            await writer.wait_closed()
    finally:
        await ipc.stop()


@pytest.mark.asyncio
async def test_unknown_method_returns_structured_error(guardian_socket):
    """A request for a missing RPC method gets a structured error (fail-closed)."""
    config = GuardianConfig(socket_path=Path(guardian_socket), token="test-token")
    ipc = GuardianIPC(config)
    await ipc.start()

    try:
        reader, writer = await asyncio.open_unix_connection(guardian_socket)
        try:
            await _send_challenge(ipc, reader, writer)

            request_id = str(uuid.uuid4())
            msg = {
                "jsonrpc": "2.0",
                "id": request_id,
                "method": "no_such_method_xyz",
                "params": {},
            }
            msg_bytes = json.dumps(msg).encode("utf-8")
            writer.write(len(msg_bytes).to_bytes(4, "little"))
            writer.write(msg_bytes)
            await writer.drain()

            resp = await _read_message(reader)
            assert "error" in resp
            assert resp["error"]["code"] == -32601
        finally:
            writer.close()
            await writer.wait_closed()
    finally:
        await ipc.stop()


@pytest.mark.asyncio
async def test_client_call_completes_real_challenge_response(guardian_socket):
    """The production client and daemon must complete the actual HMAC handshake."""
    from elara.security.guardian import SecurityGuardian

    config = GuardianConfig(socket_path=Path(guardian_socket), token="shared-test-token")
    guardian = SecurityGuardian(config)
    await guardian.start()
    try:
        result = await guardian.call("health")
        assert result.get("status") == "ok"
    finally:
        await guardian.stop()


@pytest.mark.asyncio
async def test_shared_ipc_token_cannot_create_human_approval(guardian_socket):
    from elara.security.guardian import SecurityGuardian

    config = GuardianConfig(socket_path=Path(guardian_socket), token="approval-test-token")
    guardian = SecurityGuardian(config)
    await guardian.start()
    try:
        result = await guardian.call(
            "provide_approval",
            {
                "command": "echo unsafe",
                "approved": True,
                "session_id": "s1",
                "user_id": "u1",
            },
        )
        assert "error" in result
        assert "separately enrolled human approver" in result["error"]["message"]
        assert guardian._approvals == {}
    finally:
        await guardian.stop()


@pytest.mark.asyncio
async def test_legacy_approval_handler_rejects_even_well_formed_requests(guardian_socket):
    from elara.security.guardian import SecurityGuardian

    guardian = SecurityGuardian(
        GuardianConfig(socket_path=Path(guardian_socket), token="approval-test-token")
    )
    with pytest.raises(PermissionError, match="separately enrolled human approver"):
        await guardian._handle_provide_approval(
            "create",
            {
                "command": "echo safe",
                "approved": True,
                "session_id": "s1",
                "user_id": "u1",
            },
            guardian,
        )
    assert guardian._approvals == {}


@pytest.mark.asyncio
async def test_guardian_key_rotation_requires_32_byte_hex_key(guardian_socket):
    from elara.security.guardian import SecurityGuardian

    guardian = SecurityGuardian(
        GuardianConfig(socket_path=Path(guardian_socket), token="key-test-token")
    )
    with pytest.raises(ValueError, match="64-character hexadecimal"):
        await guardian._handle_rotate_key("r1", {"new_master_key": "short"}, guardian)
    with pytest.raises(ValueError, match="hexadecimal"):
        await guardian._handle_rotate_key("r2", {"new_master_key": "z" * 64}, guardian)

    result = await guardian._handle_rotate_key(
        "r3", {"new_master_key": "ab" * 32}, guardian
    )
    assert result["rotated"] is True
    assert len(guardian._key_ring[result["key_id"]]) == 32
    assert guardian._key_ring[result["key_id"]] == bytes.fromhex("ab" * 32)


@pytest.mark.asyncio
async def test_guardian_attestation_validation_and_no_overwrite(guardian_socket):
    from elara.security.guardian import SecurityGuardian

    guardian = SecurityGuardian(
        GuardianConfig(socket_path=Path(guardian_socket), token="attestation-test-token")
    )
    with pytest.raises(ValueError, match="JSON object"):
        await guardian._handle_attestation_register(
            "a1", {"id": "bad", "data": ["not", "an", "object"]}, guardian
        )
    with pytest.raises(ValueError, match="64 KiB"):
        await guardian._handle_attestation_register(
            "a2", {"id": "large", "data": {"blob": "x" * 70000}}, guardian
        )

    created = await guardian._handle_attestation_register(
        "a3", {"id": "baseline-1", "data": {"status": "ok"}}, guardian
    )
    assert created["id"] == "baseline-1"
    with pytest.raises(ValueError, match="already exists"):
        await guardian._handle_attestation_register(
            "a4", {"id": "baseline-1", "data": {"status": "tampered"}}, guardian
        )
    assert guardian._attestations["baseline-1"]["data"] == {"status": "ok"}

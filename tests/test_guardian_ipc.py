"""Regression tests for GuardianIPC silent-exception handling.

Verifies that every IPC path returns a structured JSON-RPC error (fail-closed)
and never silently swallows an exception that would block an authorization
decision on the client side.
"""

from __future__ import annotations

import asyncio
import json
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


async def _read_message(reader: asyncio.StreamReader) -> dict:
    raw_len = int.from_bytes(await reader.readexactly(4), "little")
    return json.loads((await reader.readexactly(raw_len)).decode("utf-8"))


async def _send_challenge(ipc: GuardianIPC, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
    # Read the daemon's fresh nonce, then answer using the framed hex protocol.
    raw_len = int.from_bytes(await reader.readexactly(4), "little")
    nonce = await reader.readexactly(raw_len)
    ipc._verify_challenge = lambda received, response, peer: True  # noqa: ARG005
    payload = json.dumps({"nonce": nonce.hex(), "hmac": ("00" * 32)}).encode("utf-8")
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
        reader, writer = await asyncio.open_unix_connection(guardian_socket)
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
            await _send_challenge(ipc, writer, str(guardian_socket))
            await _consume_challenge(reader)  # consume daemon's challenge nonce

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

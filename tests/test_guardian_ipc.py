        await guardian._handle_attestation_register(
            "a4", {"id": "baseline-1", "data": {"status": "tampered"}}, guardian
        )
    assert guardian._attestations["baseline-1"]["data"] == {"status": "ok"}


@pytest.mark.asyncio
async def test_guardian_requires_expiry_for_every_approval(guardian_socket):
    from elara.security.guardian import SecurityGuardian

    guardian = SecurityGuardian(
        GuardianConfig(socket_path=Path(guardian_socket), token="approval-test-token")
    )
    # Approval creation is intentionally disabled on the shared client IPC
    # channel. The security boundary must reject every request before expiry
    # validation because this channel cannot establish human intent.
    with pytest.raises(PermissionError, match="trusted interactive approval channel"):
        await guardian._handle_provide_approval(
            "create",
            {"command": "echo safe", "approved": True,
             "session_id": "s1", "user_id": "u1"},
            guardian,
        )

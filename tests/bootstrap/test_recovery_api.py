from fastapi.testclient import TestClient

from elara.bootstrap.recovery_api import create_bootstrap_recovery_router


class FakeState:
    ready_for_command = True


class FakeResult:
    error = None


class FakeRun:
    state = FakeState()
    result = FakeResult()


class FakeRecovery:
    def __init__(self, *args, **kwargs):
        self.called = False

    def recover(self, **kwargs):
        self.called = True
        return type(
            "RecoveryResult",
            (),
            {
                "recovered": True,
                "bootstrap_run": FakeRun(),
                "error": None,
            },
        )()


def test_recovery_api_success():
    router = create_bootstrap_recovery_router(
        recovery_factory=FakeRecovery
    )

    client = TestClient(router.app)

    response = client.post(
        "/bootstrap/recover",
        json={
            "device_name": "ELARA Phone",
            "device_type": "phone",
            "install_model": False,
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["recovered"] is True
    assert data["ready_for_command"] is True
    assert data["error"] is None


def test_recovery_api_not_recovered():
    class NotRecovered:
        def __init__(self, *args, **kwargs):
            pass

        def recover(self, **kwargs):
            return type(
                "RecoveryResult",
                (),
                {
                    "recovered": False,
                    "bootstrap_run": None,
                    "error": "Recovery is not required.",
                },
            )()

    router = create_bootstrap_recovery_router(
        recovery_factory=NotRecovered
    )

    client = TestClient(router.app)

    response = client.post(
        "/bootstrap/recover",
        json={
            "device_name": "ELARA Phone",
            "device_type": "phone",
            "install_model": False,
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["recovered"] is False
    assert data["ready_for_command"] is False
    assert data["error"] == "Recovery is not required."

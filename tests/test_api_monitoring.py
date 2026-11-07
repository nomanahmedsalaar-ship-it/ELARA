
from urllib.error import URLError

from elara.api import server
from elara.visuals.engine import EngineConfig, register


def test_status_exposes_live_agent_monitoring(monkeypatch, tmp_path):
    # Three.js is the documented fallback; register it so the
    # PlayCanvas-preferring get_default() resolves without a RuntimeError.
    register("three", EngineConfig(name="three", version="15.0.3"))
    core = server.get_core()

    monkeypatch.setattr(
        server,
        "get_core",
        lambda: core,
    )

    monkeypatch.setattr(
        server,
        "urlopen",
        lambda request, timeout: (_ for _ in ()).throw(
            URLError("offline")
        ),
    )

    runtime = core.agent_runtimes["calculator"]
    runtime.start()
    runtime.fail("test api failure")

    result = server.status()

    assert result["monitoring"]["healthy"] is False
    assert result["monitoring"]["agent_healthy"] is False
    assert result["monitoring"]["server_healthy"] is False
    assert result["monitoring"]["latest_alert"] == (
        "AGENT FAILURE: calculator - test api failure"
    )
    assert "AGENT FAILURE: calculator - test api failure" in (
        result["monitoring"]["alerts"]
    )

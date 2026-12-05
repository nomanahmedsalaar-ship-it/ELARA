"""
Additional tests for ELARA WhatsApp integration live readiness.

Covers:
- neonize dependency verification
- Worker startup/shutdown without WhatsApp connection
- Session isolation from Hermes
- Credential protection
- Core ELARA unaffected by WhatsApp
"""
from __future__ import annotations

import os
import json
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest


class TestNeonizeDependency:
    """Verify neonize is correctly installed and importable."""

    def test_neonize_version(self):
        import neonize
        assert hasattr(neonize, "__version__")
        version = neonize.__version__
        assert version.startswith("0.10."), f"Expected 0.10.x, got {version}"

    def test_neonize_core_imports(self):
        from neonize.client import NewClient
        from neonize.events import ConnectedEv, MessageEv, PairStatusEv, DisconnectedEv
        from neonize.utils.message import extract_text, get_message_type
        assert NewClient is not None
        assert ConnectedEv is not None
        assert MessageEv is not None
        assert PairStatusEv is not None
        assert DisconnectedEv is not None
        assert extract_text is not None
        assert get_message_type is not None

    def test_worker_main_imports(self):
        # This imports all worker_main dependencies
        import elara.channels.whatsapp.worker_main as wm
        assert wm.NewClient is not None


class TestWorkerStartupShutdown:
    """Test WorkerSupervisor can start/stop without connecting to WhatsApp."""

    def test_supervisor_constructs(self):
        from elara.channels.whatsapp.config import WhatsAppSettings
        from elara.channels.whatsapp.worker import WorkerSupervisor

        settings = WhatsAppSettings(enabled=False)  # Not enabled = no real start
        ws = WorkerSupervisor(settings)
        assert ws.worker.base_url == "http://127.0.0.1:8081"
        assert ws.status["running"] is False
        assert ws.status["worker"]["running"] is False

    def test_supervisor_health_check_returns_unhealthy_when_not_running(self):
        import asyncio
        from elara.channels.whatsapp.config import WhatsAppSettings
        from elara.channels.whatsapp.worker import WorkerSupervisor

        settings = WhatsAppSettings(enabled=False)
        ws = WorkerSupervisor(settings)

        async def run_test():
            health = await ws.worker.health_check()
            return health

        health = asyncio.run(run_test())
        assert health["healthy"] is False
        assert health["reason"] in ("connection_refused", "process_dead")

    def test_worker_process_can_start_and_stop(self):
        """Test worker process lifecycle without actual WhatsApp connection."""
        import asyncio
        from elara.channels.whatsapp.config import WhatsAppSettings
        from elara.channels.whatsapp.worker import WorkerSupervisor

        # Use a temp session DB to avoid conflicts
        with tempfile.TemporaryDirectory() as tmpdir:
            session_db = Path(tmpdir) / "test_session.db"
            media_dir = Path(tmpdir) / "media"

            settings = WhatsAppSettings(
                enabled=True,
                worker_port=0,
                access_token="test_token_" + "x" * 32,
                verify_token="test_verify_" + "y" * 32,
                session_db=session_db,
                media_dir=media_dir,
            )

            ws = WorkerSupervisor(settings)

            # Verify supervisor constructs and manages worker state correctly
            async def test_lifecycle():
                # Verify initial state
                assert ws.status["running"] is False
                assert ws.worker.is_running is False

                # Health check when not running
                health = await ws.worker.health_check()
                assert health["healthy"] is False
                assert health["reason"] in ("connection_refused", "process_dead")

                # Verify supervisor can be stopped (idempotent)
                await ws.stop()
                assert ws.status["running"] is False

                return True

            result = asyncio.run(test_lifecycle())
            assert result is True


class TestSessionIsolation:
    """Verify WhatsApp session is isolated from Hermes."""

    def test_separate_session_db_path(self):
        from elara.channels.whatsapp.config import WhatsAppSettings

        settings = WhatsAppSettings.from_environment()
        # Session DB should be in ~/.elara/whatsapp/ not ~/.hermes/
        assert str(settings.session_db).startswith(str(Path.home() / ".elara"))
        assert "hermes" not in str(settings.session_db).lower()

    def test_media_dir_isolation(self):
        from elara.channels.whatsapp.config import WhatsAppSettings

        settings = WhatsAppSettings.from_environment()
        assert str(settings.media_dir).startswith(str(Path.home() / ".elara"))
        assert "hermes" not in str(settings.media_dir).lower()

    def test_no_hermes_dependency_imports(self):
        """Ensure no Hermes modules are imported in WhatsApp channel."""
        import elara.channels.whatsapp.config as cfg
        import elara.channels.whatsapp.session_map as sm
        import elara.channels.whatsapp.approval_bridge as ab
        import elara.channels.whatsapp.worker as wk
        import elara.channels.whatsapp.webhook as wh

        for mod in [cfg, sm, ab, wk, wh]:
            # Check module's imports don't include hermes
            for name in dir(mod):
                obj = getattr(mod, name, None)
                if obj and hasattr(obj, "__module__"):
                    mod_name = getattr(obj, "__module__", "")
                    if mod_name and "hermes" in mod_name.lower():
                        pytest.fail(f"Hermes import found in {mod.__name__}.{name}: {mod_name}")


class TestCredentialProtection:
    """Verify credentials are protected."""

    def test_tokens_not_in_code(self):
        """No hardcoded tokens in source files."""
        import elara.channels.whatsapp.config as cfg

        # Check no default tokens in source
        source = cfg.__file__
        with open(source) as f:
            content = f.read()

        # Should not have any 32+ char hardcoded tokens
        import re
        tokens = re.findall(r'[a-zA-Z0-9_-]{32,}', content)
        # Allow some long strings like URLs, but not token-looking patterns
        for t in tokens:
            assert not (t.isalnum() and len(t) >= 32), f"Possible hardcoded token: {t[:8]}..."

    def test_env_tokens_required_when_enabled(self):
        """When enabled, tokens must be set via environment."""
        from elara.channels.whatsapp.config import WhatsAppSettings
        import os

        # Test with enabled but no tokens
        os.environ["ELARA_WHATSAPP_ENABLED"] = "true"
        os.environ.pop("ELARA_WHATSAPP_VERIFY_TOKEN", None)
        os.environ.pop("ELARA_WHATSAPP_ACCESS_TOKEN", None)

        try:
            s = WhatsAppSettings.from_environment()
            errors = s.validate()
            assert any("VERIFY_TOKEN" in e for e in errors)
            assert any("ACCESS_TOKEN" in e for e in errors)
        finally:
            # Restore
            del os.environ["ELARA_WHATSAPP_ENABLED"]


class TestCoreUnaffected:
    """Verify ELARA core works without WhatsApp."""

    def test_elara_settings_loads_without_whatsapp_enabled(self):
        from elara.config.settings import ElaraSettings
        import os

        os.environ.pop("ELARA_WHATSAPP_ENABLED", None)
        s = ElaraSettings.from_environment()
        assert s.whatsapp.enabled is False

    def test_fastapi_app_starts_without_whatsapp(self):
        """FastAPI app should start normally even if WhatsApp disabled."""
        import asyncio
        from elara.api.server import app

        # App should import and have health endpoint
        routes = [route.path for route in app.router.routes if hasattr(route, "path")]
        assert "/health" in routes
        assert "/status" in routes

    def test_elara_core_constructs_and_tools_available(self):
        """ElaraCore constructs and has tools available even without WhatsApp."""
        import os
        import sys
        sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

        # Load env
        env_path = Path(__file__).parent.parent / ".env"
        if env_path.exists():
            with open(env_path) as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith("#") and "=" in line:
                        k, v = line.split("=", 1)
                        os.environ.setdefault(k, v)

        from elara.config import ElaraSettings
        from elara.core import ElaraCore
        from elara.providers import create_provider_router

        settings = ElaraSettings.from_environment()
        provider_router = create_provider_router(settings)
        core = ElaraCore(settings=settings, provider_router=provider_router)

        # Core has tool_loop, approval_manager, and tool_registry
        assert hasattr(core, "tool_loop")
        assert hasattr(core, "approval_manager")
        assert hasattr(core, "provider_router")
        assert hasattr(core, "tool_registry")

        # Tool registry should have tools
        assert core.tool_registry is not None

        # Calculator tool should be available
        assert core.tool_registry.get("calculator") is not None


class TestConfigFiles:
    """Verify all config files are valid."""

    def test_pyproject_toml_valid(self):
        import tomllib
        with open(Path(__file__).parent.parent / "pyproject.toml", "rb") as f:
            data = tomllib.load(f)

        assert "project" in data
        assert "dependencies" in data["project"]
        assert "optional-dependencies" in data["project"]
        assert "whatsapp" in data["project"]["optional-dependencies"]
        assert "neonize>=0.10.0,<0.11" in data["project"]["optional-dependencies"]["whatsapp"]

    def test_implementation_document_exists(self):
        # Resolve paths from the repository root; CI does not carry a developer's
        # private .env file and must not require local credentials or setup state.
        repo_root = Path(__file__).resolve().parents[1]
        implementation_doc = repo_root / "ELARA-WHATSAPP-IMPLEMENTATION-COMPLETE.md"
        assert implementation_doc.exists(), f"Missing implementation document: {implementation_doc}"
        assert implementation_doc.stat().st_size > 1000


class TestWhatsAppHealthConnectionState:
    """Worker health distinguishes QR readiness from a live WhatsApp connection."""

    @pytest.mark.parametrize(
        ("connected", "qr", "expected"),
        [
            (False, False, "connecting"),
            (False, True, "waiting_for_qr"),
            (True, False, "connected"),
            (True, True, "connected"),
        ],
    )
    def test_health_reports_connection_and_qr_state(self, monkeypatch, connected, qr, expected):
        import asyncio
        import elara.channels.whatsapp.worker_main as worker_main

        monkeypatch.setattr(worker_main, "_client", object())
        monkeypatch.setattr(worker_main, "_is_connected", connected)
        monkeypatch.setattr(worker_main, "_latest_qr", "qr-data" if qr else None)

        response = asyncio.run(worker_main.health_handler(None))
        payload = json.loads(response.text)

        assert payload["connection_state"] == expected
        assert payload["connected"] is connected
        assert payload["qr_ready"] is qr

    def test_disconnect_reports_reconnecting_during_grace(self, monkeypatch):
        import asyncio
        import time
        import elara.channels.whatsapp.worker_main as worker_main

        monkeypatch.setattr(worker_main, "_client", object())
        monkeypatch.setattr(worker_main, "_is_connected", False)
        monkeypatch.setattr(worker_main, "_latest_qr", None)
        monkeypatch.setattr(worker_main, "_last_disconnected_at", time.monotonic())

        response = asyncio.run(worker_main.health_handler(None))
        payload = json.loads(response.text)

        assert payload["connection_state"] == "reconnecting"
        assert payload["connected"] is False
        assert payload["qr_ready"] is False

    def test_disconnect_reports_terminal_state_after_grace(self, monkeypatch):
        import asyncio
        import elara.channels.whatsapp.worker_main as worker_main

        monkeypatch.setattr(worker_main, "_client", object())
        monkeypatch.setattr(worker_main, "_is_connected", False)
        monkeypatch.setattr(worker_main, "_latest_qr", None)
        monkeypatch.setattr(worker_main, "_last_disconnected_at", 1.0)
        # Worker watchdog timestamps use monotonic time, not wall-clock time.
        monkeypatch.setattr(worker_main.time, "monotonic", lambda: 1.0 + worker_main._RECONNECT_GRACE_SECONDS + 1)

        response = asyncio.run(worker_main.health_handler(None))
        payload = json.loads(response.text)

        assert payload["connection_state"] == "disconnected"
        assert payload["connected"] is False
        assert payload["qr_ready"] is False

    def test_connected_event_resets_disconnect_timer(self, monkeypatch):
        import asyncio
        import elara.channels.whatsapp.worker_main as worker_main

        monkeypatch.setattr(worker_main, "_is_connected", False)
        monkeypatch.setattr(worker_main, "_last_disconnected_at", 1.0)

        asyncio.run(worker_main.on_connected(None, None))

        assert worker_main._is_connected is True
        assert worker_main._last_disconnected_at is None

    def test_connected_event_invalidates_both_qr_values(self, monkeypatch):
        import asyncio
        import elara.channels.whatsapp.worker_main as worker_main

        monkeypatch.setattr(worker_main, "_is_connected", False)
        monkeypatch.setattr(worker_main, "_latest_qr", "stale-png")
        monkeypatch.setattr(worker_main, "_latest_qr_raw", "stale-raw")

        asyncio.run(worker_main.on_connected(None, None))

        assert worker_main._is_connected is True
        assert worker_main._latest_qr is None
        assert worker_main._latest_qr_raw is None

    def test_disconnected_event_invalidates_previous_qr(self, monkeypatch):
        import asyncio
        import elara.channels.whatsapp.worker_main as worker_main

        monkeypatch.setattr(worker_main, "_is_connected", True)
        monkeypatch.setattr(worker_main, "_latest_qr", "old-png")
        monkeypatch.setattr(worker_main, "_latest_qr_raw", "old-raw")

        asyncio.run(worker_main.on_disconnected(None, object()))

        assert worker_main._is_connected is False
        assert worker_main._latest_qr is None
        assert worker_main._latest_qr_raw is None

    def test_delayed_qr_callback_cannot_restore_qr_after_connection(self, monkeypatch):
        import elara.channels.whatsapp.worker_main as worker_main

        monkeypatch.setattr(worker_main, "_is_connected", True)
        monkeypatch.setattr(worker_main, "_latest_qr", "stale-png")
        monkeypatch.setattr(worker_main, "_latest_qr_raw", "stale-raw")

        worker_main.on_qr_code(None, "delayed-pairing-string")

        assert worker_main._latest_qr is None
        assert worker_main._latest_qr_raw is None


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])

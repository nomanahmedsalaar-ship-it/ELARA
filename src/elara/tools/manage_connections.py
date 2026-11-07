"""Manage connections tool for ELARA - provider auth management."""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from elara.tools.base import Tool, ToolResult
from elara.tools.schema import ToolParameter, ToolSchema


@dataclass
class Connection:
    """A provider connection with auth credentials."""

    id: str
    provider: str  # e.g., 'github', 'gitlab', 'gmail', 'slack', 'discord', 'ollama', 'gemini'
    name: str  # User-friendly name
    auth_type: str  # 'api_key', 'oauth', 'basic', 'bearer', 'custom'
    credentials: dict = field(default_factory=dict)  # Encrypted storage would be better
    config: dict = field(default_factory=dict)  # Provider-specific config
    enabled: bool = True
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    last_used: str | None = None
    status: str = "unknown"  # 'connected', 'error', 'unknown'
    last_error: str | None = None


class ManageConnectionsTool(Tool):
    name = "manage_connections"
    description = (
        "Manage provider connections and authentication: add, list, update, remove, test. "
        "Supports API keys, OAuth tokens, basic auth, and custom auth. "
        "Credentials are stored locally (consider encryption for production)."
    )

    def __init__(self, workspace: str | Path = ".") -> None:
        self.workspace = Path(workspace).resolve()
        self.storage_path = self.workspace / ".elara_connections.json"
        self._connections: dict[str, Connection] = {}
        self._lock = threading.RLock()
        self._load()

    def _load(self) -> None:
        if self.storage_path.exists():
            try:
                data = json.loads(self.storage_path.read_text(encoding="utf-8"))
                for conn_data in data:
                    conn = Connection(**conn_data)
                    self._connections[conn.id] = conn
            except Exception:
                pass

    def _save(self) -> None:
        try:
            data = [
                {
                    "id": conn.id,
                    "provider": conn.provider,
                    "name": conn.name,
                    "auth_type": conn.auth_type,
                    "credentials": conn.credentials,
                    "config": conn.config,
                    "enabled": conn.enabled,
                    "created_at": conn.created_at,
                    "last_used": conn.last_used,
                    "status": conn.status,
                    "last_error": conn.last_error,
                }
                for conn in self._connections.values()
            ]
            self.storage_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        except Exception:
            pass

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters=(
                ToolParameter(
                    name="action",
                    type="string",
                    description="Action: add, list, get, update, remove, enable, disable, test",
                    required=True,
                ),
                ToolParameter(
                    name="id",
                    type="string",
                    description="Connection ID (for get, update, remove, enable, disable, test)",
                    required=False,
                ),
                ToolParameter(
                    name="provider",
                    type="string",
                    description="Provider name (e.g., github, gitlab, gmail, slack, discord, ollama, gemini, openai)",
                    required=False,
                ),
                ToolParameter(
                    name="name",
                    type="string",
                    description="User-friendly name for the connection",
                    required=False,
                ),
                ToolParameter(
                    name="auth_type",
                    type="string",
                    description="Auth type: api_key, oauth, basic, bearer, custom",
                    required=False,
                ),
                ToolParameter(
                    name="credentials",
                    type="object",
                    description="Auth credentials (keys depend on auth_type)",
                    required=False,
                ),
                ToolParameter(
                    name="config",
                    type="object",
                    description="Provider-specific configuration",
                    required=False,
                ),
            ),
        )

    def execute(
        self,
        action: str = "",
        id: str = "",
        provider: str = "",
        name: str = "",
        auth_type: str = "",
        credentials: dict | None = None,
        config: dict | None = None,
        **arguments: Any,
    ) -> ToolResult:
        action = action.lower().strip()

        if action == "add":
            return self._add(provider, name, auth_type, credentials, config)
        elif action == "list":
            return self._list()
        elif action == "get":
            return self._get(id)
        elif action == "update":
            return self._update(id, name, auth_type, credentials, config)
        elif action == "remove":
            return self._remove(id)
        elif action == "enable":
            return self._enable(id)
        elif action == "disable":
            return self._disable(id)
        elif action == "test":
            return self._test(id)
        else:
            return ToolResult(
                success=False,
                output="",
                error=f"Unknown action: {action}. Valid: add, list, get, update, remove, enable, disable, test",
            )

    def _add(
        self,
        provider: str,
        name: str,
        auth_type: str,
        credentials: dict | None,
        config: dict | None,
    ) -> ToolResult:
        if not provider.strip():
            return ToolResult(success=False, output="", error="Provider cannot be empty")
        if not name.strip():
            return ToolResult(success=False, output="", error="Name cannot be empty")
        if not auth_type.strip():
            return ToolResult(success=False, output="", error="Auth type cannot be empty")

        # Validate auth_type
        valid_auth = ["api_key", "oauth", "basic", "bearer", "custom"]
        if auth_type not in valid_auth:
            return ToolResult(
                success=False, output="", error=f"Invalid auth_type. Valid: {', '.join(valid_auth)}"
            )

        # Validate credentials based on auth_type
        creds = credentials or {}
        if auth_type == "api_key" and "api_key" not in creds:
            return ToolResult(
                success=False, output="", error="api_key auth requires 'api_key' in credentials"
            )
        elif auth_type == "oauth" and "access_token" not in creds:
            return ToolResult(
                success=False, output="", error="oauth auth requires 'access_token' in credentials"
            )
        elif auth_type == "basic" and ("username" not in creds or "password" not in creds):
            return ToolResult(
                success=False, output="", error="basic auth requires 'username' and 'password'"
            )
        elif auth_type == "bearer" and "token" not in creds:
            return ToolResult(
                success=False, output="", error="bearer auth requires 'token' in credentials"
            )

        import uuid

        conn = Connection(
            id=str(uuid.uuid4())[:8],
            provider=provider.strip().lower(),
            name=name.strip(),
            auth_type=auth_type,
            credentials=creds,
            config=config or {},
        )

        with self._lock:
            self._connections[conn.id] = conn
            self._save()

        # Return without sensitive credentials
        safe_conn = self._safe_connection(conn)
        return ToolResult(
            success=True, output=json.dumps({"action": "added", "connection": safe_conn}, indent=2)
        )

    def _list(self) -> ToolResult:
        with self._lock:
            result = [self._safe_connection(conn) for conn in self._connections.values()]

        return ToolResult(success=True, output=json.dumps(result, indent=2))

    def _get(self, id: str) -> ToolResult:
        if not id.strip():
            return ToolResult(success=False, output="", error="ID required for get")

        with self._lock:
            conn = self._connections.get(id)

        if not conn:
            return ToolResult(success=False, output="", error=f"Connection not found: {id}")

        return ToolResult(
            success=True, output=json.dumps({"connection": self._safe_connection(conn)}, indent=2)
        )

    def _update(
        self,
        id: str,
        name: str,
        auth_type: str,
        credentials: dict | None,
        config: dict | None,
    ) -> ToolResult:
        if not id.strip():
            return ToolResult(success=False, output="", error="ID required for update")

        with self._lock:
            conn = self._connections.get(id)
            if not conn:
                return ToolResult(success=False, output="", error=f"Connection not found: {id}")

            if name.strip():
                conn.name = name.strip()
            if auth_type.strip():
                conn.auth_type = auth_type
            if credentials is not None:
                conn.credentials = credentials
            if config is not None:
                conn.config = config
            self._save()

        return ToolResult(
            success=True,
            output=json.dumps({"action": "updated", "connection": self._safe_connection(conn)}, indent=2),
        )

    def _remove(self, id: str) -> ToolResult:
        if not id.strip():
            return ToolResult(success=False, output="", error="ID required for remove")

        with self._lock:
            conn = self._connections.pop(id, None)
            if not conn:
                return ToolResult(success=False, output="", error=f"Connection not found: {id}")
            self._save()

        return ToolResult(
            success=True,
            output=json.dumps({"action": "removed", "id": id, "name": conn.name}, indent=2),
        )

    def _enable(self, id: str) -> ToolResult:
        if not id.strip():
            return ToolResult(success=False, output="", error="ID required for enable")

        with self._lock:
            conn = self._connections.get(id)
            if not conn:
                return ToolResult(success=False, output="", error=f"Connection not found: {id}")

            if conn.enabled:
                return ToolResult(
                    success=True,
                    output=json.dumps(
                        {"action": "already_enabled", "id": id, "name": conn.name}, indent=2
                    ),
                )

            conn.enabled = True
            self._save()

        return ToolResult(
            success=True,
            output=json.dumps({"action": "enabled", "id": id, "name": conn.name}, indent=2),
        )

    def _disable(self, id: str) -> ToolResult:
        if not id.strip():
            return ToolResult(success=False, output="", error="ID required for disable")

        with self._lock:
            conn = self._connections.get(id)
            if not conn:
                return ToolResult(success=False, output="", error=f"Connection not found: {id}")

            if not conn.enabled:
                return ToolResult(
                    success=True,
                    output=json.dumps(
                        {"action": "already_disabled", "id": id, "name": conn.name}, indent=2
                    ),
                )

            conn.enabled = False
            self._save()

        return ToolResult(
            success=True,
            output=json.dumps({"action": "disabled", "id": id, "name": conn.name}, indent=2),
        )

    def _test(self, id: str) -> ToolResult:
        if not id.strip():
            return ToolResult(success=False, output="", error="ID required for test")

        with self._lock:
            conn = self._connections.get(id)

        if not conn:
            return ToolResult(success=False, output="", error=f"Connection not found: {id}")

        if not conn.enabled:
            return ToolResult(
                success=False, output="", error="Connection is disabled"
            )

        # Test based on provider
        result = self._test_provider(conn)

        with self._lock:
            conn.last_used = datetime.now(timezone.utc).isoformat()
            conn.status = "connected" if result.get("success") else "error"
            conn.last_error = result.get("error")
            self._save()

        return ToolResult(success=result.get("success", False), output=json.dumps(result, indent=2))

    def _test_provider(self, conn: Connection) -> dict:
        """Test a connection based on provider type."""
        provider = conn.provider
        creds = conn.credentials

        try:
            if provider == "github":
                return self._test_github(creds, conn.config)
            elif provider == "gitlab":
                return self._test_gitlab(creds, conn.config)
            elif provider == "ollama":
                return self._test_ollama(creds, conn.config)
            elif provider == "gemini":
                return self._test_gemini(creds, conn.config)
            elif provider == "openai":
                return self._test_openai(creds, conn.config)
            elif provider == "slack":
                return self._test_slack(creds, conn.config)
            elif provider == "discord":
                return self._test_discord(creds, conn.config)
            elif provider == "gmail":
                return self._test_gmail(creds, conn.config)
            else:
                # Generic HTTP test if config has base_url
                base_url = conn.config.get("base_url") or conn.config.get("url")
                if base_url:
                    return self._test_generic(base_url, creds, conn.auth_type)
                return {
                    "success": False,
                    "error": f"No test implemented for provider: {provider}",
                    "provider": provider,
                }
        except Exception as exc:
            return {"success": False, "error": str(exc), "provider": provider}

    def _test_github(self, creds: dict, config: dict) -> dict:
        import urllib.request
        import urllib.error
        token = creds.get("api_key") or creds.get("access_token") or creds.get("token")
        if not token:
            return {"success": False, "error": "No token provided", "provider": "github"}

        req = urllib.request.Request("https://api.github.com/user")
        req.add_header("Authorization", f"Bearer {token}")
        req.add_header("Accept", "application/vnd.github.v3+json")

        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode())
                return {
                    "success": True,
                    "provider": "github",
                    "user": data.get("login"),
                    "message": "GitHub API connection successful",
                }
        except urllib.error.HTTPError as e:
            return {"success": False, "error": f"HTTP {e.code}: {e.reason}", "provider": "github"}
        except Exception as e:
            return {"success": False, "error": str(e), "provider": "github"}

    def _test_gitlab(self, creds: dict, config: dict) -> dict:
        import urllib.request
        token = creds.get("api_key") or creds.get("access_token") or creds.get("token")
        if not token:
            return {"success": False, "error": "No token provided", "provider": "gitlab"}

        base_url = config.get("base_url", "https://gitlab.com")
        req = urllib.request.Request(f"{base_url}/api/v4/user")
        req.add_header("Authorization", f"Bearer {token}")

        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode())
                return {
                    "success": True,
                    "provider": "gitlab",
                    "user": data.get("username"),
                    "message": "GitLab API connection successful",
                }
        except Exception as e:
            return {"success": False, "error": str(e), "provider": "gitlab"}

    def _test_ollama(self, creds: dict, config: dict) -> dict:
        import urllib.request
        base_url = config.get("base_url", "http://localhost:11434")

        try:
            with urllib.request.urlopen(f"{base_url}/api/tags", timeout=5) as resp:
                data = json.loads(resp.read().decode())
                models = [m.get("name") for m in data.get("models", [])]
                return {
                    "success": True,
                    "provider": "ollama",
                    "models": models[:10],
                    "message": f"Ollama connection successful ({len(models)} models available)",
                }
        except Exception as e:
            return {"success": False, "error": str(e), "provider": "ollama"}

    def _test_gemini(self, creds: dict, config: dict) -> dict:
        # Use the existing gemini provider if available
        try:
            from elara.providers.gemini import GeminiProvider
            from elara.config import ElaraSettings
            api_key = creds.get("api_key")
            if not api_key:
                return {"success": False, "error": "No API key provided", "provider": "gemini"}

            # Create a minimal settings object
            settings = ElaraSettings(gemini_api_key=api_key)
            provider = GeminiProvider(settings=settings)
            # Test by generating a simple response
            from elara.brain import BrainRequest
            request = BrainRequest(message="ping", task_type="test")
            response = provider.generate(request)
            return {
                "success": True,
                "provider": "gemini",
                "message": "Gemini connection successful",
                "test_response": response.content[:50] if response.content else "",
            }
        except ImportError:
            return {"success": False, "error": "Gemini provider not available", "provider": "gemini"}
        except Exception as e:
            return {"success": False, "error": str(e), "provider": "gemini"}

    def _test_openai(self, creds: dict, config: dict) -> dict:
        try:
            import openai
            api_key = creds.get("api_key")
            if not api_key:
                return {"success": False, "error": "No API key provided", "provider": "openai"}

            client = openai.OpenAI(api_key=api_key)
            models = client.models.list()
            model_list = [m.id for m in models.data]
            return {
                "success": True,
                "provider": "openai",
                "models": model_list[:10],
                "message": f"OpenAI connection successful ({len(model_list)} models available)",
            }
        except ImportError:
            return {"success": False, "error": "OpenAI package not installed", "provider": "openai"}
        except Exception as e:
            return {"success": False, "error": str(e), "provider": "openai"}

    def _test_slack(self, creds: dict, config: dict) -> dict:
        import urllib.request
        token = creds.get("api_key") or creds.get("access_token") or creds.get("token")
        if not token:
            return {"success": False, "error": "No token provided", "provider": "slack"}

        req = urllib.request.Request("https://slack.com/api/auth.test")
        req.add_header("Authorization", f"Bearer {token}")

        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode())
                if data.get("ok"):
                    return {
                        "success": True,
                        "provider": "slack",
                        "user": data.get("user"),
                        "team": data.get("team"),
                        "message": "Slack connection successful",
                    }
                return {"success": False, "error": data.get("error", "Unknown error"), "provider": "slack"}
        except Exception as e:
            return {"success": False, "error": str(e), "provider": "slack"}

    def _test_discord(self, creds: dict, config: dict) -> dict:
        import urllib.request
        token = creds.get("api_key") or creds.get("access_token") or creds.get("token")
        if not token:
            return {"success": False, "error": "No token provided", "provider": "discord"}

        req = urllib.request.Request("https://discord.com/api/v10/users/@me")
        req.add_header("Authorization", f"Bot {token}")

        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode())
                return {
                    "success": True,
                    "provider": "discord",
                    "user": data.get("username"),
                    "id": data.get("id"),
                    "message": "Discord connection successful",
                }
        except Exception as e:
            return {"success": False, "error": str(e), "provider": "discord"}

    def _test_gmail(self, creds: dict, config: dict) -> dict:
        # Gmail OAuth test would require full OAuth flow
        return {
            "success": False,
            "error": "Gmail testing requires OAuth flow implementation",
            "provider": "gmail",
        }

    def _test_generic(self, base_url: str, creds: dict, auth_type: str) -> dict:
        import urllib.request

        req = urllib.request.Request(base_url.rstrip("/") + "/health")
        if auth_type == "bearer" and creds.get("token"):
            req.add_header("Authorization", f"Bearer {creds['token']}")
        elif auth_type == "api_key" and creds.get("api_key"):
            req.add_header("X-API-Key", creds["api_key"])
        elif auth_type == "basic" and creds.get("username") and creds.get("password"):
            import base64
            auth = base64.b64encode(f"{creds['username']}:{creds['password']}".encode()).decode()
            req.add_header("Authorization", f"Basic {auth}")

        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return {
                    "success": True,
                    "provider": "generic",
                    "status": resp.status,
                    "message": "Generic HTTP connection successful",
                }
        except Exception as e:
            return {"success": False, "error": str(e), "provider": "generic"}

    def _safe_connection(self, conn: Connection) -> dict:
        """Return connection info without sensitive credentials."""
        safe_creds = {}
        if conn.auth_type == "api_key" and "api_key" in conn.credentials:
            safe_creds["api_key"] = "[REDACTED]"
        elif conn.auth_type == "oauth" and "access_token" in conn.credentials:
            safe_creds["access_token"] = "[REDACTED]"
        elif conn.auth_type == "basic":
            safe_creds["username"] = conn.credentials.get("username", "")
            safe_creds["password"] = "[REDACTED]"
        elif conn.auth_type == "bearer" and "token" in conn.credentials:
            safe_creds["token"] = "[REDACTED]"

        return {
            "id": conn.id,
            "provider": conn.provider,
            "name": conn.name,
            "auth_type": conn.auth_type,
            "credentials": safe_creds,
            "config": conn.config,
            "enabled": conn.enabled,
            "created_at": conn.created_at,
            "last_used": conn.last_used,
            "status": conn.status,
            "last_error": conn.last_error,
        }
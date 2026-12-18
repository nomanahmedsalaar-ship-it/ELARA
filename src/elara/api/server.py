import os
import logging
import asyncio
import time
import hmac
from collections import deque
from datetime import datetime, timezone
from typing import Any
from functools import lru_cache
from urllib.error import URLError
from urllib.request import Request as UrlRequest, urlopen
from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Request, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.responses import JSONResponse

from elara.config import ElaraSettings
from elara.paths import get_data_dir
from elara.core import ElaraCore
from elara.events import EventBusRegistry
from elara.providers import create_provider_router
from elara.visuals.engine import get_default as get_engine

# Visual layer (Phase 3): Agent Town, hologram, voice - wired in lifespan
from elara.api.visual_routes import register_routes as register_visual_routes  # noqa: E402

# â”€â”€ Task engine store (initialized lazily) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
task_store = None
task_worker = None


def init_task_store(db_path: str | None = None) -> None:
    """Initialize the task store in ELARA's persistent data directory by default."""
    global task_store
    from elara.tasks.repository import TaskStore
    resolved_path = db_path if db_path is not None else str(get_data_dir() / "tasks.db")
    task_store = TaskStore(db_path=resolved_path)


def get_task_worker():
    from elara.api import server as _server_module
    if _server_module.task_worker is None:
        raise RuntimeError("Task worker not initialized. Call startup first.")
    return _server_module.task_worker

def get_task_store() -> "TaskStore":
    """Get the shared task store instance."""
    from elara.api import server as _server_module
    if _server_module.task_store is None:
        raise RuntimeError("Task store not initialized. Call init_task_store() first.")
    return _server_module.task_store


# â”€â”€ Lifespan: auto-initialize task store on startup â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
# Ensures task routes work without manual init_task_store() call.
# Preserves existing behavior: production environments may call
# init_task_store() explicitly before the server starts.


@asynccontextmanager
async def lifespan(app: FastAPI):
    global task_worker
    init_task_store()

    # Initialize audit log writer
    from elara.log import get_audit_writer
    audit_writer = get_audit_writer()

    # Visual layer (Phase 3): wire the EventBus -> AgentTown bridge,
    # voice pipeline and hologram sequence before accepting requests.
    core = get_core()
    # Agent registries are account-scoped and must not be seeded from a
    # process-wide registry during startup.
    register_visual_routes(app, agents=[], event_bus_registry=_account_event_buses)
    if core.execution_planning_service is not None:
        from elara.tasks.worker import TaskWorker
        task_worker = TaskWorker(
            store=get_task_store(),
            planning_service=core.execution_planning_service,
            execution_service=core.execution_service,
            bridge=core.execution_bridge,
            tool_decision_service=core.tool_decision_service,
            tool_loop=core.tool_loop,
            agent_orchestrator=core.agent_orchestrator,
            core_resolver=get_user_core,
        )
        task_worker.start()

    # WhatsApp: one isolated worker, Core, session DB and QR pairing flow per account.
    from dataclasses import replace as _dataclass_replace
    from elara.channels.whatsapp.account_runtime import WhatsAppAccountService
    from elara.channels.whatsapp.webhook import create_account_webhook_handler
    account_whatsapp_settings = _dataclass_replace(core.settings.whatsapp, enabled=True)
    whatsapp_account_service = WhatsAppAccountService(
        account_whatsapp_settings,
        core_factory=lambda owner_id: get_user_core(owner_id),
    )
    app.state.whatsapp_account_service = whatsapp_account_service

    # Restore only accounts that explicitly enabled WhatsApp before shutdown.
    # A missing provider configuration must not prevent the API from starting.
    from elara.api import auth_routes as _auth_api
    def _whatsapp_owner_exists(owner_id: str) -> bool:
        # Never resurrect a persisted WhatsApp worker for a guest/local account
        # or an account that is no longer approved.
        return _auth_api.is_google_verified_user(owner_id)

    try:
        recovery = await whatsapp_account_service.restore_opted_in_accounts(
            owner_validator=_whatsapp_owner_exists,
        )
        if recovery["failed"]:
            logging.getLogger(__name__).warning(
                "WhatsApp startup recovery completed with %s account(s) not restored",
                recovery["failed"],
            )
    except Exception:
        logging.getLogger(__name__).exception("WhatsApp startup recovery failed")

    try:
        yield
    finally:
        if task_worker is not None:
            task_worker.stop()
            task_worker = None
        if "whatsapp_account_service" in locals():
            await whatsapp_account_service.stop_all()
            app.state.whatsapp_account_service = None
        # Close audit writer on shutdown
        audit_writer.close()


app = FastAPI(
    title="ELARA API",
    version="0.1.0",
    lifespan=lifespan,
)


@app.get("/", include_in_schema=False)
def dashboard_root():
    """Send browser visitors to the ELARA dashboard without weakening API auth."""
    from starlette.responses import RedirectResponse
    return RedirectResponse(url="/ui/", status_code=307)

async def _account_whatsapp_webhook(request: Request):
    """Resolve the current account registry without capturing a stale lifespan instance."""
    service = getattr(request.app.state, "whatsapp_account_service", None)
    if service is None:
        return JSONResponse(status_code=503, content={"error": "WhatsApp account service unavailable"})
    from elara.channels.whatsapp.webhook import create_account_webhook_handler
    return await create_account_webhook_handler(service.registry)(request)


app.add_api_route(
    "/whatsapp/webhook",
    _account_whatsapp_webhook,
    methods=["POST"],
    include_in_schema=False,
)

# Mount static files for the dashboard UI and the 3D visual layer
import os as _os
_static_dir = _os.path.join(_os.path.dirname(__file__), "static")
if _os.path.isdir(_static_dir):
    app.mount("/static", StaticFiles(directory=_static_dir), name="static")
_static3d_dir = _os.path.join(_static_dir, "3d")
if _os.path.isdir(_static3d_dir):
    app.mount("/static/3d", StaticFiles(directory=_static3d_dir), name="static3d")

# Mount the ELARA UI module (served at /ui/)
_static_ui_dir = os.path.normpath(os.path.join(_os.path.dirname(__file__), "..", "..", "..", "ui"))
print(f"[ELARA UI] StaticFiles mount /ui -> { _static_ui_dir }", flush=True)
if os.path.isdir(_static_ui_dir):
    app.mount("/ui", StaticFiles(directory=_static_ui_dir, html=True), name="ui")

# ---------------------------------------------------------------------------
# CORS — restrict to localhost origins (production: set via env)
# ---------------------------------------------------------------------------
# Default allowed origins for local development (127.0.0.1 and localhost on common ports)
_default_cors_origins = [
    "http://127.0.0.1:8000",
    "http://127.0.0.1:3000",
    "http://127.0.0.1:5173",
    "http://localhost:8000",
    "http://localhost:3000",
    "http://localhost:5173",
]
# Allow override via env (comma-separated), e.g. ELARA_CORS_ORIGINS="http://127.0.0.1:8000,http://myhost:8000"
_cors_env = os.environ.get("ELARA_CORS_ORIGINS")
if _cors_env:
    _allowed_origins = [o.strip() for o in _cors_env.split(",") if o.strip()]
else:
    _allowed_origins = _default_cors_origins

app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)




# ---------------------------------------------------------------------------
# Basic Auth Middleware — X-API-Key header against ELARA_API_KEY env
# ---------------------------------------------------------------------------
_API_KEY = os.environ.get("ELARA_API_KEY", "")
_DEV_MODE = os.environ.get("ELARA_DEV_MODE", "false").lower() == "true"


def _is_public_endpoint(path: str) -> bool:
    """Check the small, explicit set of endpoints that do not require auth."""
    public_exact = (
        "/",
        "/ui",
        "/health",
        "/docs",
        "/openapi.json",
        "/redoc",
        "/v1/auth/login",
        "/v1/auth/register",
        # Guest bootstrap and one-time recovery must be reachable before a
        # browser has an ELARA session. Recovery-code issuance remains protected.
        "/v1/auth/guest",
        "/v1/auth/guest/recover",
        "/v1/auth/change-password",
        "/v1/auth/google/start",
        "/v1/auth/google/callback",
        "/v1/auth/google/verify-otp",
        # WhatsApp worker ingress is public at the HTTP layer but requires its
        # per-account high-entropy X-Verify-Token in the handler.
        "/whatsapp/webhook",
        "/onboarding",
        "/onboarding/",
    )
    # Static dashboard assets must load before login; API routes remain protected.
    public_prefixes = ("/api/help/", "/ui/")
    return path in public_exact or any(path.startswith(prefix) for prefix in public_prefixes)


def _is_dev_localhost(request: Request) -> bool:
    """True only for localhost requests when explicit development mode is enabled."""
    if not _DEV_MODE:
        return False
    remote = request.client.host if request.client else ""
    return remote in {"127.0.0.1", "::1", "localhost"}


def _auth_enabled(request: Request) -> bool:
    """Return True unless the explicitly enabled localhost-only dev bypass applies."""
    return not _is_dev_localhost(request)


@app.middleware("http")
async def api_key_middleware(request: Request, call_next):
    path = request.url.path

    if _is_public_endpoint(path):
        return await call_next(request)

    # CORS preflight requests carry no application credentials. All actual
    # HTTP routes are protected by default, not just selected URL prefixes.
    if request.method == "OPTIONS":
        return await call_next(request)

    if not _auth_enabled(request):
        return await call_next(request)

    auth = request.headers.get("Authorization", "")
    has_bearer = auth.startswith("Bearer ")
    has_browser_cookie = bool(request.cookies.get("elara_access_token"))
    if has_bearer or has_browser_cookie:
        # A non-empty credential is not authentication: verify signature,
        # expiry, subject, role, revocation and cookie Origin protection.
        try:
            get_current_user(request)
        except (HTTPException, RuntimeError, ValueError):
            return JSONResponse(
                status_code=401,
                content={"error": "Unauthorized", "detail": "Invalid or missing credential"},
            )
        return await call_next(request)

    supplied_api_key = request.headers.get("X-API-Key", "")
    if _API_KEY and supplied_api_key:
        try:
            matches = hmac.compare_digest(
                supplied_api_key.encode("utf-8"),
                _API_KEY.encode("utf-8"),
            )
        except (AttributeError, UnicodeError):
            matches = False
        if matches:
            return await call_next(request)

    return JSONResponse(
        status_code=401,
        content={"error": "Unauthorized", "detail": "Invalid or missing credential"},
    )


# ---------------------------------------------------------------------------
# Audit Middleware — logs every request with identity, status, duration
# Registered AFTER api_key_middleware so it runs inside (after auth decision)
# ---------------------------------------------------------------------------
from elara.api.auth_routes import (
    _decode_access_token,
    validate_active_user_claims,
    get_current_identity,
    get_current_user,
)


@app.middleware("http")
async def audit_middleware(request: Request, call_next):
    """Log every HTTP request to the audit trail."""
    identity = get_current_identity(request)
    t0 = time.monotonic()
    status_code = 500
    try:
        response = await call_next(request)
        status_code = response.status_code
    except Exception as exc:
        status_code = getattr(exc, "status_code", 500)
        raise
    finally:
        duration_ms = round((time.monotonic() - t0) * 1000, 2)
        try:
            # Lazy import to avoid circular deps at module load
            from elara.log import get_audit_writer
            writer = get_audit_writer()
            writer.record(
                event_type="api_request",
                actor=identity or {"type": "public", "id": "", "session": "", "role": ""},
                action=f"{request.method} {request.url.path}",
                target=f"{request.method} {request.url.path} {request.url.query}",
                outcome={
                    "status_code": status_code,
                    "duration_ms": duration_ms,
                    "authenticated": (identity or {}).get("type") != "public",
                },
            )
        except Exception:
            # Audit must never break the API
            pass

    return response

# â”€â”€ Import and register task routes â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
# Module-level import is fine now that app is defined above.
# The task_routes module doesn't import from server directly.
from elara.api.task_routes import register_routes as register_task_routes  # noqa: E402
from elara.api.cell_routes import register_routes as register_cell_routes  # noqa: E402
from elara.api.memory_routes import register_routes as register_memory_routes  # noqa: E402
from elara.api.execution_routes import register_routes as register_execution_routes  # noqa: E402

register_task_routes(app, get_task_store, get_task_worker)  # noqa: E402
init_task_store()

# Phase 15 — new route modules (register system routes BEFORE cell routes
# so /v1/cells/health-scores isn't swallowed by /v1/cells/{cell_id})
from elara.api.auth_routes import register_routes as register_auth_routes  # noqa: E402
from elara.api.chat_routes import register_routes as register_chat_routes  # noqa: E402
register_chat_routes(app)  # noqa: E402
from elara.api.google_auth_routes import register_google_auth_routes  # noqa: E402
from elara.api.system_routes import register_routes as register_system_routes  # noqa: E402
from elara.api.agent_routes import register_routes as register_agent_routes  # noqa: E402
from elara.api.improvement_routes import register_routes as register_improvement_routes  # noqa: E402
from elara.api.skill_routes import register_routes as register_skill_routes  # noqa: E402
from elara.api.onboarding_consolidated import register_onboarding_routes  # noqa: E402
from elara.api.help_routes import register_help_routes  # noqa: E402


# Central family provider: only administrators may change shared credentials.
from elara.providers.account_config import CentralProviderConfigStore  # noqa: E402

_central_provider_store = CentralProviderConfigStore()
# Dedicated event buses are created only for authenticated account identities.
_account_event_buses = EventBusRegistry()


class CentralProviderRequest(BaseModel):
    provider: str = Field(min_length=1, max_length=32)
    config: dict[str, Any]


@app.get("/v1/admin/provider")
def list_central_provider(request: Request) -> dict[str, Any]:
    claims = get_current_user(request)
    if claims.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Administrator role required")
    return {"providers": _central_provider_store.list_providers()}


@app.put("/v1/admin/provider")
def set_central_provider(request: Request, body: CentralProviderRequest) -> dict[str, str]:
    claims = get_current_user(request)
    if claims.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Administrator role required")
    try:
        clean_config = dict(body.config)
        # Verification is server-owned: only the real provider test route may set it.
        clean_config.pop("_elara_connection_verified", None)
        _central_provider_store.set_provider(body.provider, clean_config)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    get_user_core.cache_clear()
    return {"message": "Central provider configuration saved"}


@app.delete("/v1/admin/provider/{provider}")
def delete_central_provider(request: Request, provider: str) -> dict[str, Any]:
    claims = get_current_user(request)
    if claims.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Administrator role required")
    try:
        deleted = _central_provider_store.delete_provider(provider)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    get_user_core.cache_clear()
    return {"deleted": deleted}

register_auth_routes(app)  # noqa: E402
register_google_auth_routes(app)  # noqa: E402
from elara.api.account_backup_routes import register_routes as register_account_backup_routes  # noqa: E402
register_account_backup_routes(app)  # noqa: E402
from elara.api.google_drive_backup_routes import register_routes as register_google_drive_backup_routes  # noqa: E402
register_google_drive_backup_routes(app)  # noqa: E402
from elara.api.central_provider_routes import register_routes as register_central_provider_routes  # noqa: E402
register_central_provider_routes(  # noqa: E402
    app,
    _central_provider_store,
    on_change=lambda: get_user_core.cache_clear(),
)
register_system_routes(app)  # noqa: E402
register_agent_routes(app, event_bus_registry=_account_event_buses)  # noqa: E402
register_improvement_routes(app)  # noqa: E402
register_skill_routes(app)  # noqa: E402
register_onboarding_routes(app)  # noqa: E402
register_help_routes(app)  # noqa: E402
from elara.api.whatsapp_account_routes import router as whatsapp_account_router  # noqa: E402
app.include_router(whatsapp_account_router)  # noqa: E402

register_cell_routes(app)  # noqa: E402
register_memory_routes(app)  # noqa: E402
register_execution_routes(app, get_task_store)  # noqa: E402


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=20000)
    task_type: str = Field(default="normal_chat", min_length=1)
    conversation_id: str | None = None


class ChatResponse(BaseModel):
    content: str
    provider: str
    conversation_id: str | None = None


@lru_cache(maxsize=1)
def get_core() -> ElaraCore:
    settings = ElaraSettings.from_environment()
    provider_router = create_provider_router(settings)

    return ElaraCore(
        settings=settings,
        provider_router=provider_router,
    )


@app.get("/health")
def health() -> dict[str, str]:
    return {
        "status": "ok",
        "service": "elara",
    }


@app.get("/status")
def status() -> dict[str, object]:
    settings = ElaraSettings.from_environment()
    ollama_status = "unreachable"
    magnitude_status = "unreachable"

    try:
        request = UrlRequest(
            f"{settings.ollama_url.rstrip('/')}/api/tags",
            method="GET",
        )
        with urlopen(request, timeout=3):
            ollama_status = "online"
    except (OSError, URLError):
        pass

    try:
        if settings.magnitude_url:
            request = UrlRequest(
                f"{settings.magnitude_url.rstrip('/')}/v1/models",
                method="GET",
            )
            with urlopen(request, timeout=3):
                magnitude_status = "online"
        else:
            magnitude_status = "skipped"
    except (OSError, URLError):
        pass

    core = None
    try:
        core = get_core()
    except Exception:
        # Core initialization failed (e.g. missing deps, invalid config).
        # Continue with a degraded partial status below.
        pass

    if core is not None:
        if ollama_status == "online":
            core.server_health_monitor.heartbeat()
        elif settings.default_provider == "ollama":
            core.server_health_monitor.report_failure("Ollama is unreachable")

        if magnitude_status == "online":
            core.server_health_monitor.heartbeat()
        elif settings.default_provider == "magnitude":
            core.server_health_monitor.report_failure("Magnitude is unreachable")

        monitoring = core.monitoring
    else:
        monitoring = None

    engine_name = "unknown"
    engine_version = "unknown"
    try:
        engine = get_engine()
        engine_name = engine.name
        engine_version = engine.version
    except Exception:
        pass

    return {
        "status": "online" if core is not None else "degraded",
        "service": "elara",
        "provider": settings.default_provider,
        "model": (
            settings.gemini_model
            if settings.default_provider == "gemini"
            else settings.default_model
        ),
        "ollama": ollama_status,
        "magnitude": magnitude_status,
        "visuals": {
            "ready": core is not None,
            "engine": {"name": engine_name, "version": engine_version},
        },
        # Expose aggregate health only. Alert messages can contain account
        # activity and must not be broadcast through a shared status endpoint.
        "monitoring": {
            "healthy": monitoring.healthy if monitoring is not None else False,
            "agent_healthy": monitoring.agent.healthy if monitoring is not None else False,
            "server_healthy": monitoring.server.healthy if monitoring is not None else False,
        },
    }


@lru_cache(maxsize=256)
def get_user_core(user_id: str) -> ElaraCore:
    """Return one isolated Core per authenticated user, using central provider config."""
    if not user_id or not user_id.strip():
        raise ValueError("Authenticated user identity is required")
    core = _central_provider_store.create_user_core(
        user_id,
        ElaraSettings.from_environment(),
        event_bus=_account_event_buses.for_owner(user_id),
    )
    # The core's JSON MemoryStore and the consent API share this account's
    # hashed workspace. Never allow API memory reads/writes without explicit
    # USER_APPROVED consent; the callback resolves the verified JWT subject.
    from elara.api.memory_routes import get_memory
    from elara.memory import MemoryLayer

    core.require_memory_consent = True
    core.memory_consent_checker = lambda: get_memory(user_id).check_consent(
        MemoryLayer.USER_APPROVED
    )
    return core


@app.post("/chat", response_model=ChatResponse)
def chat(request: ChatRequest, http_request: Request) -> ChatResponse:
    from elara.api.chat_routes import _store as conversation_store

    claims = get_current_user(http_request)
    authenticated_user_id = str(claims["sub"])
    conversation_id = request.conversation_id
    if conversation_id and conversation_store.get(authenticated_user_id, conversation_id) is None:
        raise HTTPException(status_code=404, detail="Conversation not found")

    message = request.message.strip()
    if not message:
        raise HTTPException(status_code=422, detail="Message must not be empty")

    verified_provider = any(
        (_central_provider_store.get_provider(name) or {}).get("_elara_connection_verified") is True
        for name in _central_provider_store.list_providers()
    )
    if not verified_provider:
        raise HTTPException(
            status_code=423,
            detail="ELARA setup is incomplete. An administrator must verify an AI provider before chat is available.",
        )
    if not conversation_id:
        conversation_id = conversation_store.create(authenticated_user_id)["id"]
    prior_messages = conversation_store.list_messages(
        authenticated_user_id, conversation_id
    ) or []
    conversation_store.append_message(
        authenticated_user_id, conversation_id, "user", message
    )
    history = [(item["role"], item["content"]) for item in prior_messages]
    process_kwargs = {
        "task_type": request.task_type.strip().lower(),
        "authenticated_user_id": authenticated_user_id,
        "authenticated_session_id": conversation_id,
        "conversation_history": history,
    }
    try:
        response = get_user_core(authenticated_user_id).process(
            message, **process_kwargs
        )
    except Exception as exc:
        logging.getLogger(__name__).exception("Chat provider request failed")
        raise HTTPException(
            status_code=503, detail="Chat provider temporarily unavailable"
        ) from exc

    conversation_store.append_message(
        authenticated_user_id, conversation_id, "assistant", response.content
    )
    return ChatResponse(
        content=response.content,
        provider=response.provider,
        conversation_id=conversation_id,
    )


def _websocket_identity(websocket: WebSocket) -> dict[str, Any] | None:
    """Validate a WebSocket bearer credential before accepting the connection.

    Browser sessions authenticate with the HttpOnly cookie. Query-string tokens
    are deliberately rejected because URLs are commonly captured by logs.
    """
    authorization = websocket.headers.get("authorization", "")
    token = (
        authorization[len("Bearer "):].strip()
        if authorization.startswith("Bearer ")
        else ""
    )
    if not token:
        token = websocket.cookies.get("elara_access_token", "")
    if not token:
        return None

    if websocket.cookies.get("elara_access_token") and not authorization:
        origin = websocket.headers.get("origin", "")
        host = websocket.headers.get("host", "").lower()
        from urllib.parse import urlparse
        parsed_origin = urlparse(origin)
        expected_scheme = "https" if websocket.url.scheme == "wss" else "http"
        if (
            not origin
            or parsed_origin.scheme != expected_scheme
            or parsed_origin.netloc.lower() != host
        ):
            return None

    try:
        claims = validate_active_user_claims(_decode_access_token(token))
    except (HTTPException, RuntimeError, ValueError):
        return None

    if not claims.get("sub") or not claims.get("role"):
        return None
    return claims


@app.websocket("/ws/live")
async def live(websocket: WebSocket) -> None:
    identity = _websocket_identity(websocket)
    if identity is None:
        await websocket.close(code=4401, reason="Authentication required")
        return
    await websocket.accept()

    try:
        # Live voice is Gemini-backed, but its credentials must come from the
        # centrally managed vault, never from process-wide environment secrets.
        # The user ID is used only to build a private settings/memory namespace.
        settings = _central_provider_store.build_user_settings(
            str(identity["sub"]),
            ElaraSettings.from_environment(),
        )
        if not settings.gemini_api_key:
            await websocket.send_json({
                "type": "error",
                "code": "GEMINI_NOT_CONFIGURED",
                "message": "Gemini Live is not configured by the ELARA administrator",
            })
            await websocket.close(code=1011)
            return

        from google import genai
        from google.genai import types

        client = genai.Client(api_key=settings.gemini_api_key)
        config = types.LiveConnectConfig(
            response_modalities=["AUDIO"],
            speech_config={"voice_config": {"prebuilt_voice_config": {"voice_name": "Kore"}}},
            system_instruction=(
                "You are ELARA. Reply in fluent, concise Roman Urdu. "
                "Use Latin script. Preserve code, commands, file paths and "
                "JSON exactly."
            ),
            input_audio_transcription=types.AudioTranscriptionConfig(),
            output_audio_transcription=types.AudioTranscriptionConfig(),
        )

        async with client.aio.live.connect(
            model=settings.gemini_live_model,
            config=config,
        ) as session:
            await websocket.send_json({
                "type": "session_ready",
                "provider": "gemini_live",
            })

            async def receive_client_messages() -> None:
                while True:
                    try:
                        message = await asyncio.wait_for(websocket.receive_json(), timeout=15)
                    except asyncio.TimeoutError:
                        if _websocket_identity(websocket) is None:
                            await websocket.close(code=4401, reason="Session revoked")
                            return
                        continue
                    if _websocket_identity(websocket) is None:
                        await websocket.close(code=4401, reason="Session revoked")
                        return
                    message_type = message.get("type")

                    if message_type == "text":
                        text = message.get("text")
                        if not isinstance(text, str) or not text.strip():
                            raise ValueError("Text input cannot be empty")
                        await session.send_client_content(
                            turns=types.Content(
                                role="user",
                                parts=[types.Part(text=text.strip())],
                            ),
                            turn_complete=True,
                        )
                    elif message_type == "audio":
                        encoded = message.get("data")
                        mime_type = message.get(
                            "mime_type",
                            "audio/pcm;rate=16000",
                        )
                        if not isinstance(encoded, str):
                            raise ValueError("Audio data must be base64 text")
                        import base64

                        await session.send_realtime_input(
                            audio=types.Blob(
                                data=base64.b64decode(encoded),
                                mime_type=mime_type,
                            )
                        )
                    elif message_type == "end":
                        return
                    else:
                        raise ValueError("Unsupported live message type")

            async def forward_server_messages() -> None:
                async for message in session.receive():
                    if message.data:
                        import base64

                        await websocket.send_json({
                            "type": "audio",
                            "mime_type": "audio/pcm;rate=24000",
                            "data": base64.b64encode(message.data).decode("ascii"),
                        })
                    if message.text:
                        await websocket.send_json({
                            "type": "text_delta",
                            "text": message.text,
                        })
                    if message.server_content and message.server_content.turn_complete:
                        await websocket.send_json({"type": "turn_complete"})

            import asyncio

            client_task = asyncio.create_task(receive_client_messages())
            server_task = asyncio.create_task(forward_server_messages())
            done, pending = await asyncio.wait(
                (client_task, server_task),
                return_when=asyncio.FIRST_COMPLETED,
            )
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
            for task in done:
                task.result()
    except WebSocketDisconnect:
        return
    except Exception as exc:
        try:
            error_text = str(exc)
            is_quota_error = any(
                marker in error_text.lower()
                for marker in ("resource_exhausted", "quota", "rate limit", "429")
            )
            await websocket.send_json({
                "type": "error",
                "code": "GEMINI_QUOTA_EXHAUSTED" if is_quota_error else "LIVE_SESSION_FAILED",
                "message": "The live voice session could not be completed. Please try again.",
            })
        except Exception:
            pass


# ---------------------------------------------------------------------------
# WebSocket /v1/live — streams log lines and cell events
# ---------------------------------------------------------------------------

class _LogBroadcaster:
    """Thread-safe broadcaster that pushes log lines and cell events to
    all connected WebSocket clients."""

    def __init__(self) -> None:
        self._clients: list[WebSocket] = []
        self._lock = asyncio.Lock()

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        async with self._lock:
            self._clients.append(websocket)

    async def disconnect(self, websocket: WebSocket) -> None:
        async with self._lock:
            if websocket in self._clients:
                self._clients.remove(websocket)

    async def broadcast(self, payload: dict[str, Any]) -> None:
        async with self._lock:
            dead = []
            for ws in self._clients:
                try:
                    await ws.send_json(payload)
                except Exception:
                    dead.append(ws)
            for ws in dead:
                self._clients.remove(ws)


log_broadcaster = _LogBroadcaster()


class _WebSocketLogHandler(logging.Handler):
    """Python logging handler that forwards each log record to the broadcaster."""

    def emit(self, record: logging.LogRecord) -> None:
        try:
            payload = {
                "type": "log",
                "level": record.levelname,
                "name": record.name,
                "message": record.getMessage(),
                "ts": datetime.now(timezone.utc).isoformat(),
            }
            asyncio.get_running_loop().create_task(
                log_broadcaster.broadcast(payload)
            )
        except RuntimeError:
            # No event loop (e.g. sync tests) — drop silently
            pass


# Attach the handler to the root elara logger so we capture everything
_root_logger = logging.getLogger("elara")
_root_logger.setLevel(logging.DEBUG)
_ws_handler = _WebSocketLogHandler()
_ws_handler.setLevel(logging.DEBUG)
_root_logger.addHandler(_ws_handler)


@app.websocket("/v1/live")
async def live_v1(websocket: WebSocket) -> None:
    """Authenticated WebSocket endpoint for log lines and cell events."""
    identity = _websocket_identity(websocket)
    if identity is None:
        await websocket.close(code=4401, reason="Authentication required")
        return
    # This stream contains process-wide logs; restrict it to admins until logs
    # can be safely partitioned by user.
    if identity.get("role") != "admin":
        await websocket.close(code=4403, reason="Administrator role required")
        return
    await log_broadcaster.connect(websocket)
    # Send a welcome message with current colony snapshot
    try:
        from elara.api.cell_routes import get_colony
        registry, _ = get_colony()
        cells = registry.list_all()
        await websocket.send_json({
            "type": "colony_snapshot",
            "cells": [
                {
                    "id": c.id,
                    "name": c.name,
                    "kind": c.kind,
                    "state": c.state.value,
                    "health": c.health(),
                }
                for c in cells
            ],
            "ts": datetime.now(timezone.utc).isoformat(),
        })
    except Exception:
        pass

    async def heartbeat() -> None:
        """Emit a periodic cell event to keep the stream alive."""
        while True:
            await asyncio.sleep(15)
            if _websocket_identity(websocket) is None:
                try:
                    await websocket.close(code=4401, reason="Session revoked")
                except Exception:
                    pass
                return
            try:
                from elara.api.cell_routes import get_colony
                registry, _ = get_colony()
                active = registry.list_active()
                await log_broadcaster.broadcast({
                    "type": "cell_event",
                    "event": "heartbeat",
                    "active_count": len(active),
                    "total_count": len(registry.list_all()),
                    "ts": datetime.now(timezone.utc).isoformat(),
                })
            except Exception:
                pass

    heartbeat_task = asyncio.create_task(heartbeat())

    try:
        while True:
            msg = await websocket.receive_text()
            if msg.strip().lower() == "ping":
                await websocket.send_text("pong")
    except WebSocketDisconnect:
        pass
    finally:
        heartbeat_task.cancel()
        await log_broadcaster.disconnect(websocket)

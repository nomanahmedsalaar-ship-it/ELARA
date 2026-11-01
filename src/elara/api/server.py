from functools import lru_cache
from urllib.error import URLError
from urllib.request import Request, urlopen

from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field

from elara.config import ElaraSettings
from elara.core import ElaraCore
from elara.providers import create_provider_router

# â”€â”€ Task engine store (initialized lazily) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
task_store = None
task_worker = None


def init_task_store(db_path: str = "data/tasks.db") -> None:
    """Initialize the task store. Call once at startup."""
    global task_store
    from elara.tasks.repository import TaskStore
    task_store = TaskStore(db_path=db_path)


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
    core = get_core()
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
        )
        task_worker.start()
    try:
        yield
    finally:
        if task_worker is not None:
            task_worker.stop()
            task_worker = None


app = FastAPI(
    title="ELARA API",
    version="0.1.0",
    lifespan=lifespan,
)

# â”€â”€ Import and register task routes â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
# Module-level import is fine now that app is defined above.
# The task_routes module doesn't import from server directly.
from elara.api.task_routes import register_routes  # noqa: E402

register_routes(app, get_task_store, get_task_worker)  # noqa: E402


class ChatRequest(BaseModel):
    message: str = Field(min_length=1)
    task_type: str = Field(default="normal_chat", min_length=1)


class ChatResponse(BaseModel):
    content: str
    provider: str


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
        request = Request(
            f"{settings.ollama_url.rstrip('/')}/api/tags",
            method="GET",
        )
        with urlopen(request, timeout=3):
            ollama_status = "online"
    except (OSError, URLError):
        pass

    try:
        if settings.magnitude_url:
            request = Request(
                f"{settings.magnitude_url.rstrip('/')}/v1/models",
                method="GET",
            )
            with urlopen(request, timeout=3):
                magnitude_status = "online"
        else:
            magnitude_status = "skipped"
    except (OSError, URLError):
        pass

    core = get_core()

    if ollama_status == "online":
        core.server_health_monitor.heartbeat()
    elif settings.default_provider == "ollama":
        core.server_health_monitor.report_failure(
            "Ollama is unreachable"
        )

    if magnitude_status == "online":
        core.server_health_monitor.heartbeat()
    elif settings.default_provider == "magnitude":
        core.server_health_monitor.report_failure(
            "Magnitude is unreachable"
        )

    monitoring = core.monitoring

    return {
        "status": "online",
        "service": "elara",
        "provider": settings.default_provider,
        "model": (
            settings.gemini_model
            if settings.default_provider == "gemini"
            else settings.default_model
        ),
        "ollama": ollama_status,
        "magnitude": magnitude_status,
        "monitoring": {
            "healthy": monitoring.healthy,
            "agent_healthy": monitoring.agent.healthy,
            "server_healthy": monitoring.server.healthy,
            "latest_alert": monitoring.latest_alert,
            "alerts": monitoring.alerts,
        },
    }


@app.post("/chat", response_model=ChatResponse)
def chat(request: ChatRequest) -> ChatResponse:
    response = get_core().process(
        request.message.strip(),
        task_type=request.task_type.strip().lower(),
    )

    return ChatResponse(
        content=response.content,
        provider=response.provider,
    )


@app.websocket("/ws/live")
async def live(websocket: WebSocket) -> None:
    await websocket.accept()
    settings = ElaraSettings.from_environment()

    if not settings.gemini_api_key:
        await websocket.send_json({
            "type": "error",
            "code": "GEMINI_NOT_CONFIGURED",
            "message": "Gemini API key is not configured",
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

    try:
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
                    message = await websocket.receive_json()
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

            await asyncio.gather(
                receive_client_messages(),
                forward_server_messages(),
            )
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
                "message": error_text,
            })
        except Exception:
            pass

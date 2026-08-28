from functools import lru_cache
from urllib.error import URLError
from urllib.request import Request, urlopen

from fastapi import FastAPI
from pydantic import BaseModel, Field

from elara.config import ElaraSettings
from elara.core import ElaraCore
from elara.providers import create_provider_router


app = FastAPI(
    title="ELARA API",
    version="0.1.0",
)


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

    try:
        request = Request(
            f"{settings.ollama_url.rstrip('/')}/api/tags",
            method="GET",
        )
        with urlopen(request, timeout=3):
            ollama_status = "online"
    except (OSError, URLError):
        pass

    return {
        "status": "online",
        "service": "elara",
        "provider": settings.default_provider,
        "model": settings.default_model,
        "ollama": ollama_status,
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

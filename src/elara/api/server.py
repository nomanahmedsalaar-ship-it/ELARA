from functools import lru_cache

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


@app.post("/chat", response_model=ChatResponse)
def chat(request: ChatRequest) -> ChatResponse:
    response = get_core().process(request.message.strip())

    return ChatResponse(
        content=response.content,
        provider=response.provider,
    )

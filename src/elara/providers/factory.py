from elara.brain import BrainProvider
from elara.config import ElaraSettings
from elara.providers.freellm import FreeLLMAPIProvider
from elara.providers.gemini import GeminiProvider
from elara.providers.magnitude import MagnitudeProvider
from elara.providers.ollama import OllamaProvider
from elara.providers.router import AIProviderRouter


def _validate_provider_availability(provider: str, settings: ElaraSettings) -> bool:
    """Check if a provider has all required configuration."""
    if provider == "freellm":
        return bool(settings.freellm_base_url and settings.freellm_model)
    if provider == "magnitude":
        return bool(settings.magnitude_url)
    if provider == "ollama":
        return True  # ollama always available (may fail at runtime)
    if provider == "gemini":
        return bool(settings.gemini_api_key)
    return False


def create_provider_router(
    settings: ElaraSettings,
) -> AIProviderRouter:
    providers: dict[str, BrainProvider] = {}

    if settings.freellm_base_url and settings.freellm_model:
        providers["freellm"] = FreeLLMAPIProvider(settings)

    if settings.magnitude_url:
        providers["magnitude"] = MagnitudeProvider(settings)

    providers["ollama"] = OllamaProvider(settings)

    if settings.gemini_api_key:
        providers["gemini"] = GeminiProvider(settings)

    # Determine default provider:
    # 1. If explicitly configured via default_provider, validate it's available
    # 2. Otherwise auto-detect: freellm > magnitude > ollama > gemini
    if settings.default_provider:
        if settings.default_provider not in providers:
            raise ValueError(f"Unknown default AI provider: {settings.default_provider}")
        if not _validate_provider_availability(settings.default_provider, settings):
            raise ValueError(f"Unknown default AI provider: {settings.default_provider}")
        default = settings.default_provider
    else:
        default = (
            "freellm"
            if "freellm" in providers
            else ("magnitude" if "magnitude" in providers else "ollama")
        )

    return AIProviderRouter(
        providers=providers,
        default_provider=default,
        task_providers={
            "tool_execution": default,
            "developer_task": default,
            "private_task": default,
            "agent_task": default,
            "voice_chat": "gemini" if "gemini" in providers else default,
        },
        fallback_providers={
            "normal_chat": "ollama",
            "voice_chat": "ollama",
        },
    )

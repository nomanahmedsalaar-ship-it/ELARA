from elara.brain import BrainProvider
from elara.config import ElaraSettings
from elara.providers.freellm import FreeLLMAPIProvider
from elara.providers.gemini import GeminiProvider
from elara.providers.magnitude import MagnitudeProvider
from elara.providers.ollama import OllamaProvider
from elara.providers.router import AIProviderRouter


def create_provider_router(settings: ElaraSettings) -> AIProviderRouter:
    """Build a router only when an explicit primary provider is configured.

    Ollama is registered only when explicitly selected as the fallback. It is
    never auto-selected as primary, and no cloud provider is silently preferred.
    """
    providers: dict[str, BrainProvider] = {}

    if settings.freellm_base_url and settings.freellm_model:
        providers["freellm"] = FreeLLMAPIProvider(settings)

    if settings.magnitude_url:
        providers["magnitude"] = MagnitudeProvider(settings)

    if settings.gemini_api_key:
        providers["gemini"] = GeminiProvider(settings)

    primary = (
        (settings.primary_provider or settings.default_provider or "")
        .strip()
        .lower()
    )
    fallback = (settings.fallback_provider or "").strip().lower()

    if not primary:
        raise ValueError(
            "No primary AI provider is configured. Ask the household Admin to select one."
        )
    if primary == "ollama":
        raise ValueError(
            "Ollama is a backup provider and cannot be selected as the primary provider."
        )
    if primary not in providers:
        raise ValueError(f"Configured primary AI provider is unavailable: {primary}")

    if fallback:
        if fallback == primary:
            raise ValueError("Primary and fallback AI providers must be different.")
        if fallback == "ollama":
            if not settings.default_model:
                raise ValueError(
                    "Ollama fallback requires an explicitly configured local model."
                )
            providers["ollama"] = OllamaProvider(settings)
        elif fallback not in providers:
            raise ValueError(f"Configured fallback AI provider is unavailable: {fallback}")

    task_types = (
        "tool_execution",
        "developer_task",
        "private_task",
        "agent_task",
        "voice_chat",
    )
    task_providers = {task: primary for task in task_types}
    fallback_providers = (
        {task: fallback for task in task_types} if fallback else {}
    )

    return AIProviderRouter(
        providers=providers,
        default_provider=primary,
        task_providers=task_providers,
        fallback_providers=fallback_providers,
    )

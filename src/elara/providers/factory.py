from elara.brain import BrainProvider
from elara.config import ElaraSettings
from elara.providers.freellm import FreeLLMAPIProvider
from elara.providers.gemini import GeminiProvider
from elara.providers.magnitude import MagnitudeProvider
from elara.providers.ollama import OllamaProvider
from elara.providers.router import AIProviderRouter


def create_provider_router(settings: ElaraSettings) -> AIProviderRouter:
    """Build ELARA with its mandatory local Ollama brain as the primary provider.

    Cloud providers are optional and are never selected implicitly. A cloud
    fallback is used only when explicitly configured by the administrator.
    """
    providers: dict[str, BrainProvider] = {}

    primary = (
        (settings.primary_provider or settings.default_provider or "ollama")
        .strip()
        .lower()
    )
    fallback = (settings.fallback_provider or "").strip().lower()

    if settings.default_model:
        providers["ollama"] = OllamaProvider(settings)

    if settings.freellm_base_url and settings.freellm_model:
        providers["freellm"] = FreeLLMAPIProvider(settings)
    if settings.magnitude_url:
        providers["magnitude"] = MagnitudeProvider(settings)
    if settings.gemini_api_key:
        providers["gemini"] = GeminiProvider(settings)

    if primary != "ollama" and primary not in providers:
        raise ValueError(f"Configured primary AI provider is unavailable: {primary}")
    if primary == "ollama" and "ollama" not in providers:
        raise ValueError(
            "ELARA's local brain is not configured. Install Ollama and pull the required model."
        )

    if fallback:
        if fallback == primary:
            raise ValueError("Primary and fallback AI providers must be different.")
        if fallback not in providers:
            raise ValueError(f"Configured fallback AI provider is unavailable: {fallback}")

    task_types = (
        "tool_execution",
        "developer_task",
        "private_task",
        "agent_task",
        "voice_chat",
        "normal_chat",
    )
    task_providers = {task: primary for task in task_types}
    fallback_providers = {task: fallback for task in task_types} if fallback else {}

    return AIProviderRouter(
        providers=providers,
        default_provider=primary,
        task_providers=task_providers,
        fallback_providers=fallback_providers,
    )

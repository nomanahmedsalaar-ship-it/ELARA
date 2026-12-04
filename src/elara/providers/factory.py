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
        return bool(settings.default_model)
    if provider == "gemini":
        return bool(settings.gemini_api_key)
    return False


def create_provider_router(settings: ElaraSettings) -> AIProviderRouter:
    """Build the configured provider router with safe task fallbacks."""
    providers: dict[str, BrainProvider] = {}

    if settings.freellm_base_url and settings.freellm_model:
        providers["freellm"] = FreeLLMAPIProvider(settings)

    if settings.magnitude_url:
        providers["magnitude"] = MagnitudeProvider(settings)

    # Register Ollama only when a model is configured; an unconfigured
    # provider should not be selected and fail later during a conversation.
    if settings.default_model:
        providers["ollama"] = OllamaProvider(settings)

    if settings.gemini_api_key:
        providers["gemini"] = GeminiProvider(settings)

    if settings.default_provider:
        default = settings.default_provider.strip().lower()
        if default not in providers or not _validate_provider_availability(default, settings):
            raise ValueError(
                f"Configured default AI provider '{default}' is unavailable. "
                "Configure its credentials/model or choose another provider."
            )
    else:
        default = next(
            (name for name in ("freellm", "magnitude", "ollama", "gemini") if name in providers),
            "",
        )

    if not default:
        raise ValueError(
            "No AI provider is configured. Configure FreeLLMAPI, Magnitude, "
            "Ollama with a model, or Gemini with an API key."
        )

    task_providers = {
        "tool_execution": default,
        "developer_task": default,
        "private_task": default,
        "agent_task": default,
        "voice_chat": "gemini" if "gemini" in providers else default,
    }
    # When a task is routed to a non-default provider, recover through the
    # configured default provider if the preferred provider is unavailable.
    fallback_providers = {
        task: default
        for task, selected in task_providers.items()
        if selected != default
    }

    return AIProviderRouter(
        providers=providers,
        default_provider=default,
        task_providers=task_providers,
        fallback_providers=fallback_providers,
    )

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
        return True  # Ollama can be configured after first-run installation.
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

    # Keep Ollama available as the local first-run default. A missing model
    # produces a clear provider error when the user actually sends a prompt.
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
            "ollama",
        )

    task_providers = {
        "tool_execution": default,
        "developer_task": default,
        "private_task": default,
        "agent_task": default,
        "voice_chat": "gemini" if "gemini" in providers else default,
    }
    # If a task prefers a non-default provider, retry through the default
    # provider after a transient outage or provider-side error.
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

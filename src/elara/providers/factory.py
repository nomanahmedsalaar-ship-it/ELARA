from elara.config import ElaraSettings
from elara.providers.gemini import GeminiProvider
from elara.providers.ollama import OllamaProvider
from elara.providers.router import AIProviderRouter


def create_provider_router(
    settings: ElaraSettings,
) -> AIProviderRouter:
    providers = {
        "ollama": OllamaProvider(settings),
    }

    if settings.gemini_api_key:
        providers["gemini"] = GeminiProvider(settings)

    return AIProviderRouter(
        providers=providers,
        default_provider=settings.default_provider,
    )

import asyncio
from collections.abc import AsyncIterator

from elara.brain import BrainProvider, BrainRequest, BrainResponse


class AIProviderRouter(BrainProvider):
    def __init__(
        self,
        providers: dict[str, BrainProvider] | None = None,
        default_provider: str = "",
        task_providers: dict[str, str] | None = None,
        fallback_providers: dict[str, str] | None = None,
    ) -> None:
        self._providers = {
            name.strip().lower(): provider
            for name, provider in (providers or {}).items()
            if name.strip()
        }
        self._default_provider = default_provider.strip().lower()
        self._task_providers = {
            task.strip().lower(): provider.strip().lower()
            for task, provider in (task_providers or {}).items()
            if task.strip() and provider.strip()
        }
        self._fallback_providers = {
            task.strip().lower(): provider.strip().lower()
            for task, provider in (fallback_providers or {}).items()
            if task.strip() and provider.strip()
        }

        if self._default_provider and self._default_provider not in self._providers:
            raise ValueError(
                f"Unknown default AI provider: {self._default_provider}"
            )

    def register(
        self,
        name: str,
        provider: BrainProvider,
    ) -> None:
        normalized_name = name.strip().lower()

        if not normalized_name:
            raise ValueError("Provider name cannot be empty")

        self._providers[normalized_name] = provider

    def get(self, name: str) -> BrainProvider:
        normalized_name = name.strip().lower()

        if not normalized_name:
            raise ValueError("Provider name cannot be empty")

        try:
            return self._providers[normalized_name]
        except KeyError as exc:
            raise ValueError(
                f"Unknown AI provider: {normalized_name}"
            ) from exc

    def set_default(self, name: str) -> None:
        normalized_name = name.strip().lower()

        self.get(normalized_name)
        self._default_provider = normalized_name

    @property
    def default_provider(self) -> str:
        return self._default_provider

    def providers(self) -> list[str]:
        return sorted(self._providers)

    def _select_provider(
        self,
        request: BrainRequest,
        provider: str | None,
    ) -> str:
        provider_name = (
            provider.strip().lower()
            if provider is not None
            else self._task_providers.get(
                request.task_type.strip().lower(),
                self._default_provider,
            )
        )
        if not provider_name:
            raise ValueError("No AI provider selected")
        return provider_name

    def generate(
        self,
        request: BrainRequest,
        provider: str | None = None,
    ) -> BrainResponse:
        provider_name = self._select_provider(request, provider)

        try:
            response = self.get(provider_name).generate(request)
        except Exception:
            fallback_name = self._fallback_providers.get(
                request.task_type.strip().lower()
            )

            if provider is not None or fallback_name is None:
                raise

            response = self.get(fallback_name).generate(request)

        return response

    async def generate_stream(
        self,
        request: BrainRequest,
        provider: str | None = None,
        cancel_event: asyncio.Event | None = None,
    ) -> AsyncIterator[str]:
        """Stream from the selected provider with safe pre-output fallback.

        A fallback is attempted only when the selected provider fails before
        emitting any content. Once a chunk has reached the caller, switching
        providers could duplicate or corrupt the assistant response.
        """
        provider_name = self._select_provider(request, provider)
        selected = self.get(provider_name)
        fallback_name = self._fallback_providers.get(
            request.task_type.strip().lower()
        )
        emitted = False

        try:
            async for chunk in selected.generate_stream(request, cancel_event):
                if cancel_event is not None and cancel_event.is_set():
                    raise asyncio.CancelledError
                if not isinstance(chunk, str):
                    raise TypeError("Provider stream chunks must be strings")
                if chunk:
                    emitted = True
                    yield chunk
        except asyncio.CancelledError:
            raise
        except Exception:
            if provider is not None or fallback_name is None or emitted:
                raise
            fallback = self.get(fallback_name)
            async for chunk in fallback.generate_stream(request, cancel_event):
                if cancel_event is not None and cancel_event.is_set():
                    raise asyncio.CancelledError
                if not isinstance(chunk, str):
                    raise TypeError("Provider stream chunks must be strings")
                if chunk:
                    yield chunk

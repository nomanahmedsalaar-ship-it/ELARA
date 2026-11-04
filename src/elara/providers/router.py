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

    def generate(
        self,
        request: BrainRequest,
        provider: str | None = None,
    ) -> BrainResponse:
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

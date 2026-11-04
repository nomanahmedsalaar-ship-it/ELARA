from elara.config import ElaraSettings
from elara.core import ElaraCore
from elara.providers import create_provider_router


def main() -> None:
    settings = ElaraSettings.from_environment()
    provider_router = create_provider_router(settings)

    elara = ElaraCore(
        settings=settings,
        provider_router=provider_router,
    )

    elara.start()

    print()
    print("ELARA READY. Type 'exit' to quit.")
    print()

    while True:
        try:
            message = input("You: ")
        except (EOFError, KeyboardInterrupt):
            print()
            break

        if message.strip().lower() in {"exit", "quit"}:
            break

        if not message.strip():
            continue

        try:
            response = elara.process(message)
            print(f"ELARA: {response.content}")
            print()
        except Exception as exc:
            print(f"ELARA ERROR: {exc}")
            print()

    elara.stop()


if __name__ == "__main__":
    main()

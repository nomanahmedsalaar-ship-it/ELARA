import argparse

from .controller import BootstrapController


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m elara.bootstrap",
        description="ELARA autonomous bootstrap system",
    )

    parser.add_argument(
        "--device-name",
        default="ELARA Phone",
        help="Device name for registration",
    )

    parser.add_argument(
        "--device-type",
        default="phone",
        help="Device type",
    )

    parser.add_argument(
        "--ollama-url",
        default="http://127.0.0.1:11434",
        help="Ollama server URL",
    )

    parser.add_argument(
        "--magnitude-url",
        default="http://127.0.0.1:11435",
        help="Magnitude server URL",
    )

    parser.add_argument(
        "--install-model",
        action="store_true",
        help="Install the selected model if it is missing",
    )

    parser.add_argument(
        "--provision-dependencies",
        action="store_true",
        help="Install or repair declared Python dependencies",
    )

    parser.add_argument(
        "--state-path",
        default="data/bootstrap_state.json",
        help="Path for persistent bootstrap state",
    )

    return parser


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    print("\n===== ELARA BOOTSTRAP =====")

    controller = BootstrapController(
        ollama_url=args.ollama_url,
        magnitude_url=args.magnitude_url,
        state_path=args.state_path,
    )

    run = controller.run(
        device_name=args.device_name,
        device_type=args.device_type,
        install_model=args.install_model,
        provision_dependencies=args.provision_dependencies,
    )

    result = run.result

    print(f"\nStage: {result.stage.value}")
    print(f"Success: {result.success}")

    if result.environment:
        print(f"OS: {result.environment.os_name}")
        print(f"Architecture: {result.environment.architecture}")

    if result.hardware:
        print(f"CPU: {result.hardware.cpu_model}")
        print(f"RAM: {result.hardware.ram_gb} GB")
        print(f"GPU: {result.hardware.gpu_model}")
        print(f"VRAM: {result.hardware.gpu_vram_gb} GB")

    if result.model:
        print(f"Selected model: {result.model.model_name}")

    if result.error:
        print(f"Error: {result.error}")

    if run.state.ready_for_command:
        print("\n================================")
        print("       READY FOR COMMAND")
        print("================================")
        return 0

    print("\nBootstrap is not ready.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

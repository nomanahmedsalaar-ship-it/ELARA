from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def test_macos_installer_bootstraps_homebrew_before_package_detection():
    script = (ROOT / "install.sh").read_text(encoding="utf-8")
    main = script.split("main() {", 1)[1].split("\n}", 1)[0]

    assert "ensure_homebrew() {" in script
    assert "https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh" in script
    assert 'eval "$(/opt/homebrew/bin/brew shellenv)"' in script
    assert 'eval "$(/usr/local/bin/brew shellenv)"' in script
    assert main.index("ensure_homebrew") < main.index("detect_package_manager")


def test_unix_installer_installs_dependencies_before_python_detection():
    script = (ROOT / "install.sh").read_text(encoding="utf-8")
    main = script.split("main() {", 1)[1].split("\n}", 1)[0]

    assert main.index("install_system_deps") < main.index("find_python")


def test_installer_help_documents_actual_default_install_path_and_update_command():
    script = (ROOT / "install.sh").read_text(encoding="utf-8")

    assert 'INSTALL_DIR="${ELARA_INSTALL_DIR:-$HOME/.local/opt/elara}"' in script
    assert "default: ~/.local/opt/elara" in script
    assert "elara update  (or re-run this installer)" not in script


def test_update_documentation_matches_safe_current_update_behavior():
    docs = (ROOT / "docs" / "installation.md").read_text(encoding="utf-8")
    installer = (ROOT / "install.sh").read_text(encoding="utf-8")

    assert "Automatic in-place updates are **not available yet**" in docs
    assert "elara update --check" in docs
    assert "elara update --check (read-only; applying updates is not available yet)" in installer
    assert "do not rerun the installer over an existing installation" in docs.lower()



def test_installer_summary_uses_platform_specific_persistent_data_directory():
    script = (ROOT / "install.sh").read_text(encoding="utf-8")

    assert "get_data_dir() {" in script
    assert 'if [[ -n "${ELARA_DATA_DIR:-}" ]]; then' in script
    assert '$HOME/Library/Application Support/ELARA' in script
    assert '"$XDG_DATA_HOME/elara"' in script
    assert '"$HOME/.local/share/elara"' in script
    assert 'data_dir="$(get_data_dir)"' in script
    assert '${BOLD}Data Directory:${NC} $data_dir' in script
    assert '${BOLD}Logs:${NC}           $data_dir/logs/' in script

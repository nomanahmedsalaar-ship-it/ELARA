#!/usr/bin/env bash
# ELARA One-Line Installer
# Usage: curl -fsSL https://raw.githubusercontent.com/nomanahmedsalaar-ship-it/ELARA/main/install.sh | bash
#        curl -fsSL ... | bash -s -- --help
#        curl -fsSL ... | bash -s -- --uninstall
#        curl -fsSL ... | bash -s -- --yes --with-voice --with-vision

set -euo pipefail

on_error() {
    local status="$1"
    local line="$2"
    printf "[ERROR] Installer failed at line %s (exit %s). Re-run with --verbose for diagnostics.\\n" "$line" "$status" >&2
    exit "$status"
}
trap 'on_error "$?" "${BASH_LINENO[0]}"' ERR

# ============================================================================
# CONFIGURATION
# ============================================================================
REPO_OWNER="nomanahmedsalaar-ship-it"
REPO_NAME="ELARA"
REPO_BRANCH="main"
INSTALL_DIR="${ELARA_INSTALL_DIR:-$HOME/.local/opt/elara}"
BIN_DIR="${ELARA_BIN_DIR:-$HOME/.local/bin}"
PYTHON_MIN_VERSION="3.12.3"
GITHUB_RAW="https://raw.githubusercontent.com/${REPO_OWNER}/${REPO_NAME}/${REPO_BRANCH}"

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
CYAN='\033[0;36m'
BOLD='\033[1m'
NC='\033[0m' # No Color

# Flags
ASSUME_YES=false
WITH_VOICE=false
WITH_VISION=false
UNINSTALL=false
QUIET=false
VERBOSE=false
SKIP_SYSTEM_DEPS=false
SKIP_SHELL_RC=false

# ============================================================================
# HELPERS
# ============================================================================
log() { [[ "$QUIET" != true ]] && echo -e "${BLUE}[INFO]${NC} $*"; }
ok() { [[ "$QUIET" != true ]] && echo -e "${GREEN}[OK]${NC} $*"; }
warn() { [[ "$QUIET" != true ]] && echo -e "${YELLOW}[WARN]${NC} $*"; }
err() { echo -e "${RED}[ERROR]${NC} $*" >&2; }
die() { err "$*"; exit 1; }
verbose() { if [[ "$VERBOSE" == true ]]; then echo -e "${CYAN}[DEBUG]${NC} $*"; fi; return 0; }

confirm() {
    [[ "$ASSUME_YES" == true ]] && return 0
    read -rp "$(echo -e "${YELLOW}[?]${NC} $* [y/N]: ")" reply
    [[ "$reply" =~ ^[Yy]$ ]]
}

print_banner() {
    cat <<'EOF'
╔══════════════════════════════════════════════════════════════╗
║                                                              ║
║    ███████╗██╗   ██╗██████╗ ███████╗██████╗ ███████╗██████╗  ║
║    ██╔════╝██║   ██║██╔══██╗██╔════╝██╔══██╗██╔════╝██╔══██╗ ║
║    ███████╗██║   ██║██████╔╝█████╗  ██████╔╝█████╗  ██████╔╝ ║
║    ╚════██║██║   ██║██╔═══╝ ██╔═══╝ ██╔══██╗██╔═══╝ ██╔══██╗ ║
║    ███████║╚██████╔╝██║     ███████╗██║  ██║███████╗██║  ██║ ║
║    ╚══════╝ ╚═════╝ ╚═╝     ╚══════╝╚═╝  ╚═╝╚══════╝╚═╝  ╚═╝ ║
║                                                              ║
║                    AI Assistant Platform                     ║
║                                                              ║
╚══════════════════════════════════════════════════════════════╝
EOF
}

print_usage() {
    cat <<EOF
Usage: curl -fsSL $GITHUB_RAW/install.sh | bash [options]

Options:
    --yes                 Non-interactive (assume yes to all prompts)
    --with-voice          Install WhatsApp voice-note STT/TTS and Piper voice models
    --with-vision         Install Tesseract OCR
    --skip-system-deps    Skip system package installation (assume deps present)
    --skip-shell-rc       Don't modify shell RC files
    --uninstall           Remove ELARA installation
    --quiet               Suppress info logs
    --verbose             Enable debug output
    --install-dir DIR     Custom install directory (default: ~/.local/share/elara)
    --bin-dir DIR         Custom bin directory (default: ~/.local/bin)
    --branch BRANCH       Git branch to install (default: main)
    --help                Show this help

Environment Variables:
    ELARA_INSTALL_DIR     Override install directory
    ELARA_BIN_DIR         Override bin directory
    ELARA_PYTHON          Python executable to use (default: python3)

Examples:
    # Standard install
    curl -fsSL $GITHUB_RAW/install.sh | bash

    # Non-interactive with voice + vision
    curl -fsSL $GITHUB_RAW/install.sh | bash -s -- --yes --with-voice --with-vision

    # Custom location
    curl -fsSL $GITHUB_RAW/install.sh | bash -s -- --install-dir ~/elara --bin-dir ~/bin

    # Uninstall
    curl -fsSL $GITHUB_RAW/install.sh | bash -s -- --uninstall
EOF
}

# ============================================================================
# ARGUMENT PARSING
# ============================================================================
parse_args() {
    while [[ $# -gt 0 ]]; do
        case $1 in
            --yes) ASSUME_YES=true ;;
            --with-voice) WITH_VOICE=true ;;
            --with-vision) WITH_VISION=true ;;
            --skip-system-deps) SKIP_SYSTEM_DEPS=true ;;
            --skip-shell-rc) SKIP_SHELL_RC=true ;;
            --uninstall) UNINSTALL=true ;;
            --quiet) QUIET=true ;;
            --verbose) VERBOSE=true ;;
            --install-dir) INSTALL_DIR="$2"; shift ;;
            --bin-dir) BIN_DIR="$2"; shift ;;
            --branch) REPO_BRANCH="$2"; GITHUB_RAW="https://raw.githubusercontent.com/${REPO_OWNER}/${REPO_NAME}/${REPO_BRANCH}"; shift ;;
            --help) print_usage; exit 0 ;;
            *) die "Unknown option: $1. Use --help for usage." ;;
        esac
        shift
    done
}

# ============================================================================
# OS DETECTION
# ============================================================================
detect_os() {
    case "$(uname -s)" in
        Linux*) OS="linux" ;;
        Darwin*) OS="macos" ;;
        CYGWIN*|MINGW*|MSYS*) OS="windows" ;;
        *) die "Unsupported OS: $(uname -s)" ;;
    esac
    ARCH="$(uname -m)"
    verbose "Detected OS: $OS, Arch: $ARCH"
}

detect_package_manager() {
    case "$OS" in
        linux)
            if command -v apt-get >/dev/null; then PM="apt"
            elif command -v dnf >/dev/null; then PM="dnf"
            elif command -v pacman >/dev/null; then PM="pacman"
            elif command -v zypper >/dev/null; then PM="zypper"
            elif command -v apk >/dev/null; then PM="apk"
            else PM="unknown"
            fi
            ;;
        macos)
            if command -v brew >/dev/null; then PM="brew"
            else PM="unknown"
            fi
            ;;
        windows)
            PM="choco"
            ;;
    esac
    verbose "Package manager: $PM"
}

# ============================================================================
# PYTHON DETECTION
# ============================================================================
find_python() {
    local candidate
    if [[ -n "${ELARA_PYTHON:-}" ]]; then
        candidate="$ELARA_PYTHON"
        command -v "$candidate" >/dev/null 2>&1 || die "Configured Python executable not found: $candidate"
        "$candidate" -c 'import sys; raise SystemExit(0 if (3, 12, 3) <= sys.version_info < (4, 0) else 1)' \
            || die "Python >= $PYTHON_MIN_VERSION required; found: $("$candidate" --version 2>&1)"
        PYTHON="$candidate"
    else
        for candidate in python3.15 python3.14 python3.13 python3.12 python3 python; do
            if command -v "$candidate" >/dev/null 2>&1 && \
                "$candidate" -c 'import sys; raise SystemExit(0 if (3, 12, 3) <= sys.version_info < (4, 0) else 1)' 2>/dev/null; then
                PYTHON="$candidate"
                break
            fi
        done
    fi
    [[ -n "${PYTHON:-}" ]] || die "Python >= $PYTHON_MIN_VERSION not found. Install Python $PYTHON_MIN_VERSION or newer."
    ok "Using Python: $("$PYTHON" --version 2>&1)"
}

# ============================================================================
# SYSTEM DEPENDENCIES
# ============================================================================
install_system_deps() {
    [[ "$SKIP_SYSTEM_DEPS" == true ]] && { log "Skipping system dependencies"; return; }
    [[ "$OS" == "windows" ]] && { log "Windows: use install.ps1 for system deps"; return; }

    log "Installing system dependencies via $PM..."

    # Optional package names are intentionally expanded as separate arguments.
    # shellcheck disable=SC2046
    case "$PM" in
        apt)
            sudo apt-get update -qq
            local packages=(git curl python3 python3-venv python3-pip build-essential libssl-dev libffi-dev python3-dev pkg-config)
            [[ "$WITH_VISION" == true ]] && packages+=(tesseract-ocr)
            [[ "$WITH_VOICE" == true ]] && packages+=(libasound2-dev)
            sudo apt-get install -y -qq "${packages[@]}"
            ;;
        dnf)
            local packages=(git curl python3 python3-pip gcc gcc-c++ make openssl-devel libffi-devel python3-devel pkgconfig)
            [[ "$WITH_VISION" == true ]] && packages+=(tesseract)
            [[ "$WITH_VOICE" == true ]] && packages+=(alsa-lib-devel)
            sudo dnf install -y "${packages[@]}"
            ;;
        pacman)
            local packages=(git curl python python-pip base-devel openssl libffi pkgconf)
            [[ "$WITH_VISION" == true ]] && packages+=(tesseract)
            [[ "$WITH_VOICE" == true ]] && packages+=(alsa-lib)
            sudo pacman -S --noconfirm --needed "${packages[@]}"
            ;;
        brew)
            local packages=(git python)
            [[ "$WITH_VISION" == true ]] && packages+=(tesseract)
            [[ "$WITH_VOICE" == true ]] && packages+=(portaudio)
            brew install "${packages[@]}"
            ;;
        apk)
            local packages=(git curl python3 py3-pip build-base openssl-dev libffi-dev python3-dev pkgconfig)
            [[ "$WITH_VISION" == true ]] && packages+=(tesseract-ocr)
            [[ "$WITH_VOICE" == true ]] && packages+=(alsa-lib-dev)
            apk add --no-cache "${packages[@]}"
            ;;
        *)
            warn "Unknown package manager. Please install manually: git, python3, python3-venv, build tools"
            if [[ "$WITH_VISION" == true ]]; then warn "Also install: tesseract-ocr"; fi
            if [[ "$WITH_VOICE" == true ]]; then warn "Also install: portaudio/alsa dev headers"; fi
            ;;
    esac
    ok "System dependencies installed"
}

# ============================================================================
# INSTALLATION
# ============================================================================
clone_repo() {
    log "Cloning ELARA to $INSTALL_DIR..."
    mkdir -p "$(dirname "$INSTALL_DIR")"
    
    if [[ -e "$INSTALL_DIR" ]]; then
        die "An installation path already exists at $INSTALL_DIR. In-place updates are disabled until transactional backup, verification, and rollback are available. No existing files were changed. Use a new empty install directory for a separate installation."
    fi

    git clone --depth=1 --branch "$REPO_BRANCH" \
        "https://github.com/${REPO_OWNER}/${REPO_NAME}.git" "$INSTALL_DIR"
    ok "Repository ready at $INSTALL_DIR"
}

create_venv() {
    log "Creating virtual environment..."
    "$PYTHON" -m venv "$INSTALL_DIR/.venv"
    # shellcheck source=/dev/null
    source "$INSTALL_DIR/.venv/bin/activate"
    pip install --upgrade pip setuptools wheel --quiet
    ok "Virtual environment created"
}

install_elara() {
    log "Installing ELARA in development mode..."
    # shellcheck source=/dev/null
    source "$INSTALL_DIR/.venv/bin/activate"
    local package_spec="$INSTALL_DIR"
    if [[ "$WITH_VOICE" == true ]]; then
        package_spec="${package_spec}[voice]"
        log "Enabling WhatsApp voice-note STT/TTS dependencies..."
    fi
    pip install -e "$package_spec" --quiet
    ok "ELARA installed"
}

install_optional_components() {
    # shellcheck source=/dev/null
    source "$INSTALL_DIR/.venv/bin/activate"
    
    if [[ "$WITH_VISION" == true ]]; then
        log "Installing Tesseract OCR support..."
        pip install pytesseract --quiet
        ok "Tesseract support installed"
    fi
    
    if [[ "$WITH_VOICE" == true ]]; then
        log "Installing Piper TTS runtime..."
        pip install 'piper-tts<2' --quiet
        python -c "import piper" || die "Piper TTS runtime installation failed"
        ok "Piper TTS runtime installed"

        log "Downloading Piper TTS voice models..."
        local model_dir="$HOME/.elara/models/piper"
        mkdir -p "$model_dir"
        local base_url="https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium"
        for model in "en_US-lessac-medium.onnx" "en_US-lessac-medium.onnx.json"; do
            local dest="$model_dir/$model"
            [[ -f "$dest" ]] || curl -fsSL "$base_url/$model" -o "$dest"
        done
        ok "Piper models downloaded to $model_dir"
    fi
}

install_local_brain() {
    local model="${ELARA_LOCAL_MODEL:-qwen2.5:1.5b}"
    local free_kb
    free_kb="$(df -Pk "$HOME" | awk 'NR==2 {print $4}')"
    if [[ -n "$free_kb" && "$free_kb" -lt 3145728 ]]; then
        die "At least 3 GB free disk space is required for Ollama and ELARA's starter model. Free disk space and rerun."
    fi

    command -v curl >/dev/null 2>&1 || die "curl is required to verify and download the ELARA local brain."
    mkdir -p "$HOME/.elara"

    if ! command -v ollama >/dev/null 2>&1; then
        log "Installing Ollama local AI runtime..."
        case "$OS" in
            linux)
                command -v curl >/dev/null 2>&1 || die "curl is required to install Ollama."
                curl -fsSL https://ollama.com/install.sh | sh
                ;;
            macos)
                command -v brew >/dev/null 2>&1 || die "Install Homebrew, then rerun to install Ollama."
                brew install ollama
                ;;
            *)
                die "Automatic Ollama installation is not supported on this platform. Install Ollama manually and rerun."
                ;;
        esac
    fi
    command -v ollama >/dev/null 2>&1 || die "Ollama installation finished but its command is unavailable. Restart the terminal and rerun."

    if ! curl -fsS http://127.0.0.1:11434/api/tags >/dev/null 2>&1; then
        if [[ "$OS" == "linux" ]] && command -v systemctl >/dev/null 2>&1; then
            sudo systemctl enable --now ollama || true
        elif [[ "$OS" == "macos" ]] && command -v brew >/dev/null 2>&1; then
            brew services start ollama || true
        fi
        if ! curl -fsS http://127.0.0.1:11434/api/tags >/dev/null 2>&1; then
            nohup ollama serve >"$HOME/.elara/ollama.log" 2>&1 &
        fi
    fi

    local ready=false
    for _ in $(seq 1 30); do
        if curl -fsS http://127.0.0.1:11434/api/tags >/dev/null 2>&1; then
            ready=true
            break
        fi
        sleep 2
    done
    [[ "$ready" == true ]] || die "Ollama did not start on localhost:11434. Check $HOME/.elara/ollama.log and rerun."

    log "Downloading ELARA local model: $model (download can take several minutes)..."
    ollama pull "$model" || die "Model download failed. Check internet and disk space, then rerun; Ollama can resume the download."
    log "Testing ELARA local brain..."
    local reply
    reply="$(ollama run "$model" "Reply with exactly: ELARA local brain ready." 2>&1)" || die "Ollama model test failed. Run 'ollama run $model' to diagnose, then rerun."
    # Models may paraphrase the requested phrase; readiness means generation
    # completed successfully and returned non-whitespace content.
    [[ -n "${reply//[[:space:]]/}" ]] || die "Ollama returned an empty response. Check the model with 'ollama run $model', then rerun."
    ok "ELARA local brain verified: $model"
}

verify_installation() {
    log "Verifying installation..."
    # shellcheck source=/dev/null
    source "$INSTALL_DIR/.venv/bin/activate"
    
    if elara --help >/dev/null 2>&1; then
        ok "ELARA CLI: PASS"
    else
        die "ELARA CLI verification failed"
    fi

    # A fresh installation is expected to be stopped and not yet initialized.
    # The status command uses exit code 2 for that valid pre-start state.
    local status_code=0
    elara status --json >/dev/null 2>&1 || status_code=$?
    if [[ "$status_code" -eq 2 ]]; then
        ok "Status command: PASS (fresh install is not running yet)"
    elif [[ "$status_code" -eq 0 ]]; then
        ok "Status command: PASS"
    else
        die "Status command failed with unexpected exit code $status_code"
    fi

    if python -c "import elara" >/dev/null 2>&1; then
        ok "Python import: PASS"
    else
        die "Python import verification failed"
    fi
}

setup_shell_integration() {
    [[ "$SKIP_SHELL_RC" == true ]] && return
    
    log "Setting up shell integration..."
    mkdir -p "$BIN_DIR"
    
    # Create wrapper script
    cat > "$BIN_DIR/elara" <<EOF
#!/usr/bin/env bash
source "$INSTALL_DIR/.venv/bin/activate"
exec elara "\$@"
EOF
    chmod +x "$BIN_DIR/elara"
    
    # Detect shell and update RC
    local shell_rc=""
    case "$SHELL" in
        */bash) shell_rc="$HOME/.bashrc" ;;
        */zsh) shell_rc="$HOME/.zshrc" ;;
        */fish) shell_rc="$HOME/.config/fish/config.fish" ;;
    esac
    
    if [[ -n "$shell_rc" && -f "$shell_rc" ]]; then
        if ! grep -q "$BIN_DIR" "$shell_rc" 2>/dev/null; then
            if confirm "Add $BIN_DIR to PATH in $shell_rc?"; then
                echo "export PATH=\"$BIN_DIR:\$PATH\"" >> "$shell_rc"
                ok "Added to PATH in $shell_rc (restart shell or run: source $shell_rc)"
            fi
        else
            ok "PATH already configured in $shell_rc"
        fi
    else
        warn "Could not detect shell RC file. Add $BIN_DIR to your PATH manually."
    fi
}

print_summary() {
    cat <<EOF

${GREEN}${BOLD}═══════════════════════════════════════════════════════════${NC}
${GREEN}${BOLD}  ELARA Installation Complete!${NC}
${GREEN}${BOLD}═══════════════════════════════════════════════════════════${NC}

${BOLD}Install Location:${NC} $INSTALL_DIR
${BOLD}Binary Link:${NC}    $BIN_DIR/elara
${BOLD}Data Directory:${NC} $HOME/.local/share/elara
${BOLD}Logs:${NC}           $HOME/.local/share/elara/logs/

${BOLD}Next Steps:${NC}
  1. Restart your shell or run: source ~/.bashrc (or .zshrc/.config/fish/config.fish)
  2. Start ELARA:    elara start
  3. Check status:   elara status
  4. Stop server:    elara stop

${BOLD}Optional:${NC}
  • Voice models:    $([[ "$WITH_VOICE" == true ]] && echo "Installed" || echo "Run with --with-voice")
  • Vision (OCR):    $([[ "$WITH_VISION" == true ]] && echo "Installed" || echo "Run with --with-vision")

${BOLD}Update:${NC}         elara update  (or re-run this installer)
${BOLD}Uninstall:${NC}      curl -fsSL $GITHUB_RAW/install.sh | bash -s -- --uninstall

${BOLD}Documentation:${NC}  https://github.com/${REPO_OWNER}/${REPO_NAME}/blob/${REPO_BRANCH}/docs/installation.md

EOF
}

# ============================================================================
# UNINSTALL
# ============================================================================
uninstall_elara() {
    log "Uninstalling ELARA..."

    # Persistent data must never be removed with application files. The old
    # default put both in ~/.local/share/elara; refuse that legacy overlap.
    local data_dir="${ELARA_DATA_DIR:-}"
    if [[ -z "$data_dir" ]]; then
        if [[ -n "${XDG_DATA_HOME:-}" ]]; then
            data_dir="$XDG_DATA_HOME/elara"
        elif [[ "$(uname -s)" == "Darwin" ]]; then
            data_dir="$HOME/Library/Application Support/ELARA"
        else
            data_dir="$HOME/.local/share/elara"
        fi
    fi

    local install_root data_root
    install_root="$(cd "$(dirname "$INSTALL_DIR")" 2>/dev/null && printf '%s/%s' "$(pwd -P)" "$(basename "$INSTALL_DIR")")" \
        || die "Cannot safely resolve install directory; no files were removed."
    data_root="$(cd "$(dirname "$data_dir")" 2>/dev/null && printf '%s/%s' "$(pwd -P)" "$(basename "$data_dir")")" \
        || die "Cannot safely resolve data directory; no files were removed."

    case "$data_root/" in
        "$install_root/"*)
            die "Uninstall refused: persistent data ($data_root) overlaps the application directory ($install_root). Back up and migrate data first; no files were removed."
            ;;
    esac

    # Stop server only after proving that the removal target cannot contain data.
    if [[ -f "$HOME/.elara/server.pid" ]]; then
        local pid
        pid=$(cat "$HOME/.elara/server.pid" 2>/dev/null)
        if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then
            kill "$pid" 2>/dev/null && log "Stopped ELARA server (PID: $pid)"
        fi
    fi

    # Remove application files only. Persistent data is deliberately preserved.
    rm -rf "$INSTALL_DIR"
    rm -f "$BIN_DIR/elara"
    
    # Remove from shell RC (best effort)
    for rc in "$HOME/.bashrc" "$HOME/.zshrc" "$HOME/.config/fish/config.fish"; do
        [[ -f "$rc" ]] || continue
        if [[ "$(uname -s)" == "Darwin" ]]; then
            sed -i '' "\|$BIN_DIR|d" "$rc" 2>/dev/null || true
        else
            sed -i "\|$BIN_DIR|d" "$rc" 2>/dev/null || true
        fi
    done
    
    ok "ELARA uninstalled completely"
    exit 0
}

# ============================================================================
# MAIN
# ============================================================================
main() {
    parse_args "$@"
    
    [[ "$QUIET" != true ]] && print_banner
    
    if [[ "$UNINSTALL" == true ]]; then
        confirm "This will completely remove ELARA. Continue?" || exit 0
        uninstall_elara
    fi
    
    detect_os
    detect_package_manager
    find_python
    
    log "Installing ELARA ($REPO_BRANCH) to $INSTALL_DIR"
    if [[ "$ASSUME_YES" != true ]]; then
        confirm "Proceed with installation?" || exit 0
    fi
    
    install_system_deps
    clone_repo
    create_venv
    install_elara
    install_local_brain
    install_optional_components
    verify_installation
    setup_shell_integration
    print_summary
}

main "$@"
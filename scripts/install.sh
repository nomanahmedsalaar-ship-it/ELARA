#!/usr/bin/env bash
# ELARA One-Command Bootstrap Installer
# Supports: Ubuntu 22.04+, Debian 12+, Fedora 39+
# Usage: curl -fsSL https://raw.githubusercontent.com/elara-ai/elara/main/scripts/install.sh | bash
#        bash install.sh [--yes] [--with-freellmapi] [--with-https] [--install-dir DIR]

set -euo pipefail

# ============================================================================
# CONFIGURATION
# ============================================================================
REPO_OWNER="elara-ai"
REPO_NAME="elara"
REPO_BRANCH="main"
INSTALL_DIR="${ELARA_INSTALL_DIR:-$HOME/.local/share/elara}"
BIN_DIR="${ELARA_BIN_DIR:-$HOME/.local/bin}"
DATA_DIR="${ELARA_DATA_DIR:-$HOME/.local/share/elara}"
CONFIG_DIR="${ELARA_CONFIG_DIR:-$HOME/.config/elara}"
PYTHON_MIN_VERSION="3.11"
GITHUB_RAW="https://raw.githubusercontent.com/${REPO_OWNER}/${REPO_NAME}/${REPO_BRANCH}"

# Feature flags
WITH_FREELLMAPI=false
WITH_HTTPS=false
ASSUME_YES=false
SKIP_SYSTEM_DEPS=false
SKIP_SHELL_RC=false
UNINSTALL=false
QUIET=false
VERBOSE=false

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
CYAN='\033[0;36m'
BOLD='\033[1m'
NC='\033[0m'

# ============================================================================
# HELPERS
# ============================================================================
log() { [[ "$QUIET" != true ]] && echo -e "${BLUE}[INFO]${NC} $*"; }
ok() { [[ "$QUIET" != true ]] && echo -e "${GREEN}[OK]${NC} $*"; }
warn() { [[ "$QUIET" != true ]] && echo -e "${YELLOW}[WARN]${NC} $*"; }
err() { echo -e "${RED}[ERROR]${NC} $*" >&2; }
die() { err "$*"; exit 1; }
verbose() { [[ "$VERBOSE" == true ]] && echo -e "${CYAN}[DEBUG]${NC} $*"; }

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
║    ███████╗██║   ██║██████╔╝███████╗██████╔╝█████╗  ██████╔╝ ║
║    ╚════██║██║   ██║██╔═══╝ ██╔═══╝ ██╔══██╗██╔═══╝ ██╔══██╗ ║
║    ███████║╚██████╔╝██║     ███████╗██║  ██║███████╗██████║ ║
║    ╚══════╝ ╚═════╝ ╚═╝     ╚══════╝╚═╝  ╚═╝╚══════╝╚═╝  ╚═╝ ║
║                                                              ║
║                    AI Assistant Platform                     ║
║                                                              ║
╚══════════════════════════════════════════════════════════════╝
EOF
}

print_usage() {
    cat <<EOF
Usage: curl -fsSL $GITHUB_RAW/scripts/install.sh | bash [options]
       bash install.sh [options]

Options:
    --yes                 Non-interactive (assume yes to all prompts)
    --with-freellmapi     Deploy FreeLLMAPI Docker stack alongside ELARA
    --with-https          Generate self-signed cert for HTTPS (secure context mic/WS)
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
    ELARA_DATA_DIR        Override data directory
    ELARA_CONFIG_DIR      Override config directory
    ELARA_PYTHON          Python executable to use (default: python3)

Examples:
    # Standard install
    curl -fsSL $GITHUB_RAW/scripts/install.sh | bash

    # Non-interactive with FreeLLMAPI + HTTPS
    curl -fsSL $GITHUB_RAW/scripts/install.sh | bash -s -- --yes --with-freellmapi --with-https

    # Custom location
    curl -fsSL $GITHUB_RAW/scripts/install.sh | bash -s -- --install-dir ~/elara --bin-dir ~/bin

    # Uninstall
    curl -fsSL $GITHUB_RAW/scripts/install.sh | bash -s -- --uninstall
EOF
}

# ============================================================================
# ARGUMENT PARSING
# ============================================================================
parse_args() {
    while [[ $# -gt 0 ]]; do
        case $1 in
            --yes) ASSUME_YES=true ;;
            --with-freellmapi) WITH_FREELLMAPI=true ;;
            --with-https) WITH_HTTPS=true ;;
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

check_supported_distro() {
    if [[ "$OS" != "linux" ]]; then
        return 0
    fi
    
    if [[ -f /etc/os-release ]]; then
        source /etc/os-release
        case "$ID" in
            ubuntu)
                if [[ "${VERSION_ID%%.*}" -ge 22 ]]; then
                    ok "Supported: Ubuntu $VERSION_ID"
                    return 0
                fi
                ;;
            debian)
                if [[ "${VERSION_ID%%.*}" -ge 12 ]]; then
                    ok "Supported: Debian $VERSION_ID"
                    return 0
                fi
                ;;
            fedora)
                if [[ "${VERSION_ID%%.*}" -ge 39 ]]; then
                    ok "Supported: Fedora $VERSION_ID"
                    return 0
                fi
                ;;
        esac
        warn "Unsupported distribution: $PRETTY_NAME (continuing anyway)"
    fi
}

# ============================================================================
# PYTHON DETECTION
# ============================================================================
find_python() {
    if [[ -n "${ELARA_PYTHON:-}" ]]; then
        PYTHON="$ELARA_PYTHON"
    else
        for cmd in python3.13 python3.12 python3.11 python3 python; do
            if command -v "$cmd" >/dev/null; then
                local version=$("$cmd" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')
                if [[ "$(echo "$version >= $PYTHON_MIN_VERSION" | bc -l 2>/dev/null || python3 -c "import sys; print(int(sys.version_info >= (3, 11)))")" -eq 1 ]]; then
                    PYTHON="$cmd"
                    break
                fi
            fi
        done
    fi
    [[ -n "${PYTHON:-}" ]] || die "Python $PYTHON_MIN_VERSION+ not found. Install Python first."
    ok "Using Python: $("$PYTHON" --version)"
}

# ============================================================================
# SYSTEM DEPENDENCIES
# ============================================================================
install_system_deps() {
    [[ "$SKIP_SYSTEM_DEPS" == true ]] && { log "Skipping system dependencies"; return; }
    [[ "$OS" == "windows" ]] && { log "Windows: use install.ps1 for system deps"; return; }

    log "Installing system dependencies via $PM..."

    case "$PM" in
        apt)
            sudo apt-get update -qq
            sudo apt-get install -y -qq git python3 python3-venv python3-pip build-essential \
                libssl-dev libffi-dev python3-dev pkg-config \
                docker.io docker-compose-plugin \
                $( [[ "$WITH_HTTPS" == true ]] && echo "openssl" )
            sudo systemctl enable --now docker 2>/dev/null || true
            sudo usermod -aG docker "$USER" 2>/dev/null || true
            ;;
        dnf)
            sudo dnf install -y git python3 python3-venv python3-pip gcc gcc-c++ make \
                openssl-devel libffi-devel python3-devel pkgconfig \
                docker docker-compose \
                $( [[ "$WITH_HTTPS" == true ]] && echo "openssl" )
            sudo systemctl enable --now docker 2>/dev/null || true
            sudo usermod -aG docker "$USER" 2>/dev/null || true
            ;;
        pacman)
            sudo pacman -S --noconfirm --needed git python python-pip base-devel \
                openssl libffi pkgconf \
                docker docker-compose \
                $( [[ "$WITH_HTTPS" == true ]] && echo "openssl" )
            sudo systemctl enable --now docker 2>/dev/null || true
            sudo usermod -aG docker "$USER" 2>/dev/null || true
            ;;
        brew)
            brew install git python docker docker-compose \
                $( [[ "$WITH_HTTPS" == true ]] && echo "openssl" )
            ;;
        apk)
            apk add --no-cache git python3 py3-pip build-base \
                openssl-dev libffi-dev python3-dev pkgconfig \
                docker docker-compose \
                $( [[ "$WITH_HTTPS" == true ]] && echo "openssl" )
            rc-service docker start 2>/dev/null || true
            addgroup "$USER" docker 2>/dev/null || true
            ;;
        *)
            warn "Unknown package manager. Please install manually: git, python3, python3-venv, build tools, docker, docker-compose"
            if [[ "$WITH_HTTPS" == true ]]; then warn "Also install: openssl"; fi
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
    
    if [[ -d "$INSTALL_DIR/.git" ]]; then
        log "Repository exists, updating..."
        git -C "$INSTALL_DIR" fetch origin
        git -C "$INSTALL_DIR" reset --hard "origin/$REPO_BRANCH"
    else
        git clone --depth=1 --branch "$REPO_BRANCH" \
            "https://github.com/${REPO_OWNER}/${REPO_NAME}.git" "$INSTALL_DIR"
    fi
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
    pip install -e "$INSTALL_DIR" --quiet
    ok "ELARA installed"
}

create_directories() {
    log "Creating data and config directories..."
    mkdir -p "$DATA_DIR"/{data,logs,backups,models}
    mkdir -p "$CONFIG_DIR"
    mkdir -p "$BIN_DIR"
    ok "Directories created"
}

generate_env_file() {
    log "Generating environment configuration..."
    local env_file="$CONFIG_DIR/.env"
    
    if [[ -f "$env_file" ]]; then
        log "Environment file exists, preserving..."
        return
    fi
    
    cat > "$env_file" <<EOF
# ELARA Environment Configuration
# Generated by install.sh on $(date -u +%Y-%m-%dT%H:%M:%SZ)

# Server
ELARA_HOST=127.0.0.1
ELARA_PORT=8000
ELARA_API_KEY=$(openssl rand -hex 32 2>/dev/null || cat /dev/urandom | tr -dc 'a-f0-9' | head -c 64)

# Onboarding
ELARA_ONBOARDING_ENABLED=true

# Data & Config
ELARA_DATA_DIR=$DATA_DIR
ELARA_CONFIG_DIR=$CONFIG_DIR
ELARA_INSTALL_DIR=$INSTALL_DIR

# Database
ELARA_DB_PATH=$DATA_DIR/data/elara.db
ELARA_TASKS_DB_PATH=$DATA_DIR/data/tasks.db

# Providers (configure via 'elara config providers')
GEMINI_API_KEY=
GEMINI_MODEL=gemini-2.5-pro
OLLAMA_URL=http://127.0.0.1:11434
OLLAMA_MODEL=llama3.3:latest
DEFAULT_PROVIDER=gemini
DEFAULT_MODEL=gemini-2.5-pro

# WhatsApp
WHATSAPP_ENABLED=false
WHATSAPP_PHONE_NUMBER=
WHATSAPP_SESSION_PATH=$DATA_DIR/whatsapp/session

# FreeLLMAPI (if enabled)
FREELLMAPI_ENABLED=${WITH_FREELLMAPI}
FREELLMAPI_URL=http://127.0.0.1:8080
FREELLMAPI_API_KEY=

# HTTPS (if enabled)
HTTPS_ENABLED=${WITH_HTTPS}
HTTPS_CERT_PATH=$CONFIG_DIR/certs/server.crt
HTTPS_KEY_PATH=$CONFIG_DIR/certs/server.key
HTTPS_PORT=8443

# Logging
LOG_LEVEL=INFO
LOG_FILE=$DATA_DIR/logs/elara.log

# Security
JWT_SECRET=$(openssl rand -hex 32 2>/dev/null || cat /dev/urandom | tr -dc 'a-f0-9' | head -c 64)
ENCRYPTION_KEY=$(openssl rand -hex 32 2>/dev/null || cat /dev/urandom | tr -dc 'a-f0-9' | head -c 64)
EOF
    chmod 600 "$env_file"
    ok "Environment file created at $env_file"
}

generate_https_cert() {
    [[ "$WITH_HTTPS" != true ]] && return
    
    log "Generating self-signed HTTPS certificate for secure context..."
    local cert_dir="$CONFIG_DIR/certs"
    mkdir -p "$cert_dir"
    
    local cert_file="$cert_dir/server.crt"
    local key_file="$cert_dir/server.key"
    
    if [[ -f "$cert_file" && -f "$key_file" ]]; then
        log "Certificate already exists, skipping..."
        return
    fi
    
    openssl req -x509 -newkey rsa:2048 -nodes -keyout "$key_file" -out "$cert_file" \
        -days 365 -subj "/CN=elara.local/O=ELARA" \
        -addext "subjectAltName=DNS:elara.local,DNS:localhost,IP:127.0.0.1" \
        2>/dev/null
    
    chmod 600 "$key_file"
    chmod 644 "$cert_file"
    ok "Self-signed certificate generated at $cert_file"
}

install_systemd_services() {
    log "Installing systemd user services..."
    
    local user_service_dir="$HOME/.config/systemd/user"
    mkdir -p "$user_service_dir"
    
    # elara-server.service
    cat > "$user_service_dir/elara-server.service" <<EOF
[Unit]
Description=ELARA AI Server
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory=$INSTALL_DIR
EnvironmentFile=$CONFIG_DIR/.env
ExecStart=$INSTALL_DIR/.venv/bin/python -m elara.pc_server
Restart=on-failure
RestartSec=5
StandardOutput=journal
StandardError=journal
# Resource limits
MemoryMax=2G
CPUQuota=200%

[Install]
WantedBy=default.target
EOF

    # elara-worker.service (for background task worker)
    cat > "$user_service_dir/elara-worker.service" <<EOF
[Unit]
Description=ELARA Background Task Worker
After=network-online.target elara-server.service
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory=$INSTALL_DIR
EnvironmentFile=$CONFIG_DIR/.env
ExecStart=$INSTALL_DIR/.venv/bin/python -m elara.tasks.worker
Restart=on-failure
RestartSec=5
StandardOutput=journal
StandardError=journal
MemoryMax=1G
CPUQuota=100%

[Install]
WantedBy=default.target
EOF

    # elara-freellmapi.service (if enabled)
    if [[ "$WITH_FREELLMAPI" == true ]]; then
        cat > "$user_service_dir/elara-freellmapi.service" <<EOF
[Unit]
Description=FreeLLMAPI Docker Stack
After=network-online.target docker.service
Wants=network-online.target docker.service

[Service]
Type=oneshot
RemainAfterExit=yes
WorkingDirectory=$INSTALL_DIR/deploy/docker
EnvironmentFile=$CONFIG_DIR/.env
ExecStart=/usr/bin/docker compose -f docker-compose.freellmapi.yml up -d
ExecStop=/usr/bin/docker compose -f docker-compose.freellmapi.yml down
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=default.target
EOF
    fi

    systemctl --user daemon-reload
    systemctl --user enable elara-server.service
    systemctl --user enable elara-worker.service
    [[ "$WITH_FREELLMAPI" == true ]] && systemctl --user enable elara-freellmapi.service
    
    ok "Systemd services installed and enabled"
}

create_freellmapi_docker_compose() {
    [[ "$WITH_FREELLMAPI" != true ]] && return
    
    log "Creating FreeLLMAPI docker-compose.yml..."
    local compose_file="$INSTALL_DIR/deploy/docker/docker-compose.freellmapi.yml"
    mkdir -p "$(dirname "$compose_file")"
    
    cat > "$compose_file" <<'EOF'
version: '3.8'

services:
  freellmapi:
    image: ghcr.io/freellmapi/freellmapi:latest
    container_name: elara-freellmapi
    restart: unless-stopped
    ports:
      - "8080:8080"
    environment:
      - FREELLMAPI_API_KEY=${FREELLMAPI_API_KEY:-}
      - FREELLMAPI_HOST=0.0.0.0
      - FREELLMAPI_PORT=8080
      - OLLAMA_URL=http://host.docker.internal:11434
      - OLLAMA_MODEL=${OLLAMA_MODEL:-llama3.3:latest}
      - DEFAULT_PROVIDER=ollama
    volumes:
      - freellmapi-data:/app/data
    healthcheck:
      test: ["CMD", "curl", "-f", "http://localhost:8080/health"]
      interval: 30s
      timeout: 10s
      retries: 3
      start_period: 10s
    networks:
      - elara-network

  ollama:
    image: ollama/ollama:latest
    container_name: elara-ollama
    restart: unless-stopped
    ports:
      - "11434:11434"
    volumes:
      - ollama-data:/root/.ollama
    environment:
      - OLLAMA_HOST=0.0.0.0
    networks:
      - elara-network

volumes:
  freellmapi-data:
  ollama-data:

networks:
  elara-network:
    driver: bridge
EOF
    
    ok "FreeLLMAPI docker-compose.yml created at $compose_file"
}

create_env_example() {
    log "Creating .env.example template..."
    local example_file="$INSTALL_DIR/.env.example"
    
    cat > "$example_file" <<'EOF'
# ELARA Environment Configuration Template
# Copy to ~/.config/elara/.env and customize

# =============================================================================
# SERVER SETTINGS
# =============================================================================
ELARA_HOST=0.0.0.0
ELARA_PORT=8000
ELARA_API_KEY=your-secure-api-key-here  # Generate with: openssl rand -hex 32

# =============================================================================
# DATA & CONFIG DIRECTORIES
# =============================================================================
ELARA_DATA_DIR=~/.local/share/elara
ELARA_CONFIG_DIR=~/.config/elara
ELARA_INSTALL_DIR=~/.local/share/elara

# =============================================================================
# DATABASE
# =============================================================================
ELARA_DB_PATH=~/.local/share/elara/data/elara.db
ELARA_TASKS_DB_PATH=~/.local/share/elara/data/tasks.db

# =============================================================================
# LLM PROVIDERS (at least one required)
# =============================================================================
# Gemini (Google AI)
GEMINI_API_KEY=your-gemini-api-key
GEMINI_MODEL=gemini-2.5-pro

# Ollama (local)
OLLAMA_URL=http://127.0.0.1:11434
OLLAMA_MODEL=llama3.3:latest

# FreeLLMAPI (if deployed)
FREELLMAPI_URL=http://127.0.0.1:8080
FREELLMAPI_API_KEY=

# Default provider: gemini | ollama | freellmapi
DEFAULT_PROVIDER=gemini
DEFAULT_MODEL=gemini-2.5-pro

# =============================================================================
# WHATSAPP INTEGRATION
# =============================================================================
WHATSAPP_ENABLED=false
WHATSAPP_PHONE_NUMBER=+1234567890
WHATSAPP_SESSION_PATH=~/.local/share/elara/whatsapp/session

# =============================================================================
# HTTPS / SECURE CONTEXT (for microphone & WebSocket)
# =============================================================================
HTTPS_ENABLED=false
HTTPS_CERT_PATH=~/.config/elara/certs/server.crt
HTTPS_KEY_PATH=~/.config/elara/certs/server.key
HTTPS_PORT=8443

# Generate self-signed cert:
# openssl req -x509 -newkey rsa:2048 -nodes -keyout server.key -out server.crt \
#   -days 365 -subj "/CN=elara.local" -addext "subjectAltName=DNS:elara.local,DNS:localhost,IP:127.0.0.1"

# =============================================================================
# LOGGING
# =============================================================================
LOG_LEVEL=INFO
LOG_FILE=~/.local/share/elara/logs/elara.log

# =============================================================================
# SECURITY
# =============================================================================
JWT_SECRET=your-jwt-secret-here  # Generate with: openssl rand -hex 32
ENCRYPTION_KEY=your-encryption-key-here  # Generate with: openssl rand -hex 32

# =============================================================================
# OPTIONAL: MAGNITUDE (for embeddings)
# =============================================================================
MAGNITUDE_URL=
EOF
    
    ok ".env.example created at $example_file"
}

create_cli_wrapper() {
    log "Creating CLI wrapper..."
    local wrapper="$BIN_DIR/elara"
    
    cat > "$wrapper" <<EOF
#!/usr/bin/env bash
# ELARA CLI wrapper - activates venv and runs elara
source "$INSTALL_DIR/.venv/bin/activate"
exec elara "\$@"
EOF
    chmod +x "$wrapper"
    ok "CLI wrapper created at $wrapper"
}

setup_shell_integration() {
    [[ "$SKIP_SHELL_RC" == true ]] && return
    
    log "Setting up shell integration..."
    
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

create_update_script() {
    log "Creating update script..."
    local update_script="$INSTALL_DIR/scripts/update.sh"
    mkdir -p "$(dirname "$update_script")"
    
    cat > "$update_script" <<'EOF'
#!/usr/bin/env bash
# ELARA Update Script
# Usage: elara update  (via CLI) or bash ~/.local/share/elara/scripts/update.sh

set -euo pipefail

INSTALL_DIR="${ELARA_INSTALL_DIR:-$HOME/.local/share/elara}"
CONFIG_DIR="${ELARA_CONFIG_DIR:-$HOME/.config/elara}"
REPO_BRANCH="${ELARA_BRANCH:-main}"
GITHUB_RAW="https://raw.githubusercontent.com/elara-ai/elara/${REPO_BRANCH}"

log() { echo -e "\033[0;34m[INFO]\033[0m $*"; }
ok() { echo -e "\033[0;32m[OK]\033[0m $*"; }
warn() { echo -e "\033[1;33m[WARN]\033[0m $*"; }
err() { echo -e "\033[0;31m[ERROR]\033[0m $*" >&2; }
die() { err "$*"; exit 1; }

main() {
    log "Checking for ELARA updates..."
    
    cd "$INSTALL_DIR"
    
    # Fetch latest
    git fetch origin
    
    # Check if updates available
    local current=$(git rev-parse HEAD)
    local latest=$(git rev-parse "origin/$REPO_BRANCH")
    
    if [[ "$current" == "$latest" ]]; then
        ok "Already up to date ($current)"
        exit 0
    fi
    
    log "Update available: $current -> $latest"
    
    # Create rollback point
    log "Creating rollback point..."
    local rollback_dir="$CONFIG_DIR/rollbacks/$(date -u +%Y%m%d-%H%M%S)-$current"
    mkdir -p "$rollback_dir"
    cp -r "$INSTALL_DIR" "$rollback_dir/elara-backup" 2>/dev/null || true
    echo "$current" > "$rollback_dir/version.txt"
    ok "Rollback point saved to $rollback_dir"
    
    # Apply update
    log "Applying update..."
    git reset --hard "origin/$REPO_BRANCH"
    
    # Reinstall Python package
    log "Reinstalling ELARA package..."
    source "$INSTALL_DIR/.venv/bin/activate"
    pip install -e "$INSTALL_DIR" --quiet
    
    # Run migrations if any
    if [[ -f "$INSTALL_DIR/scripts/migrate.sh" ]]; then
        log "Running migrations..."
        bash "$INSTALL_DIR/scripts/migrate.sh"
    fi
    
    # Restart services
    log "Restarting services..."
    systemctl --user restart elara-server.service
    systemctl --user restart elara-worker.service
    
    ok "Update complete! Restarted services."
    log "Run 'elara doctor' to verify installation."
}

main "$@"
EOF
    chmod +x "$update_script"
    ok "Update script created at $update_script"
}

create_rollback_script() {
    log "Creating rollback script..."
    local rollback_script="$INSTALL_DIR/scripts/rollback.sh"
    mkdir -p "$(dirname "$rollback_script")"
    
    cat > "$rollback_script" <<'EOF'
#!/usr/bin/env bash
# ELARA Rollback Script
# Usage: elara rollback  (via CLI) or bash ~/.local/share/elara/scripts/rollback.sh [version]

set -euo pipefail

INSTALL_DIR="${ELARA_INSTALL_DIR:-$HOME/.local/share/elara}"
CONFIG_DIR="${ELARA_CONFIG_DIR:-$HOME/.config/elara}"

log() { echo -e "\033[0;34m[INFO]\033[0m $*"; }
ok() { echo -e "\033[0;32m[OK]\033[0m $*"; }
warn() { echo -e "\033[1;33m[WARN]\033[0m $*"; }
err() { echo -e "\033[0;31m[ERROR]\033[0m $*" >&2; }
die() { err "$*"; exit 1; }

list_rollbacks() {
    local rollback_dir="$CONFIG_DIR/rollbacks"
    if [[ ! -d "$rollback_dir" ]]; then
        die "No rollback points found"
    fi
    
    echo "Available rollback points:"
    for dir in "$rollback_dir"/*/; do
        [[ -d "$dir" ]] || continue
        local name=$(basename "$dir")
        local version=$(cat "$dir/version.txt" 2>/dev/null || echo "unknown")
        local date=$(stat -c %y "$dir" 2>/dev/null | cut -d' ' -f1 || echo "unknown")
        echo "  $name  (version: $version, date: $date)"
    done
}

main() {
    local target_version="${1:-}"
    
    if [[ -z "$target_version" || "$target_version" == "list" ]]; then
        list_rollbacks
        exit 0
    fi
    
    local rollback_dir="$CONFIG_DIR/rollbacks"
    local target_dir="$rollback_dir/$target_version"
    
    if [[ ! -d "$target_dir" ]]; then
        die "Rollback point not found: $target_version"
    fi
    
    if [[ ! -f "$target_dir/version.txt" ]]; then
        die "Invalid rollback point: $target_version"
    fi
    
    local target_commit=$(cat "$target_dir/version.txt")
    
    log "Rolling back to version: $target_commit"
    
    # Stop services
    log "Stopping services..."
    systemctl --user stop elara-server.service elara-worker.service 2>/dev/null || true
    
    # Restore code
    log "Restoring code..."
    cd "$INSTALL_DIR"
    git reset --hard "$target_commit"
    
    # Reinstall package
    log "Reinstalling ELARA package..."
    source "$INSTALL_DIR/.venv/bin/activate"
    pip install -e "$INSTALL_DIR" --quiet
    
    # Restart services
    log "Restarting services..."
    systemctl --user start elara-server.service
    systemctl --user start elara-worker.service
    
    ok "Rollback complete! Restored to $target_commit"
    log "Run 'elara doctor' to verify installation."
}

main "$@"
EOF
    chmod +x "$rollback_script"
    ok "Rollback script created at $rollback_script"
}

create_migrate_script() {
    log "Creating migration script..."
    local migrate_script="$INSTALL_DIR/scripts/migrate.sh"
    mkdir -p "$(dirname "$migrate_script")"
    
    cat > "$migrate_script" <<'EOF'
#!/usr/bin/env bash
# ELARA Migration Script
# Runs database migrations and schema updates

set -euo pipefail

INSTALL_DIR="${ELARA_INSTALL_DIR:-$HOME/.local/share/elara}"
CONFIG_DIR="${ELARA_CONFIG_DIR:-$HOME/.config/elara}"

log() { echo -e "\033[0;34m[INFO]\033[0m $*"; }
ok() { echo -e "\033[0;32m[OK]\033[0m $*"; }
warn() { echo -e "\033[1;33m[WARN]\033[0m $*"; }
err() { echo -e "\033[0;31m[ERROR]\033[0m $*" >&2; }
die() { err "$*"; exit 1; }

main() {
    log "Running database migrations..."
    
    source "$INSTALL_DIR/.venv/bin/activate"
    cd "$INSTALL_DIR"
    
    # Load environment
    if [[ -f "$CONFIG_DIR/.env" ]]; then
        export $(grep -v '^#' "$CONFIG_DIR/.env" | xargs)
    fi
    
    # Initialize/upgrade main database
    python -c "
from elara.memory import MemoryStore
store = MemoryStore(path='${ELARA_DB_PATH:-~/.local/share/elara/data/elara.db}')
print('Main database initialized')
"
    
    # Initialize/upgrade tasks database
    python -c "
from elara.tasks.repository import TaskStore
store = TaskStore(db_path='${ELARA_TASKS_DB_PATH:-~/.local/share/elara/data/tasks.db}')
print('Tasks database initialized')
"
    
    ok "Migrations complete"
}

main "$@"
EOF
    chmod +x "$migrate_script"
    ok "Migration script created at $migrate_script"
}

verify_installation() {
    log "Verifying installation..."
    # shellcheck source=/dev/null
    source "$INSTALL_DIR/.venv/bin/activate"
    
    local checks=(
        "elara --help:ELARA CLI"
        "elara status:Status command"
        "elara doctor:Health check command"
        "python -c \"import elara; print('Import OK')\":Python import"
    )
    
    local failed=0
    for check in "${checks[@]}"; do
        local cmd="${check%%:*}"
        local desc="${check##*:}"
        if eval "$cmd" >/dev/null 2>&1; then
            ok "$desc: PASS"
        else
            warn "$desc: FAIL (may need shell restart)"
            failed=1
        fi
    done
    
    # Check systemd services
    if systemctl --user is-enabled elara-server.service >/dev/null 2>&1; then
        ok "elara-server.service: ENABLED"
    else
        warn "elara-server.service: NOT ENABLED"
        failed=1
    fi
    
    if systemctl --user is-enabled elara-worker.service >/dev/null 2>&1; then
        ok "elara-worker.service: ENABLED"
    else
        warn "elara-worker.service: NOT ENABLED"
        failed=1
    fi
    
    if [[ "$WITH_FREELLMAPI" == true ]]; then
        if systemctl --user is-enabled elara-freellmapi.service >/dev/null 2>&1; then
            ok "elara-freellmapi.service: ENABLED"
        else
            warn "elara-freellmapi.service: NOT ENABLED"
            failed=1
        fi
    fi
    
    return $failed
}

print_summary() {
    cat <<EOF

${GREEN}${BOLD}═══════════════════════════════════════════════════════════${NC}
${GREEN}${BOLD}  ELARA Installation Complete!${NC}
${GREEN}${BOLD}═══════════════════════════════════════════════════════════${NC}

${BOLD}Install Location:${NC} $INSTALL_DIR
${BOLD}Binary Link:${NC}    $BIN_DIR/elara
${BOLD}Data Directory:${NC} $DATA_DIR
${BOLD}Config Directory:${NC} $CONFIG_DIR
${BOLD}Logs:${NC}           $DATA_DIR/logs/

${BOLD}Next Steps:${NC}
  1. Restart your shell or run: source ~/.bashrc (or .zshrc/.config/fish/config.fish)
  2. Configure providers:  elara config providers
  3. Start ELARA:          elara start
  4. Check status:         elara status
  5. Run health check:     elara doctor

${BOLD}Optional Features:${NC}
  • FreeLLMAPI:        $([[ "$WITH_FREELLMAPI" == true ]] && echo "Deployed (elara-freellmapi.service)" || echo "Run with --with-freellmapi")
  • HTTPS (secure ctx): $([[ "$WITH_HTTPS" == true ]] && echo "Enabled (cert at $CONFIG_DIR/certs/)" || echo "Run with --with-https")

${BOLD}Management:${NC}
  • Update:      elara update  (or bash $INSTALL_DIR/scripts/update.sh)
  • Rollback:    elara rollback  (or bash $INSTALL_DIR/scripts/rollback.sh)
  • Repair:      elara repair
  • Uninstall:   curl -fsSL $GITHUB_RAW/scripts/install.sh | bash -s -- --uninstall

${BOLD}Documentation:${NC}  https://github.com/${REPO_OWNER}/${REPO_NAME}/blob/${REPO_BRANCH}/DEPLOYMENT.md

EOF
}

# ============================================================================
# UNINSTALL
# ============================================================================
uninstall_elara() {
    log "Uninstalling ELARA..."
    
    # Stop and disable services
    systemctl --user stop elara-server.service elara-worker.service elara-freellmapi.service 2>/dev/null || true
    systemctl --user disable elara-server.service elara-worker.service elara-freellmapi.service 2>/dev/null || true
    
    # Remove service files
    rm -f "$HOME/.config/systemd/user/elara-server.service"
    rm -f "$HOME/.config/systemd/user/elara-worker.service"
    rm -f "$HOME/.config/systemd/user/elara-freellmapi.service"
    systemctl --user daemon-reload
    
    # Remove installation
    rm -rf "$INSTALL_DIR"
    rm -f "$BIN_DIR/elara"
    
    # Remove data (with confirmation)
    if confirm "Remove data directory ($DATA_DIR)?"; then
        rm -rf "$DATA_DIR"
    fi
    
    # Remove config (with confirmation)
    if confirm "Remove config directory ($CONFIG_DIR)?"; then
        rm -rf "$CONFIG_DIR"
    fi
    
    # Remove from shell RC
    for rc in "$HOME/.bashrc" "$HOME/.zshrc" "$HOME/.config/fish/config.fish"; do
        [[ -f "$rc" ]] && sed -i "\|$BIN_DIR|d" "$rc" 2>/dev/null || true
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
    check_supported_distro
    find_python
    
    log "Installing ELARA ($REPO_BRANCH) to $INSTALL_DIR"
    if [[ "$ASSUME_YES" != true ]]; then
        confirm "Proceed with installation?" || exit 0
    fi
    
    install_system_deps
    clone_repo
    create_venv
    install_elara
    create_directories
    generate_env_file
    generate_https_cert
    install_systemd_services
    create_freellmapi_docker_compose
    create_env_example
    create_cli_wrapper
    create_update_script
    create_rollback_script
    create_migrate_script
    setup_shell_integration
    verify_installation
    launch_onboarding_wizard
    print_summary
}

# ============================================================================
# ONBOARDING WIZARD AUTO-LAUNCH
# ============================================================================
launch_onboarding_wizard() {
    # Do not auto-launch when the user opts out.
    [[ "${SKIP_ONBOARDING_WIZARD:-}" == "true" ]] && return
    log "Starting onboarding wizard..."
    local server_up=0
    local attempts=0

    # Ensure the elara server is running (start the user service if needed).
    if curl -sf http://127.0.0.1:8000/health >/dev/null 2>&1; then
        server_up=1
    else
        log "Starting elara-server service..."
        systemctl --user start elara-server.service 2>/dev/null || true
        for ((attempts = 0; attempts < 20; attempts++)); do
            sleep 1
            if curl -sf http://127.0.0.1:8000/health >/dev/null 2>&1; then
                server_up=1
                break
            fi
        done
    fi

    if [[ "$server_up" != "1" ]]; then
        warn "Could not start the server; the wizard will not auto-launch."
        return 1
    fi

    # Open the onboarding wizard in the default browser.
    if command -v xdg-open >/dev/null 2>&1; then
        xdg-open http://127.0.0.1:8000/onboarding/ >/dev/null 2>&1 || true
    elif command -v open >/dev/null 2>&1; then
        open http://127.0.0.1:8000/onboarding/ >/dev/null 2>&1 || true
    fi

    # Auto-complete first-run setup when the installer provides the admin
    # credentials (ELARA_ONBOARDING_FIRST_ADMIN_*). Otherwise the wizard
    # will prompt the user for them on first visit.
    if [[ -n "${ELARA_ONBOARDING_FIRST_ADMIN_EMAIL:-}" && -n "${ELARA_ONBOARDING_FIRST_ADMIN_PASSWORD:-}" ]]; then
        log "First-run credentials supplied; completing onboarding..."
        local cli="$BIN_DIR/elara"
        if [[ -f "$cli" ]]; then
            "$cli" onboard complete \
                --email "$ELARA_ONBOARDING_FIRST_ADMIN_EMAIL" \
                --password "$ELARA_ONBOARDING_FIRST_ADMIN_PASSWORD" >/dev/null 2>&1 || true
        fi
    fi

    log "Onboarding wizard is available at http://127.0.0.1:8000/onboarding/"
}

main "$@"
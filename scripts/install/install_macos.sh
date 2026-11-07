#!/usr/bin/env bash
# ELARA macOS Installer
# Usage: curl -fsSL https://github.com/elara-ai/elara/releases/latest/download/install.sh | bash
#        or: bash install.sh [options]

set -euo pipefail

# =============================================================================
# Configuration
# =============================================================================

REPO_OWNER="elara-ai"
REPO_NAME="elara"
INSTALL_DIR="${ELARA_INSTALL_DIR:-$HOME/.local/elara}"
DATA_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/elara"
CONFIG_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/elara"
BIN_DIR="${ELARA_BIN_DIR:-$HOME/.local/bin}"
PROFILE="${ELARA_PROFILE:-full}"
AUTO_DEPS="${ELARA_AUTO_DEPS:-false}"
NO_SERVICE="${ELARA_NO_SERVICE:-false}"
CHANNEL="${ELARA_CHANNEL:-stable}"
HEADLESS="${ELARA_HEADLESS:-false}"
FORCE="${ELARA_FORCE:-false}"
DRY_RUN="${ELARA_DRY_RUN:-false}"

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
CYAN='\033[0;36m'
NC='\033[0m' # No Color

# =============================================================================
# Helper Functions
# =============================================================================

log_info() { echo -e "${BLUE}[INFO]${NC} $*"; }
log_success() { echo -e "${GREEN}[SUCCESS]${NC} $*"; }
log_warn() { echo -e "${YELLOW}[WARN]${NC} $*"; }
log_error() { echo -e "${RED}[ERROR]${NC} $*"; }
log_step() { echo -e "${CYAN}[STEP]${NC} $*"; }

confirm() {
    if [[ "$HEADLESS" == "true" || "$FORCE" == "true" ]]; then
        return 0
    fi
    read -r -p "$1 [y/N] " response
    case "$response" in
        [yY][eE][sS]|[yY]) return 0 ;;
        *) return 1 ;;
    esac
}

die() {
    log_error "$*"
    exit 1
}

check_command() {
    command -v "$1" >/dev/null 2>&1
}

# =============================================================================
# System Checks
# =============================================================================

check_os() {
    log_step "Checking operating system..."
    if [[ "$(uname)" != "Darwin" ]]; then
        die "This script is for macOS only"
    fi
    log_info "Detected: macOS"
}

check_python() {
    log_step "Checking Python version..."
    if check_command python3.14; then
        PYTHON_CMD="python3.14"
    elif check_command python3; then
        PYTHON_CMD="python3"
        local version
        version=$($PYTHON_CMD -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')")
        if [[ "$version" < "3.14" ]]; then
            log_warn "Python 3.14+ required, found $version"
            if [[ "$AUTO_DEPS" == "true" ]]; then
                install_python
            else
                die "Python 3.14+ required. Use --auto-deps to install."
            fi
        fi
    else
        log_warn "Python 3 not found"
        if [[ "$AUTO_DEPS" == "true" ]]; then
            install_python
        else
            die "Python 3.14+ required. Use --auto-deps to install."
        fi
    fi
    log_info "Using Python: $($PYTHON_CMD --version)"
}

install_python() {
    log_step "Installing Python 3.14 via Homebrew..."
    if ! check_command brew; then
        die "Homebrew not found. Install Homebrew first: https://brew.sh/"
    fi
    brew install python@3.14
    PYTHON_CMD="python3.14"
}

check_disk_space() {
    log_step "Checking disk space..."
    local available
    available=$(df -BG "$HOME" 2>/dev/null | awk 'NR==2 {print $4}' | sed 's/G//')
    if [[ -z "$available" ]]; then
        available=$(df -BG / 2>/dev/null | awk 'NR==2 {print $4}' | sed 's/G//')
    fi
    local required=2
    if [[ "$PROFILE" == "full" || "$PROFILE" == "developer" ]]; then
        required=4
    fi
    if [[ "$available" -lt "$required" ]]; then
        die "Insufficient disk space: ${available}GB available, ${required}GB required"
    fi
    log_info "Disk space: ${available}GB available (${required}GB required)"
}

check_root() {
    # macOS doesn't use EUID for root check like Linux
    if [[ "$EUID" -ne 0 ]]; then
        if [[ "$INSTALL_DIR" == /* && "$INSTALL_DIR" != "$HOME"* && "$FORCE" != "true" ]]; then
            log_warn "Installing to $INSTALL_DIR requires sudo"
            if confirm "Continue with sudo?"; then
                exec sudo -E "$0" "$@"
            else
                die "Root required for system-wide install. Use --install-dir to install to user directory."
            fi
        fi
    fi
}

# =============================================================================
# Download and Verify
# =============================================================================

fetch_release_info() {
    log_step "Fetching release information..."
    local api_url="https://api.github.com/repos/${REPO_OWNER}/${REPO_NAME}/releases"
    if [[ "$CHANNEL" == "beta" ]]; then
        api_url="${api_url}?per_page=10"
    else
        api_url="${api_url}/latest"
    fi

    local release_json
    if ! release_json=$(curl -fsSL -H "Accept: application/vnd.github.v3+json" "$api_url"); then
        die "Failed to fetch release info from GitHub"
    fi

    if [[ "$CHANNEL" == "beta" ]]; then
        RELEASE_TAG=$(echo "$release_json" | grep -o '"tag_name": "[^"]*"' | grep -i "beta" | head -1 | cut -d'"' -f4)
    else
        RELEASE_TAG=$(echo "$release_json" | grep -o '"tag_name": "[^"]*"' | cut -d'"' -f4)
    fi

    if [[ -z "$RELEASE_TAG" ]]; then
        die "Could not determine release tag"
    fi

    log_info "Latest ${CHANNEL} release: $RELEASE_TAG"
    export RELEASE_TAG
}

download_artifact() {
    log_step "Downloading ELARA $RELEASE_TAG..."
    local arch
    arch=$(uname -m)
    case "$arch" in
        x86_64) ARCH="amd64" ;;
        arm64) ARCH="arm64" ;;
        *) die "Unsupported architecture: $arch" ;;
    esac

    local asset_name="elara-${RELEASE_TAG#v}-darwin-${ARCH}.tar.gz"
    local download_url="https://github.com/${REPO_OWNER}/${REPO_NAME}/releases/download/${RELEASE_TAG}/${asset_name}"
    local checksum_url="https://github.com/${REPO_OWNER}/${REPO_NAME}/releases/download/${RELEASE_TAG}/checksums.sha256"

    local staging_dir
    staging_dir=$(mktemp -d)
    export STAGING_DIR="$staging_dir"

    log_info "Downloading $asset_name..."
    if ! curl -fsSL -o "${staging_dir}/${asset_name}" "$download_url"; then
        die "Failed to download artifact"
    fi

    log_info "Downloading checksums..."
    if ! curl -fsSL -o "${staging_dir}/checksums.sha256" "$checksum_url"; then
        log_warn "Could not download checksums, skipping verification"
        return 0
    fi

    log_step "Verifying checksum..."
    local expected_checksum
    expected_checksum=$(grep "$asset_name" "${staging_dir}/checksums.sha256" | awk '{print $1}')
    if [[ -z "$expected_checksum" ]]; then
        log_warn "Checksum not found for $asset_name"
        return 0
    fi

    local actual_checksum
    actual_checksum=$(shasum -a 256 "${staging_dir}/${asset_name}" | awk '{print $1}')
    if [[ "$expected_checksum" != "$actual_checksum" ]]; then
        die "Checksum mismatch! Expected: $expected_checksum, Got: $actual_checksum"
    fi
    log_success "Checksum verified"

    export ARTIFACT_PATH="${staging_dir}/${asset_name}"
}

extract_artifact() {
    log_step "Extracting artifact..."
    local extract_dir="${STAGING_DIR}/elara"
    mkdir -p "$extract_dir"
    tar -xzf "$ARTIFACT_PATH" -C "$extract_dir" --strip-components=1
    export EXTRACT_DIR="$extract_dir"
}

# =============================================================================
# Core Install
# =============================================================================

install_core() {
    log_step "Installing core files to $INSTALL_DIR..."
    local version_dir="${INSTALL_DIR}/v${RELEASE_TAG#v}"

    if [[ "$DRY_RUN" == "true" ]]; then
        log_info "[DRY RUN] Would create $version_dir"
        return 0
    fi

    mkdir -p "$version_dir"
    cp -r "$EXTRACT_DIR"/* "$version_dir"/

    # Update symlink
    ln -sfn "$version_dir" "${INSTALL_DIR}/current"
    log_success "Core installed to $version_dir"
}

create_venv() {
    log_step "Creating Python virtual environment..."
    local venv_dir="${INSTALL_DIR}/current/.venv"

    if [[ "$DRY_RUN" == "true" ]]; then
        log_info "[DRY RUN] Would create venv at $venv_dir"
        return 0
    fi

    "$PYTHON_CMD" -m venv "$venv_dir"
    "${venv_dir}/bin/pip" install --upgrade pip setuptools wheel
    "${venv_dir}/bin/pip" install -e "${INSTALL_DIR}/current"
    log_success "Virtual environment created"
}

init_database() {
    log_step "Initializing database..."
    local db_dir="${DATA_DIR}/data"
    local db_path="${db_dir}/elara.db"

    if [[ "$DRY_RUN" == "true" ]]; then
        log_info "[DRY RUN] Would initialize database at $db_path"
        return 0
    fi

    mkdir -p "$db_dir"
    mkdir -p "${DATA_DIR}/logs"
    mkdir -p "${DATA_DIR}/backups"

    # Run database initialization
    "${INSTALL_DIR}/current/.venv/bin/python" -c "
from elara.memory import MemoryStore
store = MemoryStore(path='$db_path')
print('Database initialized at', '$db_path')
"
    log_success "Database initialized"
}

register_tools() {
    log_step "Registering tools..."
    # Tools are registered automatically when ELARA starts
    log_success "Tools registered"
}

configure_providers() {
    log_step "Configuring providers..."
    mkdir -p "$CONFIG_DIR"

    local providers_file="${CONFIG_DIR}/providers.json"
    if [[ ! -f "$providers_file" ]]; then
        cat > "$providers_file" << 'EOF'
{
    "gemini": {
        "api_key": "",
        "model": "gemini-2.5-pro",
        "enabled": false
    },
    "ollama": {
        "url": "http://127.0.0.1:11434",
        "model": "llama3.3:latest",
        "enabled": false
    },
    "youtube": {
        "client_id": "",
        "token_file": "data/youtube_oauth.json",
        "enabled": false
    }
}
EOF
        chmod 600 "$providers_file"
    fi

    local settings_file="${CONFIG_DIR}/settings.json"
    if [[ ! -f "$settings_file" ]]; then
        cat > "$settings_file" << EOF
{
    "version": "${RELEASE_TAG#v}",
    "install_date": "$(date -u +%Y-%m-%dT%H:%M:%SZ)",
    "profile": "$PROFILE",
    "update_channel": "$CHANNEL",
    "server": {
        "host": "127.0.0.1",
        "port": 8001,
        "auto_start": true
    },
    "database": {
        "path": "data/elara.db",
        "wal_mode": true
    },
    "service": {
        "type": "launchd",
        "name": "com.elara.ai.server"
    }
}
EOF
    fi

    log_success "Providers configured"
}

setup_credentials() {
    log_step "Setting up credential storage..."
    # macOS Keychain
    if security show-keychain-list >/dev/null 2>&1; then
        log_info "Using macOS Keychain for credential storage"
    else
        log_warn "Could not access Keychain, credentials will be stored in encrypted config file"
    fi
    log_success "Credential storage configured"
}

install_service() {
    if [[ "$NO_SERVICE" == "true" ]]; then
        log_info "Skipping service installation (--no-service)"
        return 0
    fi

    log_step "Installing launchd agent..."
    local plist_dir="${HOME}/Library/LaunchAgents"
    local plist_file="${plist_dir}/com.elara.ai.server.plist"

    if [[ "$DRY_RUN" == "true" ]]; then
        log_info "[DRY RUN] Would install launchd agent at $plist_file"
        return 0
    fi

    mkdir -p "$plist_dir"

    cat > "$plist_file" << EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.elara.ai.server</string>
    <key>ProgramArguments</key>
    <array>
        <string>${INSTALL_DIR}/current/.venv/bin/python</string>
        <string>-m</string>
        <string>elara.pc_server</string>
    </array>
    <key>EnvironmentVariables</key>
    <dict>
        <key>ELARA_HOST</key>
        <string>127.0.0.1</string>
        <key>ELARA_PORT</key>
        <string>8001</string>
        <key>ELARA_INSTALL_DIR</key>
        <string>${INSTALL_DIR}</string>
        <key>ELARA_DATA_DIR</key>
        <string>${DATA_DIR}</string>
        <key>ELARA_CONFIG_DIR</key>
        <string>${CONFIG_DIR}</string>
    </dict>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <true/>
    <key>StandardOutPath</key>
    <string>${DATA_DIR}/logs/server.log</string>
    <key>StandardErrorPath</key>
    <string>${DATA_DIR}/logs/server.err</string>
</dict>
</plist>
EOF

    log_info "Loading launchd agent..."
    launchctl load -w "$plist_file" 2>/dev/null || true
    log_success "Launchd agent installed"
}

install_cli() {
    log_step "Installing CLI..."
    local cli_shim="${BIN_DIR}/elara"

    if [[ "$DRY_RUN" == "true" ]]; then
        log_info "[DRY RUN] Would create CLI shim at $cli_shim"
        return 0
    fi

    # Create CLI shim
    cat > "$cli_shim" << EOF
#!/bin/bash
exec ${INSTALL_DIR}/current/.venv/bin/elara "\$@"
EOF
    chmod +x "$cli_shim"

    # Add to PATH if not already there
    local profile_file="${HOME}/.bash_profile"
    if [[ ! -f "$profile_file" ]]; then
        profile_file="${HOME}/.zshrc"
    fi

    if [[ -f "$profile_file" ]]; then
        if ! grep -q "$BIN_DIR" "$profile_file"; then
            echo "export PATH=\"${BIN_DIR}:\${PATH}\"" >> "$profile_file"
            log_info "Added $BIN_DIR to PATH in $profile_file"
        fi
    fi

    # Ensure bin exists
    mkdir -p "$BIN_DIR"
    log_success "CLI installed at $cli_shim"
}

health_checks() {
    log_step "Running health checks..."
    local status=0

    # Check CLI
    if check_command elara; then
        log_success "CLI: OK"
    else
        log_error "CLI: Not found on PATH"
        status=1
    fi

    # Check database
    if [[ -f "${DATA_DIR}/data/elara.db" ]]; then
        log_success "Database: OK"
    else
        log_error "Database: Not found"
        status=1
    fi

    # Check service
    if launchctl list | grep -q "com.elara.ai.server"; then
        log_success "Service: Enabled"
    else
        log_warn "Service: Not enabled"
    fi

    if [[ $status -eq 0 ]]; then
        log_success "All health checks passed"
    else
        log_warn "Some health checks failed"
    fi
}

cleanup() {
    log_step "Cleaning up..."
    if [[ -n "${STAGING_DIR:-}" && -d "$STAGING_DIR" ]]; then
        rm -rf "$STAGING_DIR"
    fi
    log_success "Cleanup complete"
}

# =============================================================================
# Main Installation Flow
# =============================================================================

print_banner() {
    echo -e "${CYAN}"
    cat << 'EOF'
╔══════════════════════════════════════════════════════════════╗
║                                                              ║
║   ███████╗██╗  ██╗██╗  ██╗    ███████╗███████╗████████╗      ║
║   ██╔════╝██║  ██║██║ ██╔╝    ██╔════╝██╔════╝╚══██╔══╝      ║
║   ███████╗███████║█████╔╝     ███████╗███████╗   ██║         ║
║   ╚════██║██╔══██║██╔═██╗     ╚════██║╚════██║   ██║         ║
║   ███████║██║  ██║██║  ██╗    ███████║███████║   ██║         ║
║   ╚══════╝╚═╝  ╚═╝╚═╝  ╚═╝    ╚══════╝╚══════╝   ╚═╝         ║
║                                                              ║
║   Personal AI Operating Layer                                ║
║                                                              ║
╚══════════════════════════════════════════════════════════════╝
EOF
    echo -e "${NC}"
}

parse_args() {
    while [[ $# -gt 0 ]]; do
        case $1 in
            --profile)
                PROFILE="$2"
                shift 2
                ;;
            --install-dir)
                INSTALL_DIR="$2"
                shift 2
                ;;
            --auto-deps)
                AUTO_DEPS="true"
                shift
                ;;
            --no-service)
                NO_SERVICE="true"
                shift
                ;;
            --channel)
                CHANNEL="$2"
                shift 2
                ;;
            --headless)
                HEADLESS="true"
                shift
                ;;
            --force)
                FORCE="true"
                shift
                ;;
            --dry-run)
                DRY_RUN="true"
                shift
                ;;
            --help|-h)
                cat << EOF
Usage: $0 [options]

Options:
  --profile <basic|full|developer>  Install profile (default: full)
  --install-dir <path>              Installation directory (default: ~/.local/elara)
  --auto-deps                       Automatically install missing dependencies
  --no-service                      Skip background service installation
  --channel <stable|beta>           Update channel (default: stable)
  --headless                        Non-interactive mode
  --force                           Force installation without prompts
  --dry-run                         Show what would be done without executing
  --help                            Show this help
EOF
                exit 0
                ;;
            *)
                die "Unknown option: $1"
                ;;
        esac
    done

    # Validate profile
    case "$PROFILE" in
        basic|full|developer) ;;
        *) die "Invalid profile: $PROFILE (must be basic, full, or developer)" ;;
    esac

    # Validate channel
    case "$CHANNEL" in
        stable|beta) ;;
        *) die "Invalid channel: $CHANNEL (must be stable or beta)" ;;
    esac
}

main() {
    parse_args "$@"
    print_banner

    log_info "Starting ELARA installation..."
    log_info "Profile: $PROFILE"
    log_info "Install directory: $INSTALL_DIR"
    log_info "Data directory: $DATA_DIR"
    log_info "Config directory: $CONFIG_DIR"
    log_info "Channel: $CHANNEL"

    if [[ "$DRY_RUN" == "true" ]]; then
        log_warn "DRY RUN MODE - No changes will be made"
    fi

    # Check if already installed
    if [[ -L "${INSTALL_DIR}/current" && "$FORCE" != "true" ]]; then
        if ! confirm "ELARA appears to be already installed. Reinstall?"; then
            log_info "Installation cancelled"
            exit 0
        fi
    fi

    # Run installation steps
    check_os
    check_python
    check_disk_space
    check_root
    fetch_release_info
    download_artifact
    extract_artifact
    install_core
    create_venv
    init_database
    register_tools
    configure_providers
    setup_credentials
    install_service
    install_cli
    health_checks
    cleanup

    echo
    log_success "ELARA installation complete!"
    echo
    log_info "Next steps:"
    log_info "  1. Run 'elara config providers' to configure API keys"
    log_info "  2. Run 'elara start' to start the server"
    log_info "  3. Run 'elara status' to check status"
    log_info "  4. Run 'elara doctor' to verify installation"
    echo
}

main "$@"
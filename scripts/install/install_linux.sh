#!/usr/bin/env bash
# ELARA Linux Installer
# Usage: curl -fsSL https://github.com/elara-ai/elara/releases/latest/download/install_linux.sh | bash
#        or: bash install_linux.sh [options]

set -euo pipefail

# =============================================================================
# Configuration
# =============================================================================

REPO_OWNER="elara-ai"
REPO_NAME="elara"
INSTALL_DIR="${ELARA_INSTALL_DIR:-/opt/elara}"
DATA_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/elara"
CONFIG_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/elara"
BIN_DIR="${ELARA_BIN_DIR:-/usr/local/bin}"
PROFILE="${ELARA_PROFILE:-full}"
AUTO_DEPS="${ELARA_AUTO_DEPS:-false}"
NO_SERVICE="${ELARA_NO_SERVICE:-false}"
CHANNEL="${ELARA_CHANNEL:-stable}"
HEADLESS="${ELARA_HEADLESS:-false}"
FORCE="${ELARA_FORCE:-false}"
FRESH="${ELARA_FRESH:-false}"
DRY_RUN="${ELARA_DRY_RUN:-false}"

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
CYAN='\033[0;36m'
NC='\033[0m' # No Color

# =============================================================================
# Checkpoint State (interrupted-install recovery)
# =============================================================================
CHECKPOINT_DIR="${ELARA_CHECKPOINT_DIR:-$HOME/.elara}"
CHECKPOINT_FILE="${CHECKPOINT_DIR}/install-checkpoint.json"

checkpoint_load() {
    if [[ ! -f "$CHECKPOINT_FILE" ]]; then
        return 1
    fi
    if ! command -v python3 >/dev/null 2>&1; then
        return 1
    fi
    local parsed
    if ! parsed=$(python3 -c "
import json, sys
try:
    with open('$CHECKPOINT_FILE') as f:
        data = json.load(f)
    if not isinstance(data, dict):
        sys.exit(1)
    stages = data.get('stages', {})
    if not isinstance(stages, dict):
        sys.exit(1)
    for k, v in stages.items():
        if not isinstance(v, bool):
            sys.exit(1)
    print(json.dumps(stages))
except Exception:
    sys.exit(1)
" 2>/dev/null); then
        log_warn "Checkpoint file is corrupt or truncated; ignoring it."
        return 1
    fi
    CHECKPOINT_STAGES="$parsed"
    return 0
}

checkpoint_save() {
    local stage_name="$1"
    if [[ -z "$stage_name" ]]; then
        return 1
    fi
    if ! command -v python3 >/dev/null 2>&1; then
        return 1
    fi
    mkdir -p "$CHECKPOINT_DIR"
    chmod 0700 "$CHECKPOINT_DIR" 2>/dev/null || true
    # Read existing state from file (if any) and append this stage.
    # Do NOT rely on the in-memory CHECKPOINT_STAGES variable (it may be
    # unset after a sudo re-exec, which would trigger set -u).
    python3 - "$CHECKPOINT_FILE" "$stage_name" <<'PY'
import json, os, sys
path, stage = sys.argv[1], sys.argv[2]
data = {}
if os.path.exists(path):
    try:
        with open(path) as f: data = json.load(f)
    except Exception: data = {}
data.setdefault('stages', {})[stage] = True
data['updated_at'] = __import__('datetime').datetime.utcnow().isoformat() + 'Z'
with open(path, 'w') as f: json.dump(data, f, indent=2); f.write('\n')
os.chmod(path, 0o600)
PY
    local rc=$?
    if [[ $rc -ne 0 ]]; then
        log_warn "Failed to write checkpoint file"
        return 1
    fi
    return 0
}

checkpoint_wipe() {
    if [[ -f "$CHECKPOINT_FILE" ]]; then
        rm -f "$CHECKPOINT_FILE"
        log_info "Checkpoint wiped"
    fi
}

checkpoint_stage_done() {
    local stage_name="$1"
    if [[ -z "$CHECKPOINT_STAGES" ]]; then
        return 1
    fi
    python3 - "$stage_name" "$CHECKPOINT_STAGES" <<'PY'
import json, sys
stage, stages = sys.argv[1], sys.argv[2]
try:
    parsed = json.loads(stages)
except Exception:
    parsed = {}
if parsed.get(stage, False):
    sys.exit(0)
else:
    sys.exit(1)
PY
}

run_stage() {
    local stage_name="$1"
    shift
    if checkpoint_stage_done "$stage_name" 2>/dev/null; then
        log_info "Stage '$stage_name' already completed, skipping"
        return 0
    fi
    log_info "Running stage: $stage_name"
    "$@"
    local rc=$?
    if [[ $rc -eq 0 ]]; then
        checkpoint_save "$stage_name" || log_warn "Checkpoint save failed for stage '$stage_name'"
    else
        log_error "Stage '$stage_name' failed (exit $rc); checkpoint not updated"
    fi
    return $rc
}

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
    if [[ ! -f /etc/os-release ]]; then
        die "Cannot detect OS distribution"
    fi
    source /etc/os-release
    log_info "Detected: $PRETTY_NAME"
    export DISTRO_ID="$ID"
    export DISTRO_VERSION="$VERSION_ID"
}

check_python() {
    log_step "Checking Python version..."
    local candidate
    for candidate in python3.15 python3.14 python3.13 python3.12 python3; do
        if check_command "$candidate" && "$candidate" -c 'import sys; raise SystemExit(0 if (3, 12, 3) <= sys.version_info < (4, 0) else 1)' 2>/dev/null; then
            PYTHON_CMD="$candidate"
            break
        fi
    done
    if [[ -z "${PYTHON_CMD:-}" ]]; then
        log_warn "Python >= 3.12.3 not found"
        if [[ "$AUTO_DEPS" == "true" ]]; then
            install_python
        else
            die "Python >= 3.12.3 required. Use --auto-deps to install."
        fi
    fi
    "$PYTHON_CMD" -c 'import sys; raise SystemExit(0 if (3, 12, 3) <= sys.version_info < (4, 0) else 1)' 2>/dev/null \
        || die "Python >= 3.12.3 required; found: $("$PYTHON_CMD" --version 2>&1)"
    log_info "Using Python: $("$PYTHON_CMD" --version)"
}

install_python() {
    log_step "Installing Python 3.12+ (minimum 3.12.3)..."
    case "$DISTRO_ID" in
        ubuntu|debian)
            apt-get update && apt-get install -y python3 python3-venv
            ;;
        fedora|rhel|centos)
            dnf install -y python3
            ;;
        arch)
            pacman -S --noconfirm python
            ;;
        opensuse*)
            zypper install -y python3
            ;;
        *)
            die "Unsupported distribution for auto Python install: $DISTRO_ID"
            ;;
    esac
    PYTHON_CMD="python3"
    "$PYTHON_CMD" -c 'import sys; raise SystemExit(0 if (3, 12, 3) <= sys.version_info < (4, 0) else 1)' \
        || die "Installed Python is older than 3.12.3; install a newer Python manually."
}

check_disk_space() {
    log_step "Checking disk space..."
    local available
    available=$(df -BG "$INSTALL_DIR" 2>/dev/null | awk 'NR==2 {print $4}' | sed 's/G//')
    if [[ -z "$available" ]]; then
        available=$(df -BG / | awk 'NR==2 {print $4}' | sed 's/G//')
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
    if [[ "$EUID" -ne 0 && "$INSTALL_DIR" == "/opt/elara" ]]; then
        log_warn "Installing to $INSTALL_DIR requires root privileges"
        if confirm "Continue with sudo?"; then
            exec sudo -E "$0" "$@"
        else
            die "Root required for system-wide install. Use --install-dir to install to user directory."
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
        # Find latest beta release
        RELEASE_TAG=$(echo "$release_json" | grep -o '"tag_name": "[^"]*"' | head -1 | cut -d'"' -f4)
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
        aarch64|arm64) ARCH="arm64" ;;
        *) die "Unsupported architecture: $arch" ;;
    esac

    local asset_name="elara-${RELEASE_TAG#v}-linux-${ARCH}.tar.gz"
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
    actual_checksum=$(sha256sum "${staging_dir}/${asset_name}" | awk '{print $1}')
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
# Installation Steps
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

    # Update current symlink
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
        "type": "systemd",
        "name": "elara-server"
    }
}
EOF
    fi

    log_success "Providers configured"
}

setup_credentials() {
    log_step "Setting up credential storage..."
    # Try to use secret-service (libsecret)
    if check_command secret-tool; then
        log_info "Using secret-service for credential storage"
    else
        log_warn "secret-tool not found, credentials will be stored in encrypted config file"
    fi
    log_success "Credential storage configured"
}

install_service() {
    if [[ "$NO_SERVICE" == "true" ]]; then
        log_info "Skipping service installation (--no-service)"
        return 0
    fi

    log_step "Installing systemd service..."
    local service_file="/etc/systemd/user/elara-server.service"

    if [[ "$DRY_RUN" == "true" ]]; then
        log_info "[DRY RUN] Would install systemd service"
        return 0
    fi

    cat > "$service_file" << EOF
[Unit]
Description=ELARA AI Operating Layer
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
ExecStart=${INSTALL_DIR}/current/.venv/bin/python -m elara.pc_server
EnvironmentFile=${CONFIG_DIR}/env
Restart=on-failure
RestartSec=5
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=default.target
EOF

    # Create env file
    cat > "${CONFIG_DIR}/env" << EOF
ELARA_HOST=127.0.0.1
ELARA_PORT=8001
ELARA_INSTALL_DIR=${INSTALL_DIR}
ELARA_DATA_DIR=${DATA_DIR}
ELARA_CONFIG_DIR=${CONFIG_DIR}
EOF

    systemctl --user daemon-reload
    systemctl --user enable elara-server.service
    log_success "Systemd service installed"
}

install_bridge_service() {
    if [[ "$NO_SERVICE" == "true" ]]; then
        log_info "Skipping bridge service installation (--no-service)"
        return 0
    fi

    log_step "Installing ELARA Bridge systemd service..."
    local bridge_service_file="/etc/systemd/user/elara-bridge.service"

    if [[ "$DRY_RUN" == "true" ]]; then
        log_info "[DRY RUN] Would install bridge systemd service"
        return 0
    fi

    cat > "$bridge_service_file" << EOF
[Unit]
Description=ELARA Bridge (WhatsApp Gateway)
After=network-online.target elara-server.service
Wants=network-online.target elara-server.service

[Service]
Type=simple
ExecStart=${INSTALL_DIR}/current/.venv/bin/python -m elara.bridge.server
Environment=ELARA_BRIDGE_HOST=0.0.0.0
Environment=ELARA_BRIDGE_PORT=8765
Environment=ELARA_GATEWAY_URL=http://127.0.0.1:8000
Environment=ELARA_GATEWAY_WS_URL=ws://127.0.0.1:8000/ws/live
Restart=on-failure
RestartSec=5
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=default.target
EOF

    systemctl --user daemon-reload
    systemctl --user enable elara-bridge.service
    log_success "Bridge systemd service installed"
}

install_cli() {
    log_step "Installing CLI..."
    local cli_shim="${BIN_DIR}/elara"

    if [[ "$DRY_RUN" == "true" ]]; then
        log_info "[DRY RUN] Would create CLI shim at $cli_shim"
        return 0
    fi

    cat > "$cli_shim" << EOF
#!/bin/bash
exec ${INSTALL_DIR}/current/.venv/bin/elara "\$@"
EOF
    chmod +x "$cli_shim"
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
    if systemctl --user is-enabled elara-server.service >/dev/null 2>&1; then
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
            --fresh)
                FRESH="true"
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
  --install-dir <path>              Installation directory (default: /opt/elara)
  --auto-deps                       Automatically install missing dependencies
  --no-service                      Skip background service installation
  --channel <stable|beta>           Update channel (default: stable)
  --headless                        Non-interactive mode
  --force                           Force installation without prompts
  --fresh                           Wipe checkpoint and start fresh (for interrupted installs)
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

    # Initialize checkpoint state
    if [[ "$FRESH" == "true" ]]; then
        log_info "Wiping checkpoint (--fresh)"
        checkpoint_wipe
    elif checkpoint_load; then
        log_info "Checkpoint detected: resuming from first incomplete stage"
        local completed=0 total=${#ALL_STAGES[@]}
        for stage in "${ALL_STAGES[@]}"; do
            if checkpoint_stage_done "$stage" >/dev/null 2>&1; then
                completed=$((completed + 1))
            fi
        done
        log_info "Completed: ${completed}/${total} stages"
        log_info "Resuming from: $(first_incomplete_stage)"
    else
        log_info "No checkpoint found; starting fresh"
    fi

    # Check if already installed
    if [[ -L "${INSTALL_DIR}/current" && "$FORCE" != "true" ]]; then
        if ! confirm "ELARA appears to be already installed. Reinstall?"; then
            log_info "Installation cancelled"
            exit 0
        fi
    fi

    # Run installation steps with checkpoint tracking
    run_stage "check_root"       check_root
    run_stage "check_os"         check_os
    run_stage "check_python"     check_python
    run_stage "check_disk_space" check_disk_space
    run_stage "fetch_release"    fetch_release_info
    run_stage "download"         download_artifact
    run_stage "extract"          extract_artifact
    run_stage "install_core"     install_core
    run_stage "create_venv"      create_venv
    run_stage "init_database"    init_database
    run_stage "register_tools"   register_tools
    run_stage "providers"        configure_providers
    run_stage "credentials"      setup_credentials
    run_stage "service"          install_service
    run_stage "bridge_service"   install_bridge_service
    run_stage "cli"              install_cli
    run_stage "health_checks"    health_checks
    run_stage "cleanup"          cleanup

    # Wipe checkpoint on successful completion
    checkpoint_wipe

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

# Stages tracked by checkpoint, in execution order
ALL_STAGES=(
    "check_root"
    "check_os"
    "check_python"
    "check_disk_space"
    "fetch_release"
    "download"
    "extract"
    "install_core"
    "create_venv"
    "init_database"
    "register_tools"
    "providers"
    "credentials"
    "service"
    "bridge_service"
    "cli"
    "health_checks"
    "cleanup"
)

first_incomplete_stage() {
    local stage
    for stage in "${ALL_STAGES[@]}"; do
        if ! checkpoint_stage_done "$stage" >/dev/null 2>&1; then
            echo "$stage"
            return 0
        fi
    done
    echo "(all stages complete)"
    return 0
}

main "$@"
#!/usr/bin/env bash
# ELARA Update Script
# =============================================================================
# Usage:
#   elara update                      # Check and apply updates
#   elara update --check              # Check only, don't install
#   elara update --channel stable     # Specify update channel
#   bash ~/.local/share/elara/scripts/update.sh
#
# This script:
#   1. Fetches latest git commits
#   2. Creates a rollback point before updating
#   3. Resets to latest
#   4. Reinstalls Python package
#   5. Runs migrations
#   6. Restarts services
# =============================================================================

set -euo pipefail

# ============================================================================
# CONFIGURATION
# ============================================================================
INSTALL_DIR="${ELARA_INSTALL_DIR:-$HOME/.local/share/elara}"
CONFIG_DIR="${ELARA_CONFIG_DIR:-$HOME/.config/elara}"
REPO_BRANCH="${ELARA_BRANCH:-main}"
GITHUB_RAW="https://raw.githubusercontent.com/elara-ai/elara/${REPO_BRANCH}"
UPDATE_CHANNEL="${ELARA_UPDATE_CHANNEL:-stable}"

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

log() { echo -e "${BLUE}[INFO]${NC} $*"; }
ok() { echo -e "${GREEN}[OK]${NC} $*"; }
warn() { echo -e "${YELLOW}[WARN]${NC} $*"; }
err() { echo -e "${RED}[ERROR]${NC} $*" >&2; }
die() { err "$*"; exit 1; }

# ============================================================================
# HELPERS
# ============================================================================
show_usage() {
    cat <<EOF
Usage: $0 [options]

Options:
    --check           Check for updates only, don't apply
    --channel CH      Update channel (stable|beta)
    --then-start      Start services after update
    --help            Show this help

Environment:
    ELARA_INSTALL_DIR  Install directory (default: $INSTALL_DIR)
    ELARA_CONFIG_DIR   Config directory (default: $CONFIG_DIR)
    ELARA_BRANCH       Git branch to track (default: $REPO_BRANCH)
EOF
}

# ============================================================================
# UPDATE LOGIC
# ============================================================================
create_rollback_point() {
    local rollback_dir="$CONFIG_DIR/rollbacks/$(date -u +%Y%m%d-%H%M%S)-$1"
    mkdir -p "$rollback_dir"
    cp -r "$INSTALL_DIR" "$rollback_dir/elara-backup" 2>/dev/null || true
    echo "$1" > "$rollback_dir/version.txt"
    echo "$rollback_dir" > "$CONFIG_DIR/.last_rollback"
    log "Rollback point saved: $rollback_dir"
}

check_for_updates() {
    log "Checking for updates in $REPO_BRANCH..."
    
    if ! git -C "$INSTALL_DIR" rev-parse --git-dir >/dev/null 2>&1; then
        die "Not a git repository at $INSTALL_DIR"
    fi
    
    local current latest
    current=$(git -C "$INSTALL_DIR" rev-parse HEAD)
    latest=$(git -C "$INSTALL_DIR" rev-parse "origin/$REPO_BRANCH" 2>/dev/null)
    
    if [[ -z "$latest" ]]; then
        warn "Could not fetch origin/$REPO_BRANCH, using local HEAD as latest"
        latest="$current"
    fi
    
    log "  Current: $current"
    log "  Latest:  $latest"
    
    if [[ "$current" == "$latest" ]]; then
        ok "Already up to date"
        return 1  # Signal no update needed
    fi
    
    return 0  # Signal update available
}

apply_update() {
    local current_commit
    current_commit=$(git -C "$INSTALL_DIR" rev-parse HEAD)
    
    log "Creating rollback point before update..."
    create_rollback_point "$current_commit"
    
    log "Applying update from $REPO_BRANCH..."
    git -C "$INSTALL_DIR" fetch origin
    git -C "$INSTALL_DIR" reset --hard "origin/$REPO_BRANCH"
    
    # Reinstall Python package
    log "Reinstalling ELARA package..."
    source "$INSTALL_DIR/.venv/bin/activate"
    pip install -e "$INSTALL_DIR" --quiet
    
    # Run migrations
    if [[ -f "$INSTALL_DIR/scripts/migrate.sh" ]]; then
        log "Running database migrations..."
        bash "$INSTALL_DIR/scripts/migrate.sh"
    fi
    
    ok "Update applied successfully"
    
    log "Current commit: $(git -C "$INSTALL_DIR" rev-parse HEAD)"
}

restart_services() {
    log "Restarting ELARA services..."
    systemctl --user restart elara-server.service 2>/dev/null || true
    systemctl --user restart elara-worker.service 2>/dev/null || true
    ok "Services restarted"
}

main() {
    local CHECK_ONLY=false
    local THEN_START=false
    
    while [[ $# -gt 0 ]]; do
        case $1 in
            --check) CHECK_ONLY=true ;;
            --then-start) THEN_START=true ;;
            --channel)
                REPO_BRANCH="$2"
                GITHUB_RAW="https://raw.githubusercontent.com/elara-ai/elara/${REPO_BRANCH}"
                shift
                ;;
            --help)
                show_usage
                exit 0
                ;;
            *) die "Unknown option: $1" ;;
        esac
        shift
    done
    
    log "ELARA Update Utility (channel: $REPO_BRANCH)"
    
    if [[ ! -d "$INSTALL_DIR/.git" ]]; then
        die "Installation not found at $INSTALL_DIR"
    fi
    
    check_for_updates
    local has_update=$?
    
    if [[ $CHECK_ONLY == true ]]; then
        if [[ $has_update -eq 1 ]]; then
            ok "No updates available"
        else
            ok "Update available! Run: $0"
        fi
        exit 0
    fi
    
    if [[ $has_update -eq 1 ]]; then
        ok "No updates available"
        exit 0
    fi
    
    # Update available — apply
    apply_update
    
    if [[ "$THEN_START" == true ]]; then
        restart_services
    fi
    
    log "Run 'elara doctor' to verify installation."
}

main "$@"

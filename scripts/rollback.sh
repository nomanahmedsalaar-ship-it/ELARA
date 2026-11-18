#!/usr/bin/env bash
# ELARA Rollback Script
# =============================================================================
# Usage:
#   elara rollback                    # List available rollback points
#   elara rollback <version>          # Roll back to specific version
#   bash ~/.local/share/elara/scripts/rollback.sh
#
# This script:
#   1. Stops all ELARA services
#   2. Restores code from the specified rollback point
#   3. Reinstalls Python package
#   4. Restarts services
# =============================================================================

set -euo pipefail

# ============================================================================
# CONFIGURATION
# ============================================================================
INSTALL_DIR="${ELARA_INSTALL_DIR:-$HOME/.local/share/elara}"
CONFIG_DIR="${ELARA_CONFIG_DIR:-$HOME/.config/elara}"
ROLLBACK_DIR="$CONFIG_DIR/rollbacks"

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
Usage: $0 [options] [version]

Options:
    --list    List available rollback points (same as no args)
    --yes     Assume yes to all prompts

Environment:
    ELARA_INSTALL_DIR  Install directory (default: $INSTALL_DIR)
    ELARA_CONFIG_DIR   Config directory (default: $CONFIG_DIR)

Examples:
    $0                      # List rollback points
    $0 20261117-120000      # Roll back to version 20261117-120000
EOF
}

list_rollbacks() {
    if [[ ! -d "$ROLLBACK_DIR" ]]; then
        die "No rollback points found. Run an update first."
    fi
    
    echo "Available rollback points:"
    echo ""
    for dir in "$ROLLBACK_DIR"/*/; do
        [[ -d "$dir" ]] || continue
        local name=$(basename "$dir")
        local version=$(cat "$dir/version.txt" 2>/dev/null || echo "unknown")
        local date=$(stat -c %y "$dir" 2>/dev/null | cut -d' ' -f1 || echo "unknown")
        local desc=$(cat "$dir/description.txt" 2>/dev/null || echo "")
        printf "  %-30s %s\n" "$name" "$version"
        [[ -n "$desc" ]] && printf "      %s\n" "$desc"
    done
}

get_latest_rollback() {
    # Get the most recent rollback point
    if [[ -f "$CONFIG_DIR/.last_rollback" ]]; then
        cat "$CONFIG_DIR/.last_rollback"
    elif [[ -d "$ROLLBACK_DIR" ]]; then
        local latest=$(ls -t "$ROLLBACK_DIR" 2>/dev/null | head -1)
        if [[ -n "$latest" ]]; then
            echo "$ROLLBACK_DIR/$latest"
        fi
    fi
}

# ============================================================================
# ROLLBACK LOGIC
# ============================================================================
perform_rollback() {
    local target_version="$1"
    local rollback_dir="$ROLLBACK_DIR/$target_version"
    
    if [[ ! -d "$rollback_dir" ]]; then
        die "Rollback point not found: $target_version"
    fi
    
    if [[ ! -f "$rollback_dir/version.txt" ]]; then
        die "Invalid rollback point: $target_version (missing version.txt)"
    fi
    
    log "Preparing rollback to: $target_version"
    log "  Location: $rollback_dir"
    
    # Stop services
    log "Stopping services..."
    systemctl --user stop elara-server.service 2>/dev/null || true
    systemctl --user stop elara-worker.service 2>/dev/null || true
    ok "Services stopped"
    
    # Restore code
    log "Restoring code from rollback..."
    cd "$INSTALL_DIR"
    git reset --hard "$target_version"
    ok "Code restored to $target_version"
    
    # Reinstall package
    log "Reinstalling ELARA package..."
    source "$INSTALL_DIR/.venv/bin/activate"
    pip install -e "$INSTALL_DIR" --quiet
    ok "Package reinstalled"
    
    # Start services
    log "Starting services..."
    systemctl --user start elara-server.service 2>/dev/null || true
    systemctl --user start elara-worker.service 2>/dev/null || true
    ok "Services started"
    
    # Cleanup old rollbacks (keep last 5)
    log "Cleaning up old rollback points..."
    local count=0
    for dir in "$ROLLBACK_DIR"/*/; do
        [[ -d "$dir" ]] || continue
        count=$((count + 1))
    done
    if [[ $count -gt 5 ]]; then
        local to_remove=$((count - 5))
        local i=0
        for dir in "$ROLLBACK_DIR"/*/; do
            [[ -d "$dir" ]] || continue
            i=$((i + 1))
            if [[ $i -le $to_remove ]]; then
                rm -rf "$dir" 2>/dev/null || true
            fi
        done
        ok "Cleaned up $to_remove old rollback points"
    fi
    
    log "Rollback complete!"
    log "Run 'elara doctor' to verify installation."
}

main() {
    local TARGET_VERSION=""
    local ASSUME_YES=false
    
    while [[ $# -gt 0 ]]; do
        case $1 in
            --list)
                list_rollbacks
                exit 0
                ;;
            --yes) ASSUME_YES=true ;;
            --help)
                show_usage
                exit 0
                ;;
            "")
                if [[ -n "$TARGET_VERSION" ]]; then
                    die "Multiple target versions specified"
                fi
                TARGET_VERSION="$2"
                shift
                ;;
            *)
                die "Unknown option: $1"
                ;;
        esac
        shift
    done
    
    log "ELARA Rollback Utility"
    
    if [[ -z "$TARGET_VERSION" ]]; then
        list_rollbacks
        exit 0
    fi
    
    if [[ ! -d "$INSTALL_DIR/.git" ]]; then
        die "Installation not found at $INSTALL_DIR"
    fi
    
    # Confirm
    if [[ "$ASSUME_YES" != true ]]; then
        echo -n "This will restore code to version '$TARGET_VERSION', "
        echo -n "reinstall the package, and restart services. Continue? [y/N]: "
        read -r reply
        [[ "$reply" =~ ^[Yy]$ ]] || { echo "Cancelled."; exit 0; }
    fi
    
    perform_rollback "$TARGET_VERSION"
}

main "$@"

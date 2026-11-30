#!/bin/bash
# ELARA Linux Installer
# Supports: Debian/Ubuntu, Fedora, Arch, Termux (via ADB)

set -e

echo "=== ELARA Linux Installer ==="
echo "Detected platform: Linux"

# Check for system packages
if [ -x "$(command -v apt)" ]; then
    echo "Installing system dependencies..."
    sudo apt update -y
    sudo apt install -y python3-pip python3-venv curl ffmpeg 2>/dev/null || true
elif [ -x "$(command -v dnf)" ]; then
    echo "Installing system dependencies..."
    sudo dnf install -y python3-pip curl ffmpeg 2>/dev/null || true
elif [ -x "$(command -v pacman)" ]; then
    echo "Installing system dependencies..."
    sudo pacman -Sy --needed python-pip curl ffmpeg 2>/dev/null || true
fi

# Install ELARA using pip
echo "Installing ELARA Python package..."
pip3 install --user -e /home/salaar/ELARA 2>&1 | tail -5

# Create desktop shortcut (optional)
echo "Creating desktop shortcut..."
mkdir -p ~/.local/share/applications
cat > ~/.local/share/applications/elara.desktop << 'EOF_DESKTOP'
[Desktop Entry]
Name=ELARA
Comment=AI Assistant with WhatsApp integration
Exec=elara --start
Terminal=false
Type=Application
Categories=Education;Science;
EOF_DESKTOP

# Create systemd user service
echo "Setting up systemd user service..."
mkdir -p ~/.config/systemd/user/
cat > ~/.config/systemd/user/elara.service << 'SVCEOF'
[Unit]
Description=ELARA AI Assistant
After=network.target

[Service]
Type=simple
ExecStart=/usr/bin/env ELARA_DISABLE_AUTH=*** ELARA_DEV_MODE=true /home/salaar/.local/bin/python -m elara.pc_server
Restart=on-failure
RestartSec=5
WorkingDirectory=/home/salaar/ELARA
Environment=ELARA_DISABLE_AUTH=***
Environment=ELARA_DEV_MODE=true
Environment=ELARA_DEFAULT_PROVIDER=freellm
Environment=ELARA_FREE_LLM_BASE_URL=https://api.xkiro.com/v1
Environment=ELARA_FREE_LLM_MODEL=mistralai/mistral-large-2512
Environment=ELARA_FREE_LLM_API_KEY=
Environment=ELARA_HOST=0.0.0.0
Environment=ELARA_PORT=8000

[Install]
WantedBy=default.target
SVCEOF

systemctl --user daemon-reload 2>/dev/null || true
systemctl --user enable elara.service 2>/dev/null || true

echo ""
echo "=== Linux Installation Complete ==="
echo "ELARA can be started with: elara --start"
echo "Or manually: ELARA_DISABLE_AUTH=*** ELARA_DEV_MODE=true python -m elara.pc_server"
echo "Access at: http://127.0.0.1:8000 (or LAN IP with ELARA_HOST=0.0.0.0)"

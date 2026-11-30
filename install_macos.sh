#!/bin/bash
# ELARA macOS Installer
# Supports: macOS 10.15+, Apple Silicon and Intel

set -e

echo "=== ELARA macOS Installer ==="
echo "Detected platform: macOS"

# Install system dependencies
if [ -x "$(command -v brew)" ]; then
    echo "Installing system dependencies via Homebrew..."
    brew install python@3 curl ffmpeg 2>/dev/null || true
else
    echo "Homebrew not found. Installing Python from python.org..."
    # Prompt user or use default Python
    echo "Please ensure Python 3 is installed"
fi

# Install ELARA using pip
echo "Installing ELARA Python package..."
python3 -m pip install --user -e /home/salaar/ELARA 2>&1 | tail -5

# Create macOS LaunchAgent
echo "Setting up macOS LaunchAgent..."
mkdir -p ~/Library/LaunchAgents

cat > ~/Library/LaunchAgents/com.sala.elara.plist << 'PLISTEOF'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/Property List-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <com>sala.elara</com>
    <key>ProgramArguments</key>
    <array>
        <string>/usr/local/bin/python3</string>
        <string>-m</string>
        <string>elara.pc_server</string>
    </array>
    <key>KeepAlive</key>
    <false/>
    <key>RunAtLoad</key>
    <true/>
    <key>StandardOutPath</key>
    <string>/Users/salaar/Library/Logs/elara.log</key>
    <key>StandardErrorPath</key>
    <string>/Users/salaar/Library/Logs/elara_err.log</key>
    <key>EnvironmentalVariables</key>
    <dict>
        <key>ELARA_DISABLE_AUTH</key>
        <string>***</string>
        <key>ELARA_DEV_MODE</key>
        <string>true</string>
        <key>ELARA_DEFAULT_PROVIDER</key>
        <string>freellm</string>
        <key>ELARA_FREE_LLM_BASE_URL</key>
        <string>https://api.xkiro.com/v1</string>
        <key>ELARA_FREE_LLM_MODEL</key>
        <string>mistralai/mistral-large-2512</string>
        <key>ELARA_FREE_LLM_API_KEY</key>
        <string></string>
        <key>ELARA_HOST</key>
        <string>127.0.0.1</string>
        <key>ELARA_PORT</key>
        <string>8000</string>
    </dict>
</dict>
</plist>
PLISTEOF

launchctl load ~/Library/LaunchAgents/com.sala.elara.plist 2>/dev/null || true

echo ""
echo "=== macOS Installation Complete ==="
echo "ELARA can be started with: launchctl start com.sala.elara"
echo "Or manually: ELARA_DISABLE_AUTH=*** ELARA_DEV_MODE=true python3 -m elara.pc_server"
echo "Access at: http://127.0.0.1:8000"

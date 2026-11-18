# ELARA Deployment Guide

> **Version:** 0.1.0-dev  
> **OS Support:** Ubuntu 22.04+, Debian 12+, Fedora 39+  
> **Last Updated:** 2026-11-18

---

## Table of Contents

1. [Quick Start](#quick-start)
2. [Installation Methods](#installation-methods)
3. [Post-Installation Setup](#post-installation-setup)
4. [Systemd Services](#systemd-services)
5. [FreeLLMAPI Docker](#freellmapi-docker)
6. [HTTPS / Secure Context](#https--secure-context)
7. [Updating & Rollback](#updating--rollback)
8. [Verification](#verification)
9. [Troubleshooting](#troubleshooting)
10. [Uninstallation](#uninstallation)

---

## Quick Start

```bash
# One-command bootstrap install (Ubuntu/Debian/Fedora)
curl -fsSL https://raw.githubusercontent.com/elara-ai/elara/main/scripts/install.sh | bash

# With FreeLLMAPI + HTTPS
curl -fsSL https://raw.githubusercontent.com/elara-ai/elara/main/scripts/install.sh | bash -s -- --yes --with-freellmapi --with-https
```

---

## Installation Methods

### Method 1: One-Command Bootstrap (Recommended)

```bash
curl -fsSL https://raw.githubusercontent.com/elara-ai/elara/main/scripts/install.sh | bash
```

**Options:**
| Flag | Description |
|------|-------------|
| `--yes` | Non-interactive mode |
| `--with-freellmapi` | Deploy FreeLLMAPI Docker stack |
| `--with-https` | Generate self-signed TLS certificate |
| `--skip-system-deps` | Skip system package installation |
| `--skip-shell-rc` | Don't modify shell RC files |
| `--install-dir DIR` | Custom install directory |
| `--bin-dir DIR` | Custom bin directory |
| `--branch BRANCH` | Git branch to install |
| `--uninstall` | Remove ELARA |

**Environment Variables:**
| Variable | Default | Description |
|----------|---------|-------------|
| `ELARA_INSTALL_DIR` | `~/.local/share/elara` | Install directory |
| `ELARA_BIN_DIR` | `~/.local/bin` | Bin directory |
| `ELARA_DATA_DIR` | `~/.local/share/elara` | Data directory |
| `ELARA_CONFIG_DIR` | `~/.config/elara` | Config directory |
| `ELARA_PYTHON` | `python3` | Python executable |

### Method 2: Clone & Install

```bash
git clone --branch main https://github.com/elara-ai/elara.git ~/.local/share/elara
cd ~/.local/share/elara
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
cp .env.example ~/.config/elara/.env
elara config providers
elara start
```

### Method 3: System-Wide Install (Requires sudo)

```bash
curl -fsSL https://raw.githubusercontent.com/elara-ai/elara/main/scripts/install_linux.sh | sudo bash
```

---

## Post-Installation Setup

### 1. Configure API Providers

```bash
elara config providers
```

This interactive wizard guides you through setting up:
- Gemini API key (or Ollama for local)
- FreeLLMAPI connection
- Default model selection

### 2. Start ELARA

```bash
elara start
```

### 3. Verify Installation

```bash
elara status
elara doctor
```

### 4. WhatsApp QR Pairing

```bash
# Start the WhatsApp channel (QR code will be displayed in console)
elara start --channel whatsapp
```

**QR Pairing Flow:**
1. Run `elara start` (WhatsApp channel enabled via `WHATSAPP_ENABLED=true`)
2. Scan the QR code with the ELARA mobile app
3. Once paired, the session is saved to `WHATSAPP_SESSION_PATH`

### 5. HTTPS for Secure Context (Microphone/WebSocket)

```bash
# Have the installer generate a self-signed cert:
curl -fsSL https://raw.githubusercontent.com/elara-ai/elara/main/scripts/install.sh | bash -s -- --with-https

# Or generate manually:
openssl req -x509 -newkey rsa:2048 -nodes \
  -keyout ~/.config/elara/certs/server.key \
  -out ~/.config/elara/certs/server.crt \
  -days 365 \
  -subj "/CN=elara.local" \
  -addext "subjectAltName=DNS:elara.local,DNS:localhost,IP:127.0.0.1"

# Then enable HTTPS in your .env:
# HTTPS_ENABLED=true
# HTTPS_CERT_PATH=/home/salaar/.config/elara/certs/server.crt
# HTTPS_KEY_PATH=/home/salaar/.config/elara/certs/server.key
# HTTPS_PORT=8443
```

---

## Systemd Services

Three systemd user services are created on installation:

| Service | Command | Description |
|---------|---------|-------------|
| `elara-server` | `systemctl --user start elara-server` | Main FastAPI server |
| `elara-worker` | `systemctl --user start elara-worker` | Background task worker |
| `elara-freellmapi` | `systemctl --user start elara-freellmapi` | FreeLLMAPI Docker stack |

### Managing Services

```bash
# Status
systemctl --user status elara-server
systemctl --user status elara-worker

# Restart
systemctl --user restart elara-server
systemctl --user restart elara-worker

# Enable at login
systemctl --user enable elara-server
systemctl --user enable elara-worker

# Logs
journalctl --user -u elara-server -f
journalctl --user -u elara-worker -f
```

### Service Files Location

```
~/.config/systemd/user/elara-server.service
~/.config/systemd/user/elara-worker.service
~/.config/systemd/user/elara-freellmapi.service
```

### Resource Limits

| Service | Memory Limit | CPU Quota |
|---------|-------------|-----------|
| elara-server | 2G | 200% |
| elara-worker | 1G | 100% |

---

## FreeLLMAPI Docker

### Installation

```bash
# Via installer flag
curl -fsSL https://raw.githubusercontent.com/elara-ai/elara/main/scripts/install.sh | bash -s -- --with-freellmapi

# Or manually
cd ~/.local/share/elara/deploy/docker
cp docker-compose.freellmapi.yml docker-compose.yml
docker compose up -d
```

### Configuration

`docker-compose.freellmapi.yml` deploys:
- **freellmapi** — API gateway on port 8080
- **ollama** — Local LLM runtime on port 11434

### Networking

```
Host (8080) ←→ freellmapi (8080) ←→ ollama (11434)
```

### Management

```bash
# Start
docker compose -f ~/.local/share/elara/deploy/docker/docker-compose.yml up -d

# Stop
docker compose -f ~/.local/share/elara/deploy/docker/docker-compose.yml down

# View logs
docker compose -f ~/.local/share/elara/deploy/docker/docker-compose.yml logs -f

# Pull models in Ollama
docker exec -it elara-ollama ollama pull llama3.3:latest

# Restart after update
docker compose -f ~/.local/share/elara/deploy/docker/docker-compose.yml restart
```

### Systemd Integration

The FreeLLMAPI service starts automatically with `elara-server`:

```bash
systemctl --user start elara-freellmapi
systemctl --user status elara-freellmapi
```

---

## HTTPS / Secure Context

### Why HTTPS?

- **Secure-context features:** WebSpeech API (microphone), WebSocket secure connections
- **Browser access:** Chrome/Edge require HTTPS or `localhost` for mic access
- **Production:** Replace self-signed cert with real TLS cert

### Self-Signed Certificate

```bash
mkdir -p ~/.config/elara/certs
openssl req -x509 -newkey rsa:2048 -nodes \
  -keyout ~/.config/elara/certs/server.key \
  -out ~/.config/elara/certs/server.crt \
  -days 365 \
  -subj "/CN=elara.local" \
  -addext "subjectAltName=DNS:elara.local,DNS:localhost,IP:127.0.0.1"
```

### Using with ELARA

1. Copy cert files to `HTTPS_CERT_PATH` and `HTTPS_KEY_PATH`
2. Set `HTTPS_ENABLED=true` in `~/.config/elara/.env`
3. Restart: `elara restart`

### Certificate Rotation

```bash
# Regenerate
openssl req -x509 -newkey rsa:2048 -nodes \
  -keyout ~/.config/elara/certs/server.key \
  -out ~/.config/elara/certs/server.crt \
  -days 365 -subj "/CN=elara.local"

# Restart server
systemctl --user restart elara-server
```

---

## Updating & Rollback

### Update

```bash
# Via CLI
elara update

# Via script (non-interactive)
bash ~/.local/share/elara/scripts/update.sh

# With custom branch
ELARA_BRANCH=release/1.0 elara update
```

**What update.sh does:**
1. Creates a rollback point (timestamped, Git commit hash)
2. Fetches latest from origin
3. Resets to latest
4. Reinstalls Python package
5. Runs database migrations
6. Restarts services

### Rollback

```bash
# List available rollback points
elara rollback

# Roll back to specific version
elara rollback 20261117-120000

# Via script
bash ~/.local/share/elara/scripts/rollback.sh 20261117-120000
```

**What rollback.sh does:**
1. Stops all services
2. Restores code from rollback point (reverts to saved Git commit)
3. Reinstalls Python package
4. Restarts services

### Rollback Management

- Rollback points are stored in `~/.config/elara/rollbacks/`
- Automatic cleanup: latest 5 rollbacks are retained
- Manual cleanup: `rm -rf ~/.config/elara/rollbacks/<old-point>`

### Branch Updates

```bash
# Track a different branch
curl -fsSL https://raw.githubusercontent.com/elara-ai/elara/release/1.0/scripts/install.sh | bash -s -- --branch release/1.0

# Update to specific branch
elara update --channel release/1.0
```

---

## Verification

### Health Check

```bash
# Run all checks
elara doctor

# Output includes:
# - Python version
# - Package versions
# - API key status
# - Ollama connectivity
# - Systemd service status
# - Database connectivity
```

### Service Status

```bash
systemctl --user status elara-server
systemctl --user status elara-worker
```

### API Health

```bash
curl http://localhost:8000/health
# {"status":"ok","service":"elara"}

curl http://localhost:8000/status
```

### WebSocket Test

```bash
# Test WS endpoints
curl -i -H "Upgrade: websocket" -H "Connection: Upgrade" \
  http://localhost:8000/ws/live
```

---

## Troubleshooting

### Service Won't Start

```bash
# Check service status
systemctl --user status elara-server

# View logs
journalctl --user -u elara-server -f

# Check for port conflicts
ss -tlnp | grep :8000
```

### Python Import Errors

```bash
# Recreate the venv
source ~/.local/share/elara/.venv/bin/activate
pip install -e ~/.local/share/elara --upgrade
```

### Docker Compose Not Found

```bash
# Install docker-compose
sudo apt-get install docker-compose-plugin  # Ubuntu/Debian
sudo dnf install docker-compose             # Fedora

# Verify
docker compose version
```

### WhatsApp QR Not Showing

- Ensure `WHATSAPP_ENABLED=true` in `~/.config/elara/.env`
- Check `WHATSAPP_SESSION_PATH` directory exists
- Check service logs for WebSocket connection errors

### HTTPS Certificate Errors

- Self-signed certs trigger browser warnings (unsafe, but works for local dev)
- For production: use Let's Encrypt or your CA
- Verify cert: `openssl x509 -in ~/.config/elara/certs/server.crt -text -noout`

### FreeLLMAPI Connection Issues

```bash
# Check container health
docker inspect -f '{{.State.Health.Status}}' elara-freellmapi

# Check ollama connectivity
docker exec -it elara-ollama curl http://localhost:11434/api/tags

# Check freellmapi logs
docker logs -f elara-freellmapi
```

---

## Uninstallation

```bash
# Via CLI
elara uninstall

# Via script (non-interactive)
curl -fsSL https://raw.githubusercontent.com/elara-ai/elara/main/scripts/install.sh | bash -s -- --uninstall

# Manual removal
rm -rf ~/.local/share/elara
rm -rf ~/.config/elara
rm -f ~/.local/bin/elara
systemctl --user disable --now elara-server elara-worker elara-freellmapi
rm -rf ~/.config/systemd/user/elara-*.service
systemctl --user daemon-reload
```

---

## File Structure

```
~/.local/share/elara/
├── .venv/                      # Python virtual environment
├── deploy/
│   └── docker/
│       ├── docker-compose.yml
│       └── docker-compose.freellmapi.yml
├── scripts/
│   ├── install.sh
│   ├── update.sh
│   ├── rollback.sh
│   └── migrate.sh
└── logs/

~/.config/elara/
├── .env                        # Environment configuration
├── .env.example                # Template
├── rollbacks/                  # Update rollback points
└── systemd/
    ├── elara-server.service
    ├── elara-worker.service
    └── elara-freellmapi.service
```

---

## Support

- **GitHub:** https://github.com/elara-ai/elara
- **Issues:** https://github.com/elara-ai/elara/issues
- **Docs:** https://github.com/elara-ai/elara/blob/main/DEPLOYMENT.md

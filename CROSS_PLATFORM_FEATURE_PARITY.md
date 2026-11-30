# ELARA Cross-Platform Feature Parity Documentation

## Overview
ELARA is designed as a genuinely cross-platform application with one shared codebase
supporting Android Termux, Linux, macOS, and Windows. This document describes feature
parity, platform-specific capabilities, and limitations.

## Platform Support Matrix

| Feature | Termux (Android) | Linux | macOS | Windows |
|---------|-----------------|-------|-------|---------|
| **Core Chat** | ✅ Fully functional | ✅ Fully functional | ✅ Fully functional | ✅ Fully functional |
| **WhatsApp Integration** | ✅ Fully functional | ✅ Fully functional | ✅ Fully functional | ✅ Fully functional |
| **FreeLLM Provider** | ✅ OpenAI-compatible | ✅ OpenAI-compatible | ✅ OpenAI-compatible | ✅ OpenAI-compatible |
| **Ollama Provider** | ⚠️ May fail (no GPU) | ✅ If Ollama installed | ✅ If Ollama installed | ✅ If Ollama installed |
| **Gemini Provider** | ✅ If API key configured | ✅ If API key configured | ✅ If API key configured | ✅ If API key configured |
| **Background Execution** | ✅ `nohup` based | ✅ systemd/supervisor | ✅ launchd/background | ✅ background process |
| **Service Management** | ✅ Shell scripts | ✅ systemd service | ✅ launchd plist | ✅ GUI/taskbar |
| **Local Storage** | ✅ `/data/data/...` | ✅ `~/.elara/` | ✅ `~/Library/...` | ✅ `%APPDATA%/` |
| **Remote Access** | ✅ `0.0.0.0` binding | ✅ `0.0.0.0` binding | ✅ `0.0.0.0` binding | ✅ `0.0.0.0` binding |
| **Secure Mode (127.0.0.1)** | ✅ Configurable | ✅ Configurable | ✅ Configurable | ✅ Configurable |
| **Package Manager (`pkg`)** | ❌ Restricted | ✅ apt/dnf/pacman | ✅ brew/pip | ✅ winget/chocolatey |
| **Python Packages** | ⚠️ Limited | ✅ Full pip | ✅ Full pip | ✅ Full pip |
| **Independent Operation** | ✅ No laptop needed | ✅ Server mode | ✅ Server mode | ✅ Server mode |
| **WhatsApp Self-Chat** | ✅ Yes | ✅ Yes | ✅ Yes | ✅ Yes |

## Termux (Android) Specific Details

### What Works ✅
- **Core chat functionality** - Full natural language processing via FreeLLM
- **WhatsApp integration** - Self-chat, incoming messages, webhook processing
- **FreeLLM provider** - OpenAI-compatible API via `https://api.xkiro.com/v1`
- **Background execution** - Server runs via `nohup` in Termux background
- **Independent operation** - No laptop or external server required after install
- **Phone access** - Bind to `0.0.0.0` for LAN access from phone browser
- **WhatsApp self-chat** - Send messages to yourself from any device

### Limitations ⚠️
- **`pkg` command not accessible from `adb shell`** - Android permission restriction
  - Workaround: Use Termux app UI or manual `.apk` installation
- **`run-as com.termux`** - Not available (app not debuggable)
- **`su` not available** - Device not rooted
- **Some Python packages** - May need manual installation via pip in Termux
- **Ollama performance** - No GPU acceleration; may be slow on older devices

### Termux Installation Requirements
1. Termux APK installed (already verified on your device)
2. Python 3 available in Termux
3. Internet access for LLM API calls (FreeLLM at `api.xkiro.com`)
4. WiFi network for phone-to-ELARA connectivity

### Independent Operation Workflow (Termux)
```bash
# 1. Install ELARA (one-time)
sh /path/to/install_termux.sh

# 2. Configure .env (edit as needed)
nano /data/data/com.termux/files/home/.elara/.env

# 3. Start ELARA
sh /data/data/com.termux/files/home/start_elara.sh

# 4. Access from phone browser
#    http://192.168.1.x:8000

# 5. WhatsApp integration active
#    Messages processed via webhook
```

### Termux Feature Limitations vs Desktop
| Limitation | Termux | Desktop (Linux/macOS/Windows) |
|------------|--------|-------------------------------|
| GPU-accelerated Ollama | ❌ No GPU | ✅ Yes (if GPU available) |
| System service management | ⚠️ Shell scripts | ✅ systemd/launchd/services |
| Package manager access | ⚠️ Restricted | ✅ Full access |
| Background process persistence | ⚠️ `nohup` dependent | ✅ Service-managed |
| File system permissions | ⚠️ Sandboxed | ✅ Full access |
| Network binding defaults | `0.0.0.0` (LAN) | `127.0.0.1` (loopback) |

## Linux/macOS/Windows Specific Details

### Linux
- **Service management**: systemd user services
- **Package manager**: apt/dnf/pacman (system) + pip (Python)
- **Default binding**: `127.0.0.1` (secure, override via `ELARA_HOST=0.0.0.0`)
- **Storage**: `~/.elara/`
- **Background**: `systemctl --user start elara.service` or background process

### macOS
- **Service management**: launchd plists
- **Package manager**: Homebrew + pip
- **Default binding**: `127.0.0.1` (secure, override via `ELARA_HOST=0.0.0.0`)
- **Storage**: `~/Library/Application Support/.elara/`
- **Background**: `launchctl load ~/Library/LaunchAgents/com.sala.elara.plist`

### Windows
- **Service management**: Background processes (no Windows Service installed by default)
- **Package manager**: winget/chocolatey + pip
- **Default binding**: `127.0.0.1` (secure, override via `ELARA_HOST=0.0.0.0`)
- **Storage**: `%APPDATA%\.elara\`
- **Background**: Background PowerShell process or taskbar icon

## Feature Parity Summary

### ✅ Fully Parity Features (All Platforms)
1. **Core chat** - Natural language processing and response generation
2. **WhatsApp integration** - Self-chat, webhook processing, message handling
3. **FreeLLM provider** - OpenAI-compatible LLM calls
4. **Local data storage** - Persistent memories, sessions, configurations
5. **Auth bypass** - `ELARA_DISABLE_AUTH=***` for 401 status
6. **Provider routing** - Automatic fallback between ollama/freellm/gemini
7. **API endpoint consistency** - Same `/v1/*` endpoints across all platforms
8. **WhatsApp self-chat** - Send/receive messages from any phone

### ⚠️ Platform-Specific Features
- **Termux**: Phone-independent operation, WiFi access, touch-friendly
- **Linux**: Systemd services, full package manager access, GPU support
- **macOS**: launchd integration, native macOS aesthetics
- **Windows**: Taskbar integration, GUI configuration windows

### ❌ Known Limitations (Platform-Specific)
- **Termux**: `pkg` command inaccessible from `adb shell`
- **All platforms**: FreeLLM requires API key (rate limits may apply)
- **All platforms**: Ollama requires local installation and sufficient hardware
- **Termux**: No GPU acceleration for AI models

## Installation Workflows

### Termux (Independent - No Laptop Required)
```bash
# One-time installation
pkg install python  # If not already installed
cd /home/salaar/ELARA
sh install_termux.sh

# Start ELARA
sh /data/data/com.termux/files/home/start_elara.sh

# Access from phone
# http://192.168.1.x:8000
```

### Linux
```bash
# Using installer script
sh /home/salaar/ELARA/install_linux.sh

# Or manual pip install
pip3 install -e /home/salaar/ELARA

# Start with systemd
systemctl --user start elara.service

# Or background
ELARA_DISABLE_AUTH=*** ELARA_DEV_MODE=true python -m elara.pc_server
```

### macOS
```bash
# Using installer script
sh /home/salaar/ELARA/install_macos.sh

# Or manual pip install
python3 -m pip install -e /home/salaar/ELARA

# Start with launchctl
launchctl start com.sala.elara

# Or background
ELARA_DISABLE_AUTH=*** ELARA_DEV_MODE=true python3 -m elara.pc_server
```

### Windows
```bash
# Using installer script
PowerShell: & "C:\ELARA\install_windows.ps1"

# Or manual pip install
python -m pip install -e .\ELARA

# Start background
elara --start

# Or manual
ELARA_DISABLE_AUTH=*** ELARA_DEV_MODE=true python -m elara.pc_server
```

## Development Notes for Contributors

### Adding Platform Support
1. Add adapter in `src/elara/adapters/platform/` directory
2. Implement runtime adapter in `src/elara/adapters/runtime/`
3. Update `detect_and_configure()` in `src/elara/main.py`
4. Add platform-specific installer in `install_*.sh` or `install_*.ps1`
5. Update `CROSS_PLATFORM_FEATURE_PARITY.md`

### Cross-Platform Code Guidelines
1. Use `elara.adapters.platform` for detection, not `platform.system()` directly
2. All platform-specific behavior goes through adapters
3. New features must have adapter implementations for all 4 platforms
4. Default to secure settings (127.0.0.1) unless Termux-specific
5. Test each platform independently before release

### Testing Checklist Per Platform
- [ ] Server starts without errors
- [ ] `/health` returns 200
- [ ] `/chat` responds via configured provider
- [ ] `/v1/auth/me` returns 401 (auth bypass) or 200
- [ ] `/v1/agents/positions` returns data
- [ ] WhatsApp webhook functional
- [ ] Background execution works
- [ ] Server can be stopped gracefully
- [ ] Configuration persists across restarts

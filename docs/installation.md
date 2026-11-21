# ELARA Installation Guide

> **ELARA** — Personal AI Operating Layer  
> A self-hosted, privacy-first AI assistant with local LLM support, voice I/O, WhatsApp integration, and a web-based Command Center.

---

## Quick Start

```bash
# 1. Clone and enter the repository
git clone https://github.com/your-org/elara.git
cd elara

# 2. Run the bootstrap (installs deps, detects hardware, picks model)
python -m elara.bootstrap --provision-dependencies

# 3. Start the server
elara start

# 4. Open the Command Center
# http://127.0.0.1:8000/ui/
```

---

## System Requirements

| Component | Minimum | Recommended |
|-----------|---------|-------------|
| **OS** | Linux (Ubuntu 22.04+, Debian 12+, Arch, Fedora 38+) | Linux (same) |
| **CPU** | 4 cores, AVX2 support | 8+ cores, AVX2/AVX-512 |
| **RAM** | 8 GB | 16–32 GB |
| **GPU** | Optional (CPU inference works) | NVIDIA 8+ GB VRAM (RTX 3060 12GB, 4060, 4090) |
| **Disk** | 10 GB free | 50+ GB free (for models) |
| **Python** | 3.11+ (3.12/3.13 tested) | 3.12+ |
| **Network** | Localhost only (default) | LAN access optional |

> **Note:** ELARA runs entirely on your machine. No external API calls unless you configure a cloud provider (Gemini, FreeLLMAPI).

---

## Installation Methods

### Method 1: Automated Bootstrap (Recommended)

The bootstrap system handles dependencies, hardware detection, and model selection.

```bash
# Full bootstrap with dependency installation
python -m elara.bootstrap \
  --provision-dependencies \
  --install-model \
  --device-name "My ELARA" \
  --device-type desktop

# Options:
#   --ollama-url       Ollama endpoint (default: http://127.0.0.1:11434)
#   --magnitude-url    Magnitude endpoint (default: http://127.0.0.1:11435)
#   --state-path       Bootstrap state file (default: data/bootstrap_state.json)
```

**What bootstrap does:**
1. Detects OS, CPU, RAM, GPU (VRAM)
2. Installs Python dependencies via `uv`/`pip`
3. Checks Ollama/Magnitude availability
4. Recommends a local model based on VRAM
5. Optionally pulls the model
6. Writes `data/bootstrap_state.json` for resume

### Method 2: Manual Installation

```bash
# 1. Install system dependencies
# Ubuntu/Debian:
sudo apt update && sudo apt install -y python3.12 python3.12-venv git curl ffmpeg portaudio19-dev

# Arch:
sudo pacman -S python git curl ffmpeg portaudio

# Fedora:
sudo dnf install python3.12 git curl ffmpeg portaudio-devel

# 2. Create virtual environment
python3.12 -m venv .venv
source .venv/bin/activate

# 3. Install ELARA in development mode
pip install -e .

# 4. Install optional voice dependencies
pip install vosk faster-whisper edge-tts piper-tts

# 5. Run bootstrap
python -m elara.bootstrap --provision-dependencies
```

### Method 3: Systemd Service (Production)

```bash
# Install as systemd service (runs on boot, auto-restart)
sudo elara bootstrap install-systemd

# Or manually:
# 1. Create service file at /etc/systemd/system/elara.service
# 2. sudo systemctl daemon-reload
# 3. sudo systemctl enable --now elara

# Check status
elara status
# Or: systemctl status elara
```

---

## Post-Install Configuration

### Environment Variables

Create `.env` in the project root or `/etc/elara/.env`:

```bash
# Core
ELARA_ENV=production
ELARA_LOG_LEVEL=INFO
ELARA_DEFAULT_PROVIDER=ollama
ELARA_OLLAMA_URL=http://127.0.0.1:11434
ELARA_DEFAULT_MODEL=llama3.1:8b

# Optional: Cloud providers
GEMINI_API_KEY=your-key-here
GEMINI_MODEL=gemini-2.5-flash
ELARA_FREE_LLM_BASE_URL=http://127.0.0.1:3001/v1
ELARA_FREE_LLM_MODEL=auto

# Security
ELARA_API_KEY=generate-with-openssl-rand-hex-32

# WhatsApp (optional)
ELARA_WHATSAPP_ENABLED=true
ELARA_WHATSAPP_VERIFY_TOKEN=your-32-char-token
ELARA_WHATSAPP_ACCESS_TOKEN=your-32-char-token
ELARA_WHATSAPP_WORKER_PORT=8081

# Memory
ELARA_MEMORY_PATH=data/memories.json
```

### Provider Setup

| Provider | Type | Setup |
|----------|------|-------|
| **Ollama** | Local | `curl -fsSL https://ollama.com/install.sh \| sh` then `ollama pull llama3.1:8b` |
| **FreeLLMAPI** | Local | Run OpenAI-compatible server on port 3001 |
| **Gemini** | Cloud | Get API key from Google AI Studio |
| **Magnitude** | Local | Custom inference server on port 11435 |

### First Run Wizard

```bash
# Launch interactive onboarding (also runs automatically on first `elara start`)
elara onboard

# Or open the web wizard:
# http://127.0.0.1:8000/onboarding/
```

The wizard guides you through:
1. **Environment Check** — Verifies installation, network, dashboard URL
2. **AI Provider** — Select and test Ollama/FreeLLMAPI/Gemini
3. **WhatsApp** — Optional QR pairing for self-chat
4. **Complete** — Opens Command Center

---

## Verification

```bash
# Health check
elara doctor

# Full status (server, providers, agents, monitoring)
elara status

# Test chat
elara chat "Hello ELARA"

# Check API
curl http://127.0.0.1:8000/health
curl -H "X-API-Key: $ELARA_API_KEY" http://127.0.0.1:8000/status
```

Expected output:
```json
{
  "status": "online",
  "service": "elara",
  "provider": "ollama",
  "model": "llama3.1:8b",
  "ollama": "online",
  "visuals": { "ready": true, "engine": { "name": "three", "version": "r158" } },
  "monitoring": { "healthy": true, "agent_healthy": true, "server_healthy": true }
}
```

---

## Directory Structure

```
~/.elara/                    # User data (config, memory, vault, WhatsApp session)
├── config.yaml              # User config (managed by `elara config`)
├── memories.json            # Long-term memory
├── vault.enc                # Encrypted credential vault
├── audit.log                # Security audit log
├── whatsapp/
│   ├── session.db           # WhatsApp session (neonize)
│   └── media/               # Downloaded media
└── logs/                    # Server logs

/opt/elara/                  # System installation (systemd)
├── current/                 # Active version symlink
├── versions/                # Versioned releases
└── backups/                 # Rollback snapshots
```

---

## Uninstallation

```bash
# Interactive uninstall (preserves data by default)
elara uninstall

# Force remove everything
elara uninstall --force

# Keep user data and config
elara uninstall --keep-data --keep-config
```

---

## Common Issues

| Issue | Solution |
|-------|----------|
| `ModuleNotFoundError: elara` | Run `pip install -e .` from project root |
| Ollama connection refused | `ollama serve` or check `ELARA_OLLAMA_URL` |
| GPU not detected | Install NVIDIA drivers + `nvidia-container-toolkit` |
| Port 8000 in use | Change port in config or stop conflicting service |
| WhatsApp QR not loading | Check worker logs: `elara logs --agent whatsapp` |
| Permission denied on vault | Fix keyring: `elara repair --fix` |

---

## Next Steps

- [Onboarding Guide](onboarding.md) — Complete first-run setup
- [CLI Commands Reference](commands.md) — All `elara` commands
- [Features Overview](features.md) — What ELARA can do
- [Voice Setup](voice.md) — STT/TTS/Wake-word configuration

---

## Roman Urdu Version / رومن اردو ورژن

> **ELARA** — شحصی AI آپریٹنگ لیئر  
> خود مختار، پرائیویسی-فرسٹ AI اسسٹنٹ جو لوکل LLM سپورٹ، آواز انپٹ/آؤٹپٹ، واٹس ایپ انٹیگریشن، اور ویب-بیسڈ کمانڈ سینٹر کے ساتھ آتی ہے۔

### فوری شروعات

```bash
# 1. ریپوزٹوری کلون کریں اور اندر جائیں
git clone https://github.com/your-org/elara.git
cd elara

# 2. بوٹ اسٹراپ چلائیں (ڈپنڈینسیز انسٹال کرتا ہے، ہارڈویئر ڈٹیکٹ کرتا ہے، ماڈل منتخب کرتا ہے)
python -m elara.bootstrap --provision-dependencies

# 3. سرور شروعات کریں
elara start

# 4. کمانڈ سینٹر کھولیں
# http://127.0.0.1:8000/ui/
```

### نظام کی ضروریات

| جزو | کم از کم | تجویز کردہ |
|--------|-----------|----------------|
| **OS** | لینکس (اوبونٹو 22.04+، دبین 12+، آرچ، فیڈورا 38+) | لینکس (وہی) |
| **CPU** | 4 کور، AVX2 سپورٹ | 8+ کور، AVX2/AVX-512 |
| **RAM** | 8 GB | 16–32 GB |
| **GPU** | اہم نہیں (CPU انفرنس کام کرتا ہے) | اینوڈیا 8+ GB VRAM (RTX 3060 12GB، 4060، 4090) |
| **ڈسک** | 10 GB خالی | 50+ GB خالی (ماڈلز کے لیے) |
| **پایتھون** | 3.11+ (3.12/3.13 ٹیسٹڈ) | 3.12+ |
| **نیٹ ورک** | صرف لوکل ہوسٹ (ڈیفالٹ) | LAN رسائی اختیاری |

> **نوٹ:** ELARA پورے طور پر آپ کی مشین پر چلتی ہے۔ کوئی بیرونی API کال نہیں جب تک آپ کلاؤڈ فراہم کننڈہ (Gemini، FreeLLMAPI) کنفیگر نہ کریں۔

### انسٹالیشن کے طریقے

#### طریقہ 1: آٹومیٹڈ بوٹ اسٹراپ (تجویز کردہ)

بوٹ اسٹراپ سسٹم ڈپنڈینسیز، ہارڈویئر ڈٹیکشن، اور ماڈل سیلکشن کو ہینڈل کرتا ہے۔

```bash
# مکمل بوٹ اسٹراپ ڈپنڈینسی انسٹالیشن کے ساتھ
python -m elara.bootstrap \
  --provision-dependencies \
  --install-model \
  --device-name "My ELARA" \
  --device-type desktop

# آپشنز:
#   --ollama-url       Ollama ایڈ پوائنٹ (ڈیفالٹ: http://127.0.0.1:11434)
#   --magnitude-url    Magnitude ایڈ پوائنٹ (ڈیفالٹ: http://127.0.0.1:11435)
#   --state-path       بوٹ اسٹریٹ فائل (ڈیفالٹ: data/bootstrap_state.json)
```

**بوٹ اسٹراپ کیا کرتا ہے:**
1. OS، CPU، RAM، GPU (VRAM) ڈٹیکٹ کرتا ہے
2. `uv`/`pip` ذریعے Python ڈپنڈینسیز انسٹال کرتا ہے
3. Ollama/Magnitude کی دستیابی چیک کرتا ہے
4. VRAM کی بنیاد پر لوکل ماڈل تجویز کرتا ہے
5. اختیاری طور پر ماڈل پل کرتا ہے
6. `data/bootstrap_state.json` لکھتا ہے ریزوم کے لیے

#### طریقہ 2: مینوئل انسٹالیشن

```bash
# 1. سسٹم ڈپنڈینسیز انسٹال کریں
# Ubuntu/Debian:
sudo apt update && sudo apt install -y python3.12 python3.12-venv git curl ffmpeg portaudio19-dev

# Arch:
sudo pacman -S python git curl ffmpeg portaudio

# Fedora:
sudo dnf install python3.12 git curl ffmpeg portaudio-devel

# 2. ورچوئل انوائرمنٹ بنائیں
python3.12 -m venv .venv
source .venv/bin/activate

# 3. ELARA کو ڈویلپمنٹ موڈ میں انسٹال کریں
pip install -e .

# 4. اختیاری آواز کی ڈپنڈینسیز انسٹال کریں
pip install vosk faster-whisper edge-tts piper-tts

# 5. بوٹ اسٹراپ چلائیں
python -m elara.bootstrap --provision-dependencies
```

#### طریقہ 3: Systemd سروس (پروڈکشن)

```bash
# Systemd سروس کے طور پر انسٹال کریں (بوٹ پر چلتا ہے، آٹو-ریسٹرٹ)
sudo elara bootstrap install-systemd

# یا مینوئل طور پر:
# 1. سروس فائل بنائیں /etc/systemd/system/elara.service پر
# 2. sudo systemctl daemon-reload
# 3. sudo systemctl enable --now elara

# اسٹیٹس چیک کریں
elara status
# یا: systemctl status elara
```

---

## انسٹالیشن کے بعد کنفیگریشن

### ماحولیاتی متغیرات

پروجیکٹ روٹ میں `.env` بنائیں یا `/etc/elara/.env` پر:

```bash
# کور
ELARA_ENV=production
ELARA_LOG_LEVEL=INFO
ELARA_DEFAULT_PROVIDER=ollama
ELARA_OLLAMA_URL=http://127.0.0.1:11434
ELARA_DEFAULT_MODEL=llama3.1:8b

# اختیاری: کلاؤڈ فراہم کنندے
GEMINI_API_KEY=your-key-here
GEMINI_MODEL=gemini-2.5-flash
ELARA_FREE_LLM_BASE_URL=http://127.0.0.1:3001/v1
ELARA_FREE_LLM_MODEL=auto

# سیکیورٹی
ELARA_API_KEY=openssl-rand-hex-32 سے جنریٹ کریں

# واٹس ایپ (اختیاری)
ELARA_WHATSAPP_ENABLED=true
ELARA_WHATSAPP_VERIFY_TOKEN=your-32-char-token
ELARA_WHATSAPP_ACCESS_TOKEN=your-32-char-token
ELARA_WHATSAPP_WORKER_PORT=8081

# میموری
ELARA_MEMORY_PATH=data/memories.json
```

### فراہم کنندے کا سیٹ اپ

| فراہم کنندہ | قسم | سیٹ اپ |
|-------------|------|-------|
| **Ollama** | لوکل | `curl -fsSL https://ollama.com/install.sh \| sh` پھر `ollama pull llama3.1:8b` |
| **FreeLLMAPI** | لوکل | اوپن‌ایآئی-کمپیٹیبل سرور پورٹ 3001 پر چلائیں |
| **Gemini** | کلاؤڈ | Google AI Studio سے API کلید حاصل کریں |
| **Magnitude** | لوکل | کسٹم انفرنس سرور پورٹ 11435 پر |

### پہلا ران وو zarڈ

```bash
# انٹرایکٹیو آن بورڈنگ لانچ کریں (پہلے `elara start` پر اتوماتک چلتا ہے)
elara onboard

# یا ویب وو zarڈ کھولیں:
# http://127.0.0.1:8000/onboarding/
```

وو zarڈ آپ کو گائیڈ کرتا ہے:
1. **ماحول چیک** — انسٹالیشن، نیٹ ورک، ڈیش بورڈ URL کی تصدیق کرتا ہے
2. **AI فراہم کنندہ** — Ollama/FreeLLMAPI/Gemini کو سلیکٹ اور ٹیسٹ کرتا ہے
3. **واٹس ایپ** — اختیاری QR پیئرنگ سیلف-چیٹ کے لیے
4. **مکمل** — کمانڈ سینٹر کھولتا ہے

---

## توثیق

```bash
# صحت چیک
elara doctor

# مکمل اسٹیٹس (سرور، فراہم کنندے، ایجنٹس، مانیٹرنگ)
elara status

# چیٹ ٹیسٹ
elara chat "Hello ELARA"

# API چیک کریں
curl http://127.0.0.1:8000/health
curl -H "X-API-Key: $ELARA_API_KEY" http://127.0.0.1:8000/status
```

متوقع آؤٹ پٹ:
```json
{
  "status": "online",
  "service": "elara",
  "provider": "ollama",
  "model": "llama3.1:8b",
  "ollama": "online",
  "visuals": { "ready": true, "engine": { "name": "three", "version": "r158" } },
  "monitoring": { "healthy": true, "agent_healthy": true, "server_healthy": true }
}
```

---

## ڈائریکٹری струкچر

```
~/.elara/                    # صارف کا ڈٹا (کنفیگ، میموری، واؤلٹ، واٹس ایپ سیشن)
├── config.yaml              # صارف کنفیگ (`elara config` سے منیج)
├── memories.json            # طویل میعاد میموری
├── vault.enc                # انکرپٹڈ کریڈینشل واؤلٹ
├── audit.log                # سیکیورٹی آڈٹ لاگ
├── whatsapp/
│   ├── session.db           # واٹس ایپ سیشن (neonize)
│   └── media/               # ڈاؤن لوڈڈ میڈیا
└── logs/                    # سرور لاگز

/opt/elara/                  # سسٹم انسٹالیشن (systemd)
├── current/                 # فعال ورژن سیمبولک لنک
├── versions/                # ورژنڈ رلیز
└── backups/                 # رول بیک سینپ شاٹس
```

---

## ان انسٹالیشن

```bash
# انٹرایکٹیو ان انسٹال (ڈیفالٹ طور پر ڈٹا محفوظ کرتا ہے)
elara uninstall

# جوبرڈھ ڈھنگ سے سب کچھ ہٹائیں
elara uninstall --force

# صارف کا ڈٹا اور کنفیگ محفوظ رکھیں
elara uninstall --keep-data --keep-config
```

---

## عام مسائل

| مسئلہ | حل |
|--------|------|
| `ModuleNotFoundError: elara` | `pip install -e .` چلائیں پروجیکٹ روٹ سے |
| Ollama کنکشن رفض | `ollama serve` یا `ELARA_OLLAMA_URL` چیک کریں |
| GPU ڈٹیکٹ نہیں ہوا | اینوڈیا ڈرائیورز + `nvidia-container-toolkit` انسٹال کریں |
| پورٹ 8000 مصروف | کنفیگ میں پورٹ بدلیں یا متنازع سروس روکیں |
| واٹس ایپ QR لوڈ نہیں ہو رہا | ورکر لاگز چیک کریں: `elara logs --agent whatsapp` |
| واؤلٹ پر پرمیشن انکار | کی رنگ درست کریں: `elara repair --fix` |

---

## اگلے مراحل

- [آن بورڈنگ گائیڈ](onboarding.md) — پہلا ران سیٹ اپ مکمل کریں
- [CLI کمانڈز ریفرنس](commands.md) — تمام `elara` کمانڈز
- [فیچرز کلیہ](features.md) — ELARA کیا کر سکتی ہے
- [آواز سیٹ اپ](voice.md) — STT/TTS/ویک-ворڈ کنفیگریشن
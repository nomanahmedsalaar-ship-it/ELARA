# ELARA Integrations Guide

> **ELARA** — Personal AI Operating Layer  
> Guide to ELARA's integrations: WhatsApp, providers, tools, voice, and more.

---

## WhatsApp Integration

ELARA connects to WhatsApp via a dedicated channel, allowing you to message your AI assistant directly from your phone.

### How It Works

```
WhatsApp (your phone) → WhatsApp Worker → Webhook → ELARA Core → Response
```

### Setup

1. **Enable WhatsApp** in environment:
   ```bash
   ELARA_WHATSAPP_ENABLED=true
   ELARA_WHATSAPP_VERIFY_TOKEN=your-32-char-token
   ELARA_WHATSAPP_ACCESS_TOKEN=your-32-char-token
   ELARA_WHATSAPP_WORKER_PORT=8081
   ```

2. **Start the server** (WhatsApp worker starts automatically on first run):
   ```bash
   elara start
   ```

3. **Run onboarding** to pair your phone:
   ```bash
   elara onboard
   ```
   - Select **Connect WhatsApp** in the wizard
   - A QR code is generated
   - Scan with your phone
   - Approve the pairing

### Configuration

| Setting | Default | Description |
|---------|---------|-------------|
| `enabled` | `false` | Enable WhatsApp channel |
| `worker_port` | `8081` | Worker process port |
| `worker_host` | `127.0.0.1` | Worker bind address |
| `verify_token` | `""` | Webhook verification token (32+ chars) |
| `access_token` | `""` | Worker API token (32+ chars) |
| `session_db` | `~/.elara/whatsapp/session.db` | Session database |
| `media_dir` | `~/.elara/whatsapp/media` | Media storage |
| `allowed_jids` | `[]` | Allowed sender JIDs (empty = all self-chat) |
| `reply_prefix` | `"☤ *ELARA*\n────────────\n"` | Reply format |
| `max_message_length` | `4096` | Max message length |
| `chunk_delay_ms` | `300` | Chunk delay for long messages |
| `voice_enabled` | `true` | Voice message support |
| `voice_sample_rate` | `48000` | Voice sample rate |
| `voice_channels` | `1` | Voice channels |
| `session_ttl_hours` | `24` | Session TTL |
| `health_check_interval_seconds` | `10` | Health check interval |

### API

WhatsApp routes are registered on the FastAPI app at startup:

- **Webhook** — Receives incoming messages
- **Worker API** — Inter-process communication
- **Onboarding endpoints** — QR generation, status, retry, disconnect, resume

### Dashboard

- WhatsApp status appears in onboarding wizard
- WhatsApp worker logs available via `elara logs --agent whatsapp`

### Security

- Verify token and access token must be 32+ characters
- Allowed JIDs restrict which senders can message
- Session DB and media stored in user data directory
- Audit log records WhatsApp events

---

## AI Provider Integrations

ELARA supports multiple AI providers, configurable via `elara config providers` or the onboarding wizard.

### Supported Providers

| Provider | Type | Setup |
|----------|------|-------|
| **Ollama** | Local | `curl -fsSL https://ollama.com/install.sh \| sh` then `ollama pull llama3.1:8b` |
| **FreeLLMAPI** | Local | Run OpenAI-compatible server on port 3001 |
| **Gemini** | Cloud | Get API key from Google AI Studio |
| **Magnitude** | Local | Custom inference server on port 11435 |

### Provider Settings (via `elara config`)

| Config Key | Description |
|------------|-------------|
| `server.default_provider` | Default provider: `ollama`, `gemini`, `freellm`, `magnitude` |
| `server.ollama_url` | Ollama endpoint (default: `http://127.0.0.1:11434`) |
| `server.ollama_timeout` | Ollama timeout in seconds (default: 180) |
| `server.gemini_api_key` | Gemini API key |
| `server.gemini_model` | Gemini model (default: `gemini-2.5-flash`) |
| `server.gemini_live_model` | Gemini Live model for voice |
| `server.freellm_base_url` | FreeLLM base URL |
| `server.freellm_model` | FreeLLM model |
| `server.freellm_api_key` | FreeLLM API key |
| `server.freellm_timeout` | FreeLLM timeout |
| `server.default_model` | Default model |

### Provider Router

The provider router (`elara.providers.router`) selects the appropriate provider based on settings and routes requests to the correct backend.

---

## Tools Registry

ELARA provides a rich set of tools accessible to agents via the `ToolRegistry`.

### Tool Categories

| Category | Tools |
|----------|-------|
| **File** | `file_read`, `file_write`, `file_list`, `file_search`, `file_move`, `file_delete` |
| **Edit** | `file_edit`, `patch` |
| **Info** | `file_info` |
| **Search** | `web_search`, `web_extract` |
| **Math** | `calculator` |
| **Code** | `execute_code` |
| **Process** | `process_manage` |
| **Task** | `delegate_task`, `todo_list`, `cronjob_manage` |
| **Decision** | `decision_adapter`, `decision_parser`, `decision_runner` |
| **Approval** | `approval`, `approval_request`, `approval_policy`, `approval_manager` |
| **Vision** | `vision` (image analysis) |
| **Voice** | `stt` (speech-to-text), `text_to_speech`, `wakeword` |
| **Terminal** | `terminal` (with policy) |
| **MCP** | `mcp_connections` (Model Context Protocol) |
| **Connections** | `manage_connections` |
| **Skills** | `skills` |
| **Database** | `registry` |

### Tool Management

```bash
# List all tools
elara tools list

# Enable a tool
elara tools enable file_read

# Disable a tool
elara tools disable file_read

# Show tool details
elara tools info file_read
```

### Tool Registry API

```python
from elara.tools.registry import ToolRegistry
from elara.tools.base import Tool

registry = ToolRegistry()

# Register a tool
tool = MyTool()
registry.register(tool)

# List all tools
tools = registry.list()

# Get a tool
tool = registry.get("file_read")
```

---

## Voice Integrations

See the [Voice Guide](voice.md) for complete details. Voice capabilities use:

- **STT**: Vosk (offline) or Faster Whisper (offline)
- **TTS**: Edge TTS (online) or Piper (offline)
- **Wake word**: Vosk-based detection
- **Live**: WebSocket bidirectional voice streaming via `/ws/live`

---

## MCP (Model Context Protocol)

ELARA supports MCP for standardized tool and resource access:

- **MCP catalog** — `elara.agents.mcp.catalog` manages available MCP servers
- **MCP client** — `elara.agents.mcp.client` connects to MCP servers
- **MCP state** — `elara.agents.mcp.state` tracks connection state

---

## API & Authentication

### API Key

ELARA requires an API key for protected endpoints. Set via:

```bash
export ELARA_API_KEY=$(openssl rand -hex 32)
```

The API key is used for:
- **Header auth**: `X-API-Key: <key>`
- **JWT bearer**: `Authorization: Bearer <token>`

### Public Endpoints

| Endpoint | Description |
|----------|-------------|
| `/health` | Server health check |
| `/docs` | API documentation (Swagger UI) |
| `/openapi.json` | OpenAPI schema |
| `/redoc` | API documentation (ReDoc) |
| `/onboarding/` | Onboarding wizard |

### Protected Prefixes

| Prefix | Description |
|--------|-------------|
| `/v1/auth/` | Authentication endpoints |
| `/v1/service/` | Service endpoints |

### CORS

CORS is configured for localhost origins by default. Override via:

```bash
export ELARA_CORS_ORIGINS="http://127.0.0.1:8000,http://myhost:8000"
```

### WebSocket

- `/ws/live` — Live voice chat (Gemini Live required)
- `/v1/live` — Log streaming and cell events

### Dev Mode

```bash
export ELARA_DEV_MODE=true
```

Dev mode allows localhost to bypass API key auth for `/v1/*` and `/static/*`.

---

## Dashboard Integrations

The Command Center integrates with all systems:

### Navigation

| Page | Shortcut |
|------|----------|
| Dashboard | `1` |
| Chat | `2` |
| Agents | `3` |
| Memory | `4` |
| Notifications | `5` |
| Security | `6` |
| Settings | `7` |

### Keyboard Shortcuts

| Shortcut | Action |
|----------|--------|
| `⌘K` | Global search |
| `⌘⇧P` | Command palette |
| `⌘N` | Notifications |
| `⌘⇧T` | Toggle theme |
| `F11` | Fullscreen |

### Dashboard Panels

- **Dashboard** — Colony health, memory layers, system resources, alerts
- **Chat** — Full-featured chat interface
- **Agents** — Colony map, agent list, agent details
- **Memory** — Memory explorer with tabs
- **Notifications** — Notification filtering and management
- **Security** — Threat status, audit log, vulnerability scan
- **Settings** — Appearance, API, notifications, shortcuts, advanced

---

## Notifications

The notification system broadcasts alerts across the dashboard:

| Type | Description |
|------|-------------|
| Alerts | System alerts and health warnings |
| Task Updates | Task creation and completion |
| Agent Events | Agent start/stop/health |
| System | System-level notifications |
| Security | Security events |

### Controls

```bash
# Mark all notifications as read
# (via dashboard UI)
```

---

## Roman Urdu Version / رومن اردو ورژن

### واٹس ایپ انٹیگریشن

ELARA واٹس ایپ کے ساتھ ایک مخصوص چینل کے ذریعے جڑتا ہے، جس سے آپ اپنے فون سے اپنے AI اسسٹنٹ کے ساتھ بات چیت کر سکتے ہیں۔

**کیسے کام کرتا ہے:**
```
واٹس ایپ (اپنا فون) → واٹس ایپ ورکر → ویب ہنڈلر → ELARA کور → جواب
```

### سیٹ اپ

1. **واٹس ایپ کو فعال کریں** ماحولیاتی میں:
   ```bash
   ELARA_WHATSAPP_ENABLED=true
   ELARA_WHATSAPP_VERIFY_TOKEN=your-32-char-token
   ELARA_WHATSAPP_ACCESS_TOKEN=your-32-char-token
   ELARA_WHATSAPP_WORKER_PORT=8081
   ```

2. **سرور شروع کریں** (پہلا ران پر خودکار طور پر واٹس ایپ ورکر شروع ہوتا ہے):
   ```bash
   elara start
   ```

3. **آن بورڈنگ لانچ کریں** اور فون کا پیئر کرائیں:
   ```bash
   elara onboard
   ```
   - وو زارڈ میں **واٹس ایپ سے جڑیں** کا انتخاب کریں
   - ایک QR کوڈ جنریٹ ہوتا ہے
   - اپنے فون سے اسے اسکرین کروائیں
   - پیئرنگ کی تصدیق کریں

### تنظیم

| تنظیم | ڈیفالٹ | وضاحت |
|---------|---------|-------------|
| `enabled` | `false` | واٹس ایپ چینل کو فعال کریں |
| `worker_port` | `8081` | ورکر کا پورٹ |
| `worker_host` | `127.0.0.1` | ورکر بائن ایڈریس |
| `verify_token` | `""` | ویب ہنڈلر کی تصدیق تھیکن (32+ حروف) |
| `access_token` | `""` | ورکر ایپ ایا تو تھیکن (32+ حروف) |
| `session_db` | `~/.elara/whatsapp/session.db` | سیشن ڈی بی |
| `media_dir` | `~/.elara/whatsapp/media` | میڈیا اسٹوریج |
| `allowed_jids` | `[]` | منظور شدہ بھیجوں کی JID (خالی = تمام خود چیٹ) |
| `reply_prefix` | `"☤ *ELARA*\n────────────\n"` | جواب کی شکل |
| `max_message_length` | `4096` | زیادہ سے زیادہ پیغام کی لمبائی |
| `chunk_delay_ms` | `300` | طویل پیغامات کے لیے چنک ڈیلے |
| `voice_enabled` | `true` | آواز کے پیگمنٹ کی سلاح |
| `voice_sample_rate` | `48000` | آواز کی نمبر کی رفتار |
| `voice_channels` | `1` | آواز کے چینل |
| `session_ttl_hours` | `24` | سیشن کی عرصہ |
| `health_check_interval_seconds` | `10` | صحت چیک کی عرصہ |

### ای پی ایس

واٹس ایپ کے راوٹس فیسٹ ای پی ایس ایپ پر شروع ہوتے ہیں:
- **ویب ہنڈلر** — آن بھیجے پیغامات استقبال کرتا ہے
- **ورکر ایپ** — پروسیس کے درمیان ظاہر کوئی بھی پھنڈنا
- **آن بورڈنگ ایپ ایس** — QR جنریٹ، اسٹیٹس، ریٹری، ڈس کانکٹ، ری سیٹ

### ڈیش بورڈ

- واٹس ایپ کی اسٹیٹیس آن بورڈنگ وو زارڈ میں ظاہر ہوتی ہے
- واٹس ایپ ورکر لاگز `elara logs --agent whatsapp` کے ذریعے دستیاب ہیں

### سیکیورٹی

- ویریفک تھیکن اور ایپ ایسٹیکن کو 32+ حروف کا ہونا چاہیے
- منظور شدہ JID وہ کس صارف کے ساتھ پیغام کیا جا سکتا ہے وہ پہچان لیتا ہے
- سیشن ڈی بی اور میڈیا کے استعمال کے لیے صارف کا ڈیٹا کا ڈائریکٹری مستقل ہے
- آڈٹ لاگ واٹس ایپ کے ایونٹس کو لاگ کرتا ہے

---

## AI فراہم کنندہ انٹیگریشن

ELARA متعدد AI فراہم کنندہ کی حمایت کرتی ہے، جو `elara config providers` یا آن بورڈنگ وو زارڈ کے ذریعے تنظیم کی جا سکتی ہے۔

### مقبول فراہم کنندگان

| فراہم کنندہ | قسم | سیٹ اپ |
|-------------|------|-------|
| **Ollama** | لوکل | `curl -fsSL https://ollama.com/install.sh \| sh` پھر `ollama pull llama3.1:8b` |
| **FreeLLMAPI** | لوکل | پورٹ 3001 پر اوپن‌ایشم-مطابق سرور چلائیں |
| **Gemini** | کلاؤڈ | گوگل ایل ایس ٹی سے API کلید حاصل کریں |
| **Magnitude** | لوکل | کسٹم انفرنس سرور پورٹ 11435 پر |

### فراہم کنندہ کی تنظیمات (`elara config` کے ذریعے)

| کنفیگر فیق | وضاحت |
|------------|-------------|
| `server.default_provider` | ڈیفالٹ فراہم کنندہ: `ollama`, `gemini`, `freellm`, `magnitude` |
| `server.ollama_url` | Ollama ایڈ پونٹ |
| `server.ollama_timeout` | Ollama کا ٹائم آؤٹ |
| `server.gemini_api_key` | Gemini API کلید |
| `server.gemini_model` | Gemini کا ماڈل |
| `server.gemini_live_model` | جیمینی لائو میمول |
| `server.freellm_base_url` | FreeLLM کا بیس یو آر |
| `server.freellm_model` | FreeLLM کا ماڈل |
| `server.freellm_api_key` | FreeLLM API کلید |
| `server.freellm_timeout` | FreeLLM کا ٹائم آؤٹ |
| `server.default_model` | ڈیفالٹ ماڈل |

---

## ٹولز ریجسٹری

ELARA کو ایجنٹس کے لیے منظم ٹولز فراہم کرتا ہے۔

### ٹول کی اقسام

| قسم | ٹولز |
|----------|-------|
| **فائل** | `file_read`, `file_write`, `file_list`, `file_search`, `file_move`, `file_delete` |
| **ایڈٹ** | `file_edit`, `patch` |
| **انفو** | `file_info` |
| **سرچ** | `web_search`, `web_extract` |
| **ریاضی** | `calculator` |
| **کود** | `execute_code` |
| **پروسس** | `process_manage` |
| **ٹاسک** | `delegate_task`, `todo_list`, `cronjob_manage` |
| **تشریف** | `decision_adapter`, `decision_parser`, `decision_runner` |
| **اختیار** | `approval`, `approval_request`, `approval_policy`, `approval_manager` |
| **ویشن** | `vision` (تصویر کا تجزیہ) |
| **آواز** | `stt` (بولے کا متن میں ترجمہ)، `text_to_speech`، `wakeword` |
| **ٹرمینل** | `terminal` (کے ساتھ پالیسی) |
| **MCP** | `mcp_connections` (مودل کنٹیکس پرتکل) |
| **کنکشنز** | `manage_connections` |
| **سکیلز** | `skills` |
| **ڈیٹا بیس** | `registry` |

### ٹول مینجمنٹ

```bash
# تمام ٹولز کی لنک
elara tools list

# کوئی بھی ٹول انبی
elara tools enable file_read

# کوئی بھی ٹول ڈس ایبل
elara tools disable file_read

# ٹول کی تفصیل دکھائیں
elara tools info file_read
```

---

## آواز کی انٹیگریشن

آوازی صلاحیتوں کے لیے `stt`، `tts`، `wakeword`، اور `text_to_speech` استعمال کیے جاتے ہیں۔ مکمل تفصیل کے لیے [آواز کی رہنمائی](voice.md) دیکھیں۔

---

## API اور تصدیق

### API کلید

ELARA کے محافظت کارے ای پی کے لیے ایک پی کلید کی ضرورت ہے۔ contingent کے ذریعے سیٹ کریں:

```bash
export ELARA_API_KEY=$(openssl rand -hex 32)
```

API کلید کا استعمال ہوتا ہے:
- **ہیڈر کی تصدیق**: `X-API-Key: <key>`
- **JWT بیئر**: `Authorization: Bearer <token>`

### مستقبل ایپ ایس

| ایپ ایس | وضاحت |
|----------|-------------|
| `/health` | سرور کی صحت چیک |
| `/docs` | API کی دستاویز (Swagger UI) |
| `/openapi.json` | اوپن ایپ لاے اسکیما |
| `/redoc` | API کی دستاویز (ReDoc) |
| `/onboarding/` | آن بورڈنگ وو زارڈ |

### محافظت کارے پریفکس

| پریفکس | وضاحت |
|--------|-------------|
| `/v1/auth/` | تصدیق کے ایپ ایس |
| `/v1/service/` | سروس کے ایپ ایس |

### CORS

Cord کو ڈیفالٹ کے طور پر لوکل ہوسٹ پریفکس کے لیے ترتیب دیا گیا ہے۔ contingent کے ذریعے اوور رائیڈ کریں:

```bash
export ELARA_CORS_ORIGINS="http://127.0.0.1:8000,http://myhost:8000"
```

### ویس بے کوکے

- `/ws/live` — زندگی بھر کی آواز کی چیٹ (Gemini Live کی ضرورت)
- `/v1/live` — لاگ کی اسٹریمنگ اور سیل ایونٹس

---

## ڈیش بورڈ کی انٹیگریشن

کمانڈ سینٹر تمام سسٹمز کے ساتھ انٹیگر ہے۔

### نیویگیشن

| پینل | کیبورد شارٹ |
|------|----------|
| ڈیش بورڈ | `1` |
| چیٹ | `2` |
| ایجنٹس | `3` |
| میموری | `4` |
| نیوشنس | `5` |
| سیکیورٹی | `6` |
| تنظیمات | `7` |

### کیبورد شارٹ کٹس

| شارٹ کٹ | عمل |
|----------|------|
| `⌘K` | گلوبل سرچ |
| `⌘⇧P` | کامانڈ پلٹ |
| `⌘N` | نیوشنس |
| `⌘⇧T` | تھیم ٹوگل |
| `F11` | فول اسکرین |

### ڈیش بورڈ پینل

- **ڈیش بورڈ** — کولنی صحت، میموری لیریوز، سسٹم کے کے سےمنابع، اینالٹس
- **چیٹ** — مکمل فیچرڈ چیٹ انٹرفیس
- **ایجنٹس** — کولنی میپ، ایجنٹ لن، ایجنٹ ڈیٹیلز
- **میموری** — میموری ایکسپلوئر کے ساتھ ٹیبز
- **نیوشنس** — نیوشنس فیلٹرنگ اور مینجمنٹ
- **سیکیورٹی** — تھرٹ سٹیٹس، آڈٹ لاگ، وولنر 부울 اسکن
- **تنظیمات** — ظہور، ایپ، نیوشنس، شارٹ کٹس، اڈوانسڈ

---

## نیوشنس

نیوشنس سسٹم ڈیش بورڈ کے درمیان اینالٹس کو تبادلہ کرتا ہے:

| قسم | وضاحت |
|------|-------------|
| اینالٹس | سسٹم اینالٹس اور ہیلتھ کی ویوو |
| ٹاسک اپ ڈیٹس | ٹاسک کی پیدائش اور مکمل ہونے |
| ایجنٹ ایونٹس | ایجنٹ کا شروع/روٹ/ہیلتھ |
| سسٹم | سسٹم کی سطح پر اینالٹس |
| سیکیورٹی | سیکیورٹی کے ایونٹس |

---

## Roman Urdu Version / رومن اردو ورژن
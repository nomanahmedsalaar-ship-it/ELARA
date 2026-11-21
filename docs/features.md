# ELARA Features Overview

> **ELARA** — Personal AI Operating Layer  
> A comprehensive list of ELARA's capabilities and features.

---

## Core Capabilities

### Conversational AI
- **Text chat** — Natural conversation with ELARA via the web dashboard
- **Task-aware responses** — Chat with `task_type` parameter for structured tasks
- **Multi-provider support** — Switch between Ollama (local), FreeLLMAPI (local), Gemini (cloud), or Magnitude
- **Live voice chat** — Real-time voice conversation via WebSocket (`/ws/live`) with Gemini Live

### Agents System
- **Agent registry** — Register, list, and manage autonomous agents
- **Agent orchestration** — Supervisors coordinate agent teams
- **Agent lifecycle** — Start, stop, and monitor agents
- **Agent health monitoring** — Health checks with alerts

### Memory System (Layered)
- **Working Memory** — Short-term, in-context storage
- **Episodic Memory** — Event-based recall with kind filtering
- **Semantic Memory** — Searchable knowledge graph
- **User-Approved Memory** — Memories explicitly approved by the user
- **LayeredMemory** — Unified access across memory layers
- **Memory consolidation** — Run consolidation to merge layers
- **Memory profile** — Per-user memory profiles with profile service

### Task & Execution Engine
- **Task management** — Create, track, and complete tasks
- **Task scheduling** — Cron-based and manual scheduling
- **Task workers** — Background task processing
- **Task checkpoints** — Progress tracking and recovery
- **Execution planning** — Plan, validate, and execute task plans
- **Replanning** — Adaptive replanning mid-execution

### Voice Capabilities
- **STT (Speech-to-Text)** — Vosk (offline) or Faster Whisper (offline)
- **TTS (Text-to-Speech)** — Edge TTS (online) or Piper (offline)
- **Wake-word detection** — Vosk-based always-on wake word with configurable threshold
- **Voice sessions** — Managed voice conversation sessions (max 50 turns)
- **Live WebSocket voice** — Real-time bidirectional voice streaming

### WhatsApp Integration
- **WhatsApp self-chat** — Message ELARA from your phone's WhatsApp
- **QR pairing** — Scan QR code to link your phone
- **Webhook handler** — Receives WhatsApp messages via webhook
- **Worker supervisor** — Background worker processes
- **Voice messages** — Send and receive voice notes
- **Session management** — Session TTL, session DB, media storage
- **Message formatting** — Configurable reply prefix and chunking

### Security & Privacy
- **Master key encryption** — AES-256-GCM authenticated encryption
- **HKDF-SHA256 key derivation** — Secure key derivation
- **Credential vault** — Encrypted credential storage (with OS keyring)
- **Key rotation** — Rotate master keys without data loss
- **Migration** — Automatic migration from legacy Fernet storage
- **Audit logging** — All security-relevant events logged
- **API key auth** — X-API-Key or Bearer token authentication
- **HBOFN middleware** — Dev-mode localhost auth bypass

### Dashboard & UI
- **Command Center** — Web-based dashboard at `/ui/`
- **Dashboard** — Colony health, memory layers, system resources
- **Chat panel** — Full-featured chat interface
- **Agents panel** — Colony map, agent list, agent details
- **Memory panel** — Interactive memory explorer with tabs
- **Notifications panel** — Notification filtering and management
- **Security panel** — Threat status, access control, audit log
- **Settings panel** — Appearance, API, notifications, shortcuts, advanced
- **Command palette** — `⌘⇧P` global command search
- **Global search** — `⌘K` across the UI
- **Theme toggle** — Dark/light/system themes
- **Keyboard shortcuts** — Customizable shortcuts
- **Responsive design** — Desktop sidebar + mobile bottom nav

### Notifications
- **Notification types** — Alerts, task updates, agent events, system, security
- **Sound toggles** — Enable/disable sound
- **Desktop notifications** — Requires permission
- **Notification filters** — All/unread/alerts/system/tasks
- **Mark all read** — Bulk mark notifications as read

### Command Line Interface
- **Status** — Show server and service status
- **Doctor** — Run dependency and system health checks
- **Tools** — List, enable, disable tools
- **Agents** — List, start, stop agents
- **Config** — Get/set configuration
- **Update** — Check and apply updates
- **Rollback** — Roll back to previous version
- **Repair** — Diagnose and fix installation issues
- **Uninstall** — Remove ELARA
- **Onboard** — Launch and manage first-run wizard
- **Start/Stop/Restart** — Server lifecycle
- **Logs** — Tail server logs
- **Version** — Print version info

### Updates & Rollbacks
- **Update check** — Check for updates
- **Channel switching** — Stable or beta channel
- **Version pinning** — Install specific version
- **Rollback** — Roll back to previous version
- **List rollback targets** — See available rollback versions

---

## Features by Domain

### Command Center (Dashboard)
```
Navigation: Dashboard, Chat, Agents, Memory, Notifications, Security, Settings
Keyboards: ⌘K (search), ⌘⇧P (palette), ⌘N (notifications), ⌘⇧T (theme), F11 (fullscreen)
```

### Memory Explorer
- Tabs: Working Memory, Episodic Memory, Semantic Memory, User Approved
- Episodic filters: task_created, task_completed, agent_action, tool_use, user_interaction
- Semantic search with query input
- Memory layer statistics

### Agents Panel
- Colony map (canvas-based)
- Filters: kind (scout, executor, sensory, artisan, generic), status (idle, working, moving)
- Agent detail view with actions: center on map, assign task

### Security Guardian Panel
- Threat status indicator (score 0-100)
- Access control statistics
- Recent authentication events
- Audit log with level filtering
- Vulnerability scan results

---

## Where to Find More

- [Installation Guide](installation.md)
- [Onboarding Guide](onboarding.md)
- [CLI Commands Reference](commands.md)
- [Agents Guide](agents.md)
- [Memory Guide](memory.md)
- [Integrations Guide](integrations.md)
- [Voice Guide](voice.md)
- [Security Guide](security.md)
- [Troubleshooting](troubleshooting.md)
- [Updates & Rollbacks](updates.md)

---

## Roman Urdu Version / رومن اردو ورژن

### مرکزی صلاحیتات

#### مذاہب (Conversational AI)
- **ٹیکسٹ چیٹ** — ELARA کے ساتھ طبیعی مذاہب
- **ٹیکسٹ میس بندہ جواب** — ساختہ کاموں کے لیے `task_type` پارامیٹر
- **ملکیہ فراہم کنندہ** — Ollama (لوکل)، FreeLLMAPI (لوکل)، Gemini (کلاؤڈ)، یا Magnitude کے درمیان تبدیل کریں
- **زندگی بھر کی صوتی چیٹ** — ویس بےٹ ورلڈ۔ Websکوکے (`/ws/live`) کے ذریعے جیمینی لائو

#### ایجنٹس سسٹم
- **ایجنٹ ریجسٹری** — خود مختار ایجنٹس کی رجسٹریشن، لنک، اور مینجمنٹ
- **ایجنٹ ایکاریشن** — ساپرویزرو ایجنٹ ٹیم کے رہنمائی کرتا ہے
- **ایجنٹ لائف سائیکل** — ایجنٹس شروع کریں، روکیں، اور مانیٹر کریں
- **ایجنٹ ہیلتھ مانیٹرنگ** — انالٹس کے ساتھ ہیلتھ چیک

#### میموری سسٹم (لیرے)
- **وریگ میموری** — کوئی قریلہ، ان کانیکٹ اسٹورج
- **ایپی سوڈک میموری** — کلاس کے ساتھ ریکال (فیلٹرنگ کے ساتھ)
- **سیمیٹک میموری** — تلاش یافتہ جانتے گری ف帝国
- **صارف کی تجویز کردہ میموری** — صارف کے ذرائع سے تجویز شدہ میموری
- **لیرہ میموری** — میموری لیریوز کے درمیان یکجہتی رسائی
- **میموری کنسولڈیشن** — لاگ میموری لیریوز کو میل کروائیں
- **میموری پروفائل** — صارف کے پروفائل کے ساتھ بارہ سے میموری پروفائل

### ٹاسک اور ایگزیکیوشن انجن
- **ٹاسک مینجمنٹ** — بو، ٹیکسٹ، اور مکمل ٹاسک
- **ٹاسک اسکیلنگ** — کرون درجہ بندی اور مانوئل اسکیلینگ
- **ٹاسک ورکرز** — بیک گراؤنڈ ٹاسک پروسیسنگ
- **ٹاسک چیک پੋints** — پیش رفت کیtracking اور بازیابی
- **ایگزیکیوشن پلاننگ** — پلان، ڈیٹیکٹ، اور ٹاسک پلانز کا ایکسیکوشن
- **رپلیننگ** — ایکسیکوشن کے دوران زیادہ مناسب ری پلننگ

#### آواز کی صلاحیتاں
- **STT (Speech-to-Text)** — Vosk (اوف لائن) یا Faster Whisper (اوف لائن)
- **TTS (Text-to-Speech)** — Edge TTS (آن لائن) یا Piper (اوف لائن)
- **ویک-ورڈ ڈیٹیکشن** — Vosk کے ذریعے سنگل خروجی کی دائمی آواز کی شناخت (کنفیگر کیا گیا ہے)
- **آواز کے سیشنز** — مینجڈ آواز کے مذاہب کے سیشنز (زیادہ سے زیادہ 50 ٹرنز)
- **زندگی بھر کی ویب سول کے ذریعے آواز کا بیل گیریٹوئل نام** — رییل ٹائم بائی ڈائریکشنال آواز اسٹریمنگ

### واٹس ایپ انٹیگریشن
- **واٹس ایپ سیلف-چیٹ** — اپنے فون کے واٹس ایپ سے ELARA کے ساتھ مماثل جلد کروائیں
- **QR پیئرنگ** — اپنی فون کا رابطہ کرنے کے لیے QR کو اسکرین کروائیں
- **ویب ہنڈلر** — واٹس ایپ کے پیغامات کو ویب ہنڈلر کے ذریعےReceiver
- **ویرکر سپروورائیڈر** — بیک گراؤنڈ ورکر کے پروسیس
- **آواز کے پیگمنٹس** — آواز کے نوٹس بھیجوں اور موصول کریں
- **سیشن مینجمنٹ** — سیشن ٹیٹ، سیشن ڈی بی، میڈیا اسٹوریج
- **پیغام فیصلہ کاری** — بے تھے کے ساتھ جواب کو منظم کریں اور چنڈ کریں

### سیکیورٹی اور پرائیویسی
- **مستر کی انکرپشن** — AES-256-GCM کی تصدیق شدہ انکرپشن
- **HKDF-SHA256 کی تھرمالی کی تھرمال** — محفوظ کی تھرمال کاری
- **کریڈینشل واؤلٹ** — انکرپٹڈ کریڈینشیئل اسٹوریج (OS کی دھاری کے ساتھ)
- **کی روٹیشن** — ڈیٹا کے بغیر میسٹر کی کلیدیں دہیں کریں
- **مigrеشن** — قدیم فٹرن اسٹوریج سے خودکار مigrеشن
- **آڈٹ لاگنگ** — تمام سیکیورٹی کے ساتھ ساتھ لاگ ہوتا ہے
- **API کلید ایس کیٹھنٹیشن** — X-API-Key یا بیئر ٹوکن کی تصدیق
- **ڈیو موڈ میڈویل** — ڈیو موڈ لوکل ہوسٹ کی بائی پاس کاری

### ڈیش بورڈ اور یو آئی
- **کمانڈ سینٹر** — ویب بیسڈ ڈیش بورڈ `/ui/` پر
- **ڈیش بورڈ** — کولنی صحت، میموری لیریوز، سسٹم کے کے سے منابع
- **چیٹ پینل** — مکمل فیچرڈ چیٹ انٹرفیس
- **ایجنٹس پینل** — کولنی میپ، ایجنٹ لن, ایجنٹ ڈیٹیلز
- **میموری پینل** — ٹیبز کے ساتھ انٹریکٹو میموری ایکسپلوئر
- **نیوشنس پینل** — نیوشنس فیلٹرنگ اور مینجمنٹ
- **سیکیورٹی پینل** — تھرٹ سٹیٹس، رسائی کنٹرول، آڈٹ لاگ
- **تنظیمات پینل** — ظہور، ایپ، نیوشنس، شارٹ کٹس، اڈوانسڈ
- **کمانڈ پلٹ** — `⌘⇧P` گلوبل کامنڈ سرچ
- ** گلوبل سرچ** — `⌘K` کے ساتھ UI کے درمیان
- **تھیم ٹوگل** — ڈرک/لائٹ/سسٹم تھیمز
- **کیبورد شارٹ کٹس** — منظم شارٹ کٹس
- **ر اسپونسِوے ڈیزائن** — ڈیسک ٹاپ سائیڈبار + موبائل بٹم نیو

### نیوشنس
- **نیوشنس کی اقسام** — انالٹس، ٹیکسٹ اپ ڈیٹس، ایجنٹ ایونٹس، سسٹم، سیکیورٹی
- **ساؤنڈ ٹوگلز** — ساؤنڈ کی تخلیق یا بند کریں
- **ڈیسکتاپ نیوشنس** — اجازت کی ضرورت
- **نیوشنس فیلٹرز** — تمام/ان ریڈ/انالٹس/سسٹم/ٹیکسٹ

### کمند لائن انٹرفیس
- **اسٹیٹس** — سسٹم اور سروس کی اسٹیٹس دکھائیں
- **ڈاکٹر** — ڈپنڈینسی اور سسٹم ہیلتھ چیکز کے لیے
- **ٹولز** — لنک، انبی، ڈس ایبل ٹولز
- **ایجنٹس** — لنک، شروع کریں، روکیں، مانیٹر کریں
- **کنفیگر** — کمانڈ پہن چیک کریں
- **اپڈیٹ** — اپ ڈیٹس کی جانچ اور لاہی کریں
- **رول بیک** — پچھلی ورژن کے لیے ری بیک کریں
- **ریپیر** — انسٹالیشن کے مسائل کی محسوس اور ٹھیک کریں
- **آن انسٹال** — ELARA کو ہٹا دیں
- **آن بورڈنگ** — پہلا ران وو زارڈ لانچ کریں اور مینج کریں
- **شروع/روکیں/دہیں کریں** — سرور کی لائف سائیکل
- **لاگز** — سرور لاگز کے ساتھ ڈیلی
- **ورژن** — ورژن کی معلومات کا ایکس کریں

### اپ ڈیٹس اور رول بیکس
- **اپ ڈیٹ کی جانچ** — اپ ڈیٹس کی جانچ کریں
- **چینل سواچنگ** — استائاب یا بیٹا چینل
- **ورژن پننگ** —خصوصی ورژن لاہی کریں
- **رول بیک** — پچھلی ورژن کے لیے ری بیک کریں
- **رول بیک ٹرگٹس کی لنک** — دستیاب رول بیک ورژنز ملاحظہ کریں

---

## Features کے حوالہ جات

- [Installation Guide](installation.md)
- [Onboarding Guide](onboarding.md)
- [CLI Commands Reference](commands.md)
- [Agents Guide](agents.md)
- [Memory Guide](memory.md)
- [Integrations Guide](integrations.md)
- [Voice Guide](voice.md)
- [Security Guide](security.md)
- [Troubleshooting](troubleshooting.md)
- [Updates & Rollbacks](updates.md)

---

## Roman Urdu Version / رومن اردو ورژن

### مرکزی صلاحیتات

#### مذاہب (Conversational AI)
- **ٹیکسٹ چیٹ** — ELARA کے ساتھ طبیعی مذاہب
- **ٹیکسٹ میس بندہ جواب** — ساختہ کاموں کے لیے `task_type` پارامیٹر
- **ملکیہ فراہم کنندہ** — Ollama (لوکل)، FreeLLMAPI (لوکل)، Gemini (کلاؤڈ)، یا Magnitude کے درمیان تبدیل کریں
- **زندگی بھر کی صوتی چیٹ** — ویس بےٹ ورلڈ۔ Websکوکے (`/ws/live`) کے ذریعے جیمینی لائو

#### ایجنٹس سسٹم
- **ایجنٹ ریجسٹری** — خود مختار ایجنٹس کی رجسٹریشن، لنک، اور مینجمنٹ
- **ایجنٹ ایکاریشن** — ساپرویزرو ایجنٹ ٹیم کے رہنمائی کرتا ہے
- **ایجنٹ لائف سائیکل** — ایجنٹس شروع کریں، روکیں، اور مانیٹر کریں
- **ایجنٹ ہیلتھ مانیٹرنگ** — انالٹس کے ساتھ ہیلتھ چیک

#### میموری سسٹم (لیرے)
- **وریگ میموری** — کوئی قریلہ، ان کانیکٹ اسٹورج
- **ایپی سوڈک میموری** — کلاس کے ساتھ ریکال (فیلٹرنگ کے ساتھ)
- **سیمیٹک میموری** — تلاش یافتہ جانتے گری ف帝国
- **صارف کی تجویز کردہ میموری** — صارف کے ذرائع سے تجویز شدہ میموری
- **لیرہ میموری** — میموری لیریوز کے درمیان یکجہتی رسائی
- **میموری کنسولڈیشن** — لاگ میموری لیریوز کو میل کروائیں
- **میموری پروفائل** — صارف کے پروفائل کے ساتھ بارہ سے میموری پروفائل

### ٹاسک اور ایگزیکیوشن انجن
- **ٹاسک مینجمنٹ** — بو، ٹیکسٹ، اور مکمل ٹاسک
- **ٹاسک اسکیلنگ** — کرون درجہ بندی اور مانوئل اسکیلینگ
- **ٹاسک ورکرز** — بیک گراؤنڈ ٹاسک پروسیسنگ
- **ٹاسک چیک پোints** — پیش رفت کیtracking اور بازیابی
- **ایگزیکیوشن پلاننگ** — پلان، ڈیٹیکٹ، اور ٹاسک پلانز کا ایکسیکوشن
- **رپلیننگ** — ایکسیکوشن کے دوران زیادہ مناسب ری پلننگ

#### آواز کی صلاحیتاں
- **STT (Speech-to-Text)** — Vosk (اوف لائن) یا Faster Whisper (اوف لائن)
- **TTS (Text-to-Speech)** — Edge TTS (آن لائن) یا Piper (اوف لائن)
- **ویک-ورڈ ڈیٹیکشن** — Vosk کے ذریعے سنگل خروجی کی دائری آواز کی شناخت (کنفیگر کیا گیا ہے)
- **آواز کے سیشنز** — مینجڈ آواز کے مذاہب کے سیشنز (زیادہ سے زیادہ 50 ٹرنز)
- **زندگی بھر کی ویب سول کے ذریعے آواز کا بیل گیریٹوئل نام** — رییل ٹائم بائی ڈائریکشنال آواز اسٹریمنگ

### واٹس ایپ انٹیگریشن
- **واٹس ایپ سیلف-چیٹ** — اپنے فون کے واٹس ایپ سے ELARA کے ساتھ مماثل جلد کروائیں
- **QR پیئرنگ** — اپنی فون کا رابطہ کرنے کے لیے QR کو اسکرین کروائیں
- **ویب ہنڈلر** — واٹس ایپ کے پیغامات کو ویب ہنڈلر کے ذریعےReceiver
- **ویرکر سپروورائیڈر** — بیک گراؤنڈ ورکر کے پروسیس
- **آواز کے پیگمنٹس** — آواز کے نوٹس بھیجوں اور موصول کریں
- **سیشن مینجمنٹ** — سیشن ٹیٹ، سیشن ڈی بی، میڈیا اسٹوریج
- **پیغام فیصلہ کاری** — بے تھے کے ساتھ جواب کو منظم کریں اور چنڈ کریں

### سیکیورٹی اور پرائیویسی
- **مستر کی انکرپشن** — AES-256-GCM کی تصدیق شدہ انکرپشن
- **HKDF-SHA256 کی تھرمالی کی تھرمال** — محفوظ کی تھرمال کاری
- **کریڈینشل واؤلٹ** — انکرپٹڈ کریڈینشیئل اسٹوریج (OS کی دھاری کے ساتھ)
- **کی روٹیشن** — ڈیٹا کے بغیر میسٹر کی کلیدیں دہیں کریں
- **مigrеشن** — قدیم فٹرن اسٹوریج سے خودکار مigrеشن
- **آڈٹ لاگنگ** — تمام سیکیورٹی کے ساتھ ساتھ لاگ ہوتا ہے
- **API کلید ایس کیٹھنٹیشن** — X-API-Key یا بیئر ٹوکن کی تصدیق
- **ڈیو موڈ میڈویل** — ڈیو موڈ لوکل ہوسٹ کی بائی پاس کاری

### ڈیش بورڈ اور یو آئی
- **کمانڈ سینٹر** — ویب بیسڈ ڈیش بورڈ `/ui/` پر
- **ڈیش بورڈ** — کولنی صحت، میموری لیریوز، سسٹم کے کے سےsources
- **چیٹ پینل** — مکمل فیچرڈ چیٹ انٹرفیس
- **ایجنٹس پینل** — کولنی میپ، ایجنٹ لن, ایجنٹ ڈیٹیلز
- **میموری پینل** — ٹیبز کے ساتھ انٹریکٹو میموری ایکسپلوئر
- **نیوشنس پینل** — نیوشنس فیلٹرنگ اور مینجمنٹ
- **سیکیورٹی پینل** — تھرٹ سٹیٹس، رسائی کنٹرول، آڈٹ لاگ
- **تنظیمات پینل** — ظہور، ایپ، نیوشنس، شارٹ کٹس، اڈوانسڈ
- **کمانڈ پلٹ** — `⌘⇧P` گلوبل کامنڈ سرچ
- ** گلوبل سرچ** — `⌘K` کے ساتھ UI کے درمیان
- **تھیم ٹوگل** — ڈرک/لائٹ/سسٹم تھیمز
- **کیبورد شارٹ کٹس** — منظم شارٹ کٹس
- **ر اسپونسِوے ڈیزائن** — ڈیسک ٹاپ سائیڈبار + موبائل بٹم نیو

### نیوشنس
- **نیوشنس کی اقسام** — انالٹس، ٹیکسٹ اپ ڈیٹس، ایجنٹ ایونٹس، سسٹم، سیکیورٹی
- **ساؤنڈ ٹوگلز** — ساؤنڈ کی تخلیق یا بند کریں
- **ڈیسکتاپ نیوشنس** — اجازت کی ضرورت
- **نیوشنس فیلٹرز** — تمام/ان ریڈ/انالٹس/سسٹم/ٹیکسٹ

### کمند لائن انٹرفیس
- **اسٹیٹس** — سسٹم اور سروس کی اسٹیٹس دکھائیں
- **ڈاکٹر** — ڈپنڈینسی اور سسٹم ہیلتھ چیکز کے لیے
- **ٹولز** — لنک، انبی، ڈس ایبل ٹولز
- **ایجنٹس** — لنک، شروع کریں، روکیں، مانیٹر کریں
- **کنفیگر** — کمانڈ پہن چیک کریں
- **اپڈیٹ** — اپ ڈیٹس کی جانچ اور لاہی کریں
- **رول بیک** — پچھلی ورژن کے لیے ری بیک کریں
- **ریپیر** — انسٹالیشن کے مسائل کی محسوس اور ٹھیک کریں
- **آن انسٹال** — ELARA کو ہٹا دیں
- **آن بورڈنگ** — پہلا ران وو زارڈ لانچ کریں اور مینج کریں
- **شروع/روکیں/دہیں کریں** — سرور کی لائف سائیکل
- **لاگز** — سرور لاگز کے ساتھ ڈیلی
- **ورژن** — ورژن کی معلومات کا ایکس کریں

### اپ ڈیٹس اور رول بیکس
- **اپ ڈیٹ کی جانچ** — اپ ڈیٹس کی جانچ کریں
- **چینل سواچنگ** — استائاب یا بیٹا چینل
- **ورژن پننگ** —خصوصی ورژن لاہی کریں
- **رول بیک** — پچھلی ورژن کے لیے ری بیک کریں
- **رول بیک ٹرگٹس کی لنک** — دستیاب رول بیک ورژنز ملاحظہ کریں

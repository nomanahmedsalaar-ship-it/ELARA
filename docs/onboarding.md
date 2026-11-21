# ELARA Onboarding Guide

> **ELARA** — Personal AI Operating Layer  
> Complete first-run wizard and user onboarding instructions.

---

## First-Run Wizard (Web UI)

When you first start ELARA, the onboarding wizard launches automatically at:

```
http://127.0.0.1:8000/onboarding/
```

You can also launch it manually:

```bash
elara onboard
```

### Wizard Steps

#### Step 1: Environment & Installation
- Verifies your installation is complete
- Checks network connectivity
- Displays recommended dashboard URL: `http://127.0.0.1:8000/ui/`
- Confirms the dashboard will run on your local machine

#### Step 2: AI Provider Setup
Select and configure an AI provider:

| Provider | Type | Setup |
|----------|------|-------|
| **FreeLLMAPI** (recommended) | Local | Local OpenAI-compatible server. No external calls. |
| **Ollama** | Local | Run models locally via Ollama (`ollama pull llama3.1:8b`) |
| **Gemini** | Cloud | Requires a Google AI API key from Google AI Studio |

**FreeLLMAPI** (default recommendation):
```
Base URL: http://127.0.0.1:3001/v1
Model: auto
```

**Ollama**:
```
Ollama URL: http://127.0.0.1:11434
Model: llama3.1:8b (or any model you pull via `ollama pull`)
```

**Gemini** (optional, paid):
```
API key: sk-...
Model: gemini-2.5-flash
```

#### Step 3: WhatsApp (Recommended)
Link your phone to chat with ELARA over WhatsApp:
1. A QR code is generated from the project's WhatsApp worker
2. Scan it with your phone
3. Approve the pairing when prompted
4. Chat with ELARA from your phone's WhatsApp

Skip this step if you prefer dashboard-only usage.

#### Step 4: Ready
- Your ELARA assistant is installed and ready
- Click **Open Command Center** to start using ELARA
- Click **Run Setup Again** to reconfigure

---

## Command-Line Onboarding

```bash
# List onboarding options
elara onboard --help

# Options:
  --next          Launch wizard and go to next step
  --status        Show current onboarding status
  --reset         Reset onboarding to initial state
  --reconfigure   Reconfigure after first run
```

### Onboarding Status

```bash
# Check current onboarding state
elara onboard --status

# Output:
#   step: ai_provider
#   provider: ollama
#   whatsapp_paired: false
#   dashboard_url: http://127.0.0.1:8000/ui/
```

---

## Manual Configuration (Post-Onboarding)

After the wizard completes, configure settings via CLI:

```bash
# Interactive provider setup wizard
elara config providers

# Get a config value
elara config get server.port

# Set a config value
elara config set server.port 8000

# Show all config (secrets redacted)
elara config show

# Reset to defaults
elara config reset --confirm
```

---

## Dashboard Access

After onboarding completes, access the Command Center:

```
http://127.0.0.1:8000/ui/
```

### Dashboard Features
- **Dashboard** (1) — Colony health, memory layers, system resources
- **Chat** (2) — Text chat with ELARA
- **Agents** (3) — Agent colony map, agent management
- **Memory** (4) — Working, episodic, semantic, and user-approved memories
- **Notifications** (5) — System alerts and task updates
- **Security** (6) — Security Guardian with audit log
- **Settings** (7) — Appearance, API, notifications, shortcuts, advanced

### Keyboard Shortcuts
| Shortcut | Action |
|----------|--------|
| `1` | Dashboard |
| `2` | Chat |
| `3` | Agents |
| `4` | Memory |
| `5` | Notifications |
| `6` | Security |
| `7` | Settings |
| `⌘K` | Global search |
| `⌘⇧P` | Command palette |
| `⌘N` | Notifications |
| `⌘⇧T` | Toggle theme |
| `F11` | Fullscreen |

---

## Roman Urdu Version / رومن اردو ورژن

### پہلا ران وو zarڈ (ویب یو آئی)

جب آپ پہل بار ELARA شروع کرتے ہیں، وو zarڈ خودکار طور پر لانچ ہوتا ہے:

```
http://127.0.0.1:8000/onboarding/
```

آپ independenceیں لانچ کر سکتے ہیں:

```bash
elara onboard
```

### وو zarڈ کے مراحل

#### مرحلہ 1: ماحول اور انسٹالیشن
- آپ کی انسٹالیشن مکمل ہے کہ نہیں، یہ جانچتا ہے
- نیٹ ورک کنیکٹیویٹی چیک کرتا ہے
- تجویز کردہ ڈیش بورڈ URL دکھاتا ہے: `http://127.0.0.1:8000/ui/`
- یقینی بناوا ранے گا کہ ڈیش بورڈ آپ کی لاکلی مشین پر چلے گا

#### مرحلہ 2: AI فراہم کنندہ
ایک AI فراہم کنندہ منتخب اور کنفیگر کریں:

| فراہم کنندہ | قسم | سیٹ اپ |
|-------------|------|-------|
| **FreeLLMAPI** (تجویز کردہ) | لوکل | لوکل اوپن‌ایآئی-مطابق سرور۔ کوئی بیرونی کال نہیں۔ |
| **Ollama** | لوکل | مشین لکھٹ میں چلائیں (دوسرے فراہم کنندہ) |
| **Gemini** | کلاؤڈ | Google AI Studio سے API کلید درکار |

**FreeLLMAPI** (مفروضہ تجویز):
```
Base URL: http://127.0.0.1:3001/v1
Model: auto
```

**Ollama**:
```
Ollama URL: http://127.0.0.1:11434
Model: llama3.1:8b (یا کسی بھی ماڈل جنہیں آپ `ollama pull` کرتے ہیں)
```

**Gemini** (اختیاری، ادھورا):
```
API key: sk-...
Model: gemini-2.5-flash
```

#### مرحلہ 3: واٹس ایپ (تجویز کردہ)
اپنے فون کو ELARA کے ساتھ واٹس ایپ کے ذریعے چیٹ کے لیے جوڑیں:
1. ایک QR کوڈ اپ نو کرکے جاتا ہے جس کا ذریعہ نو کرواتی ہے
2. اسے اپنے فون سے اسکرین کروائیں
3. جب مقرر کیا جائے تو اس کی تصدیق کریں
4. اپنے فون کے واٹس ایپ سے ELARA کے ساتھ چیٹ کریں

اگر آپ ڈیش بورڈ ویسٹائے جانے والے استعمال کو پسند کرتے ہیں تو یہ مرحلہ چھوڑ دیں۔

#### مرحلہ 4: تیار
- اپنا ELARA اسسٹنٹ انسٹال ہوتا ہے اور تیار ہے
- **کمانڈ سینٹر کھولیں** بٹن پر 클리ك کر کے استعمال شروع کریں
- **اصل تنظیم دہیں** بٹن کے ساتھ دہیں کر کے دوبارہ تنظیم کریں

---

## کمانڈ لائن آن بورڈنگ

```bash
# آن بورڈنگ کے آپشن لکھیں
elara onboard --help

# آپشنز:
  --next          وو zarڈ لانچ کریں اور اگلے مرحلے پر جائیں
  --status        موجودہ آن بورڈنگ اسٹیٹس دکھائیں
  --reset         آن بورڈنگ کو ابتدائی状態 میں دہیں کریں
  --reconfigure   پہلا ران کے بعد دہیں کر کے دہیں کریں
```

### آئو ن بورڈنگ اسٹیٹس

```bash
# موجودہ آن بورڈنگ حالت چیک کریں
elara onboard --status

# آؤٹ پٹ:
#   step: ai_provider
#   provider: ollama
#   whatsapp_paired: false
#   dashboard_url: http://127.0.0.1:8000/ui/
```

---

## مینوئل کنفیگریشن (آن بورڈنگ کے بعد)

آن بورڈنگ ختم ہونے کے بعد، CLI کے ذریعے کنفیگریشن کریں:

```bash
# انٹرایکٹیو فراہم کنندہ سیٹ اپ وو zarڈ
elara config providers

# کسی بھی کنفیگر فیق کا موصول کریں
elara config get server.port

# کوئی بھی کنفیگر فیق سیٹ کریں
elara config set server.port 8000

# تمام کنفیگر دکھائیں (سیکریٹس ریڈی کٹے ہوئے)
elara config show

# ڈیفالٹس کے لیے ری سیٹ کریں
elara config reset --confirm
```

---

## ڈیش بورڈ رسائی

آن بورڈنگ مکمل ہونے کے بعد، کمانڈ سینٹر رسائی حاصل کریں:

```
http://127.0.0.1:8000/ui/
```

### ڈیش بورڈ کے فیچرز
- **ڈیش بورڈ** (1) — کولنی صحت، میموری لیریوز، سسٹم سے منابع
- **چیٹ** (2) — کمانڈ دی گئی ٹیکسٹ کے ساتھ
- **ایجنٹس** (3) — ایجنٹ کولنی میپ، ایجنٹ مینجمنٹ
- **میموری** (4) — وریگ, ایپی سوڈک, سیمیٹک، اور صارف کی تجویز کردہ میموری
- **نیوشنس** (5) — سسٹم انالٹس اور ٹیکسٹ اپ ڈیٹس
- **سیکیورٹی** (6) — سیکیورٹی گاردئن کے ساتھ آڈٹ لاگ
- **تنظیمات** (7) — ظہور، ایپ، نیوشنس، شارٹ کٹس، اڈوانسڈ

### کیبورد شارٹ کٹس
| شارٹ کٹ | عمل |
|----------|------|
| `1` | ڈیش بورڈ |
| `2` | چیٹ |
| `3` | ایجنٹس |
| `4` | میموری |
| `5` | نیوشنس |
| `6` | سیکیورٹی |
| `7` | تنظیمات |
| `⌘K` | گلوبل سرچ |
| `⌘⇧P` | کامانڈ پلٹ |
| `⌘N` | نیوشنس |
| `⌘⇧T` | تھیم ٹوگل |
| `F11` | فول اسکرین |

---

##raqRoman Urdu Version / رومن اردو ورژن

### پہلا ران وو zarڈ (ویب یو آئی)

جب آپ پہل بار ELARA شروع کرتے ہیں، وو zarڈ خودکار طور پر لانچ ہوتا ہے:

```
http://127.0.0.1:8000/onboarding/
```

آپ independenceیں لانچ کر سکتے ہیں:

```bash
elara onboard
```

### وو zarڈ کے مراحل

#### مرحلہ 1: ماحول اور انسٹالیشن
- آپ کی انسٹالیشن مکمل ہے کہ نہیں، یہ جانچتا ہے
- نیٹ ورک کنیکٹیویٹی چیک کرتا ہے
- تجویز کردہ ڈیش بورڈ URL دکھاتا ہے: `http://127.0.0.1:8000/ui/`
- یقینی بناوا ранے گا کہ ڈیش بورڈ آپ کی لاکلی مشین پر چلے گا

#### مرحلہ 2: AI فراہم کنندہ
ایک AI فراہم کنندہ منتخب اور کنفیگر کریں:

| فراہم کنندہ | قسم | سیٹ اپ |
|-------------|------|-------|
| **FreeLLMAPI** (تجویز کردہ) | لوکل | لوکل اوپن‌ایآئی-مطابق سرور۔ کوئی بیرونی کال نہیں۔ |
| **Ollama** | لوکل | مشین لکھٹ میں چلائیں (دوسرے فراہم کنندہ) |
| **Gemini** | کلاؤڈ | Google AI Studio سے API کلید درکار |

**FreeLLMAPI** (مفروضہ تجویز):
```
Base URL: http://127.0.0.1:3001/v1
Model: auto
```

**Ollama**:
```
Ollama URL: http://127.0.0.1:11434
Model: llama3.1:8b (یا کسی بھی ماڈل جنہیں آپ `ollama pull` کرتے ہیں)
```

**Gemini** (اختیاری، ادھورا):
```
API key: sk-...
Model: gemini-2.5-flash
```

#### مرحلہ 3: واٹس ایپ (تجویز کردہ)
اپنے فون کو ELARA کے ساتھ واٹس ایپ کے ذریعے چیٹ کے لیے جوڑیں:
1. ایک QR کوڈ اپ نو کرکے جاتا ہے جس کا ذریعہ نو کرواتی ہے
2. اسے اپنے فون سے اسکرین کروائیں
3. جب مقرر کیا جائے تو اس کی تصدیق کریں
4. اپنے فون کے واٹس ایپ سے ELARA کے ساتھ چیٹ کریں

اگر آپ ڈیش بورڈ ویسٹائے جانے والے استعمال کو پسند کرتے ہیں تو یہ مرحلہ چھوڑ دیں۔

#### مرحلہ 4: تیار
- اپنا ELARA اسسٹنٹ انسٹال ہوتا ہے اور تیار ہے
- **کمانڈ سینٹر کھولیں** بٹن پر클리ك کر کے استعمال شروع کریں
- **اصل تنظیم دہیں** بٹن کے ساتھ دہیں کر کے دوبارہ تنظیم کریں

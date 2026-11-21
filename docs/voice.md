# ELARA Voice Guide

> **ELARA** — Personal AI Operating Layer  
> Complete guide to ELARA's voice capabilities: STT, TTS, wake-word detection, and live voice chat.

---

## Overview

ELARA's voice system follows a **free-first principle**: local/offline models preferred, no paid services without explicit approval. Voice features include:

- **STT (Speech-to-Text)** — Vosk (offline) or Faster Whisper (offline)
- **TTS (Text-to-Speech)** — Edge TTS (online) or Piper (offline)
- **Wake-word detection** — Vosk-based always-on detection
- **Voice sessions** — Managed conversational voice sessions
- **Live voice chat** — Real-time bidirectional voice via WebSocket

---

## Voice Architecture

```
VoiceEngine
├── STTProvider (VoskSTT | FasterWhisperSTT | NullSTT)
├── TTSProvider (EdgeTTS | PiperTTS | NullTTS)
├── WakeWordDetector (VoskWakeWord | NullWakeWord)
└── VoiceSession (managed session state)
```

### Voice Engine

`VoiceEngine` (`elara.voice.engine`) is the main orchestrator:

```python
from elara.voice.engine import VoiceEngine

engine = VoiceEngine()

# Transcribe audio
text = engine.transcribe_audio("audio.wav")

# Synthesize speech
audio_bytes = engine.synthesize_speech("Hello ELARA")

# Start a voice session
session = engine.start_session()

# Start wake-word detection
engine.start_wakeword_detection(callback=my_callback)
```

---

## STT (Speech-to-Text)

### Providers

| Provider | Type | Description |
|----------|------|-------------|
| **Vosk** | Offline | Lightweight, runs locally |
| **Faster Whisper** | Offline | Higher accuracy, local |
| **Null** | Fallback | No STT (returns empty) |

### Configuration

| Setting | Default | Description |
|---------|---------|-------------|
| `stt_provider` | `"vosk"` | Provider: `vosk`, `faster-whisper`, `null` |
| `stt_language` | `"en"` | Language code |
| `stt_model_dir` | `None` | Custom model directory |
| `stt_model_size` | `"small"` | Whisper model size (`tiny`, `base`, `small`, `medium`, `large`) |

### Usage

```python
engine = VoiceEngine(config={"stt_provider": "vosk"})
text = engine.transcribe_audio("speech.wav")
```

### CLI

```bash
# Voice input in chat
# (Use the voice input button in the chat panel)
```

---

## TTS (Text-to-Speech)

### Providers

| Provider | Type | Description |
|----------|------|-------------|
| **Edge TTS** | Online | Microsoft Edge TTS (free, online) |
| **Piper TTS** | Offline | Local TTS, offline capable |
| **Null** | Fallback | No TTS |

### Configuration

| Setting | Default | Description |
|---------|---------|-------------|
| `tts_provider` | `"edge"` | Provider: `edge`, `piper`, `null` |
| `tts_voice` | `None` | Voice name (defaults to system default) |
| `tts_language` | `"en"` | Language code |
| `tts_model_dir` | `None` | Custom model directory |

### Usage

```python
engine = VoiceEngine(config={"tts_provider": "edge"})
audio_bytes = engine.synthesize_speech("Hello ELARA")

# Save to file
engine.synthesize_speech("Hello", output_path="hello.wav")
```

### CLI

```bash
# Voice output in chat
# (Voice responses are played via the chat panel or voice session)
```

---

## Wake-Word Detection

ELARA supports always-on wake-word detection via Vosk.

### Configuration

| Setting | Default | Description |
|---------|---------|-------------|
| `wakeword_enabled` | `True` | Enable wake-word detection |
| `wakeword_language` | `"en"` | Language code |
| `wakeword_model_dir` | `None` | Custom model directory |
| `wakeword_threshold` | `0.5` | Detection threshold (0.0–1.0) |

### Usage

```python
def on_wakeword_detected(wake_word):
    print(f"Wake word detected: {wake_word}")

engine = VoiceEngine()
engine.start_wakeword_detection(on_wakeword_detected)
```

### Dashboard

Wake-word state is shown in the voice panel (if available) and system status.

---

## Voice Sessions

Voice sessions manage conversational voice flows with a maximum of 50 turns (configurable).

### Session States

| State | Description |
|-------|-------------|
| `IDLE` | Session not active |
| `LISTENING` | Listening for input |
| `PROCESSING` | Processing speech |
| `SPEAKING` | Speaking response |
| `ENDED` | Session ended |

### Usage

```python
engine = VoiceEngine()
session = engine.start_session()

# Transcribe and respond
text = session.get_transcription()
response = engine.synthesize_speech(text)
```

### Configuration

| Setting | Default | Description |
|---------|---------|-------------|
| `session_language` | `"en"` | Session language |
| `max_session_turns` | `50` | Maximum turns per session |

---

## Live Voice Chat (WebSocket)

ELARA provides a bidirectional voice chat endpoint at `/ws/live` using Gemini Live.

### Requirements

- Gemini API key configured (`GEMINI_API_KEY`)
- Gemini Live model configured (`GEMINI_LIVE_MODEL`, default: `gemini-2.5-flash-native-audio-latest`)

### Protocol

1. Client connects to `/ws/live`
2. Server sends `session_ready` with `provider: gemini_live`
3. Client sends text or audio
4. Server streams audio (`audio/pcm;rate=24000`) and text deltas
5. On turn complete: `turn_complete` event

### Message Types

| Type | Description |
|------|-------------|
| `text` | Text input (JSON: `{"type": "text", "text": "..."}`) |
| `audio` | Audio data (JSON: `{"type": "audio", "data": "...", "mime_type": "..."}`) |
| `end` | End the session |

### Client-Side

```javascript
// WebSocket example
const ws = new WebSocket("ws://127.0.0.1:8000/ws/live");

ws.onmessage = (event) => {
    const msg = JSON.parse(event.data);
    if (msg.type === "audio") {
        // Play audio buffer
    } else if (msg.type === "text_delta") {
        // Append text
    } else if (msg.type === "turn_complete") {
        // Session complete
    }
};

// Send text
ws.send(JSON.stringify({ type: "text", text: "Hello ELARA" }));
```

### Security

- Requires `GEMINI_API_KEY` to be set
- Error messages include `GEMINI_NOT_CONFIGURED` or `GEMINI_QUOTA_EXHAUSTED`

### Dashboard

- Voice chat button in chat panel (`Voice` icon)
- Voice chat uses the live WebSocket endpoint

---

## Roman Urdu Version / رومن اردو ورژن

### سامان کی تفصیل

ELARA کی آواز کی سسٹم **فرسٹ پرائیویسی** کے اصول پر بنتی ہے: لوکل/اوف لائن ماڈلز ترجیح دی جاتی ہیں، بغیر آپشنل تفویض کے کسی ادھورہ سروس کا استعمال نہیں۔ آواز کی صلاحیتوں میں شامل ہیں:

- **STT (-speech-to-Text)** — Vosk (اوف لائن) یا Faster Whisper (اوف لائن)
- ** TTS (Text-to-Speech)** — Edge TTS (آن لائن) یا Piper (اوف لائن)
- **ویک-ورڈ ڈیٹیکشن** — Vosk کے ذریعے ہمیشہ کا آواز کی شناخت
- **آواز کے سیشنز** — مینجڈ مکالمہ کی آواز کے سیشنز
- **زندگی بھر کی آواز کی چیٹ** — ویس بےٹ ورلڈ کے ذریعے دو سمت کی آواز

---

## آوازی ساخت

```
VoiceEngine
├── STTProvider (VoskSTT | FasterWhisperSTT | NullSTT)
├── TTSProvider (EdgeTTS | PiperTTS | NullTTS)
├── WakeWordDetector (VoskWakeWord | NullWakeWord)
└── VoiceSession (منگدار سیشن کی حالت)
```

### Voice Engine

`VoiceEngine` (`elara.voice.engine`) ایک مرکزی ایکس کیوری ہے:

```python
from elara.voice.engine import VoiceEngine

engine = VoiceEngine()

# بولے کا متن میں ترجمہ کریں
text = engine.transcribe_audio("audio.wav")

# بات سنائیں
audio_bytes = engine.synthesize_speech("Hello ELARA")

# ایک آواز کا سیشن شروع کریں
session = engine.start_session()

# ویک-ورڈ کی شناخت شروع کریں
engine.start_wakeword_detection(callback=my_callback)
```

---

## STT (Speech-to-Text)

### فراہم کنندہ

| فراہم کنندہ | قسم | وضاحت |
|-------------|------|-------------|
| **Vosk** | اوف لائن | ہلاک، لوکل پر چلتا ہے |
| **Faster Whisper** | اوف لائن | بہتر دقیقیت، لوکل |
| **Null** | فال بیک | کوئی STT نہیں (خالی رہتا ہے) |

### تنظیم

| تنظیم | ڈیفالٹ | وضاحت |
|---------|---------|-------------|
| `stt_provider` | `"vosk"` | فراہم کنندہ: `vosk`, `faster-whisper`, `null` |
| `stt_language` | `"en"` | زبان کا کوڈ |
| `stt_model_dir` | `None` | کسٹم ماڈل ڈائریکٹری |
| `stt_model_size` | `"small"` | Whisper کا ماڈل کا سائز (`tiny`, `base`, `small`, `medium`, `large`) |

---

## TTS (Text-to-Speech)

### فراہم کنندہ

| فراہم کنندہ | قسم | وضاحت |
|----------|------|-------------|
| **Edge TTS** | آن لائن | میکروسافت ایڈج ٹی ٹی اس (فری، آن لائن) |
| **Piper TTS** | اوف لائن | لوکل TTS، اوف لائن کے لیے ممکن |
| **Null** | فال بیک | کوئی TTS نہیں |

### تنظیم

| تنظیم | ڈیفالٹ | وضاحت |
|---------|---------|-------------|
| `tts_provider` | `"edge"` | فراہم کنندہ: `edge`, `piper`, `null` |
| `tts_voice` | `None` | آواز کا نام (ڈیفالٹ سسٹم ڈیفالٹ) |
| `tts_language` | `"en"` | زبان کا کوڈ |
| `tts_model_dir` | `None` | کسٹم ماڈل ڈائریکٹری |

---

## ویک-ورڈ ڈیٹیکشن

ELARA Vosk کے ذریعے ہمیشہ کی ویک-ورڈ کی شناخت کے ساتھ ساتھ غیر ضروری ہے۔

### تنظیم

| تنظیم | ڈیفالٹ | وضاحت |
|---------|---------|-------------|
| `wakeword_enabled` | `True` | ویک-ورڈ کی شناخت کو فعال کریں |
| `wakeword_language` | `"en"` | زبان کا کوڈ |
| `wakeword_model_dir` | `None` | کسٹم ماڈل ڈائریکٹری |
| `wakeword_threshold` | `0.5` | ڈیٹیکشن کا ڈھہر (0.0–1.0) |

### استعمال

```python
def on_wakeword_detected(wake_word):
    print(f"Wake word detected: {wake_word}")

engine = VoiceEngine()
engine.start_wakeword_detection(on_wakeword_detected)
```

---

## آواز کے سیشنز

آواز کے سیشنز مخصوص لہجے کی آوازی میموری کا استعمال کرتے ہیں، جس میں زیادہ سے زیادہ 50 ٹرنز کی گنجائش ہے (کنفیگر کیا گیا ہے)۔

### سیشن کی حالत

| حالت | وضاحت |
|-------|-------------|
| `IDLE` | سیشن فعال نہیں |
| `LISTENING` | ان پٹ کے لیے بولی رہا ہے |
| `PROCESSING` | بولے کا تجزیہ کر رہا ہے |
| `SPEAKING` | جواب بول رہا ہے |
| `ENDED` | سیشن ختم ہو گیا |

### استعمال

```python
engine = VoiceEngine()
session = engine.start_session()

# بولے کا متن میں ترجمہ کریں اور جواب دیں
text = session.get_transcription()
response = engine.synthesize_speech(text)
```

### تنظیم

| تنظیم | ڈیفالٹ | وضاحت |
|---------|---------|-------------|
| `session_language` | `"en"` | سیشن کی زبان |
| `max_session_turns` | `50` | ایک سیشن کے لیے максималь_turns |

---

## زندگی بھر کی آواز کی چیٹ (ویس بےٹ ورلڈ)

ELARA `/ws/live` پر دوسرے سے دو سمت کی آواز کی چیٹ کا ایپ ڈ δοوڈ رکھتی ہے جس میں Gemini Live ہے۔

### ضرورتے

- Gemini API کلید کیPTT (`GEMINI_API_KEY`) کیPTT
- Gemini Live کا ماڈل کیPTT (`GEMINI_LIVE_MODEL`, ڈیفالٹ: `gemini-2.5-flash-native-audio-latest`)

### پروٹوکول

1. کلائنٹ `/ws/live` سے جڑتا ہے
2. سرور `session_ready` بھیجتا ہے جس میں `provider: gemini_live`
3. کلائنٹ ٹیکسٹ یا آواز بھیجاrta ہے
4. سرور آواز (`audio/pcm;rate=24000`) اور ٹیکسٹ ڈلیٹس کو اسٹریم کرتا ہے
5. ٹرن مکمل ہونے پر: `turn_complete` ایونٹ

### میسج کی اقسام

| قسم | وضاحت |
|------|-------------|
| `text` | ٹیکسٹ کی انپٹ |
| `audio` | آواز کا ڈیٹا |
| `end` | سیشن کو ختم کروائیں |

### سیکیورٹی

- `GEMINI_API_KEY` سے پہلے جانا چاہیے
- ایرر کے پیغام میں `GEMINI_NOT_CONFIGURED` یا `GEMINI_QUOTA_EXHAUSTED` شامل ہیں

### ڈیش بورڈ

- چیٹ کے پینل میں آواز کا بٹن (`Voice` آئیکن)
- آواز کی چیٹ ویس بےٹ ورلڈ کے ایپ ڈ پی کو استعمال کرتی ہے

---

## Roman Urdu Version / رومن اردو ورژن
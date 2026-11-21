# ELARA Troubleshooting Guide

> **ELARA** — Personal AI Operating Layer  
> Troubleshooting guide for common issues, diagnostic commands, and recovery procedures.

---

## Quick Diagnostics

### Run Health Check
```bash
# Full health check (providers, agents, monitoring)
elara doctor

# JSON output for scripting
elara doctor --json
```

### Check Server Status
```bash
# Human-readable status
elara status

# JSON output
elara status --json
```

### View Server Logs
```bash
# Tail server logs
elara logs

# Follow logs
elara logs -f

# Tail specific agent logs
elara logs --agent cortex
```

---

## Common Issues

### 1. Server Won't Start

**Symptoms:**
- `elara start` returns an error
- Port 8000 in use
- Database locked

**Diagnosis:**
```bash
# Check if server is already running
elara status

# Check port usage
sudo lsof -i :8000

# Check logs
tail -f ~/.elara/logs/server.log
```

**Solutions:**
| Issue | Solution |
|-------|----------|
| Port 8000 in use | `elara stop` then `elara start`, or change port: `elara config set server.port 8080` |
| Database locked | Stop the server, remove lock: `rm ~/.elara/data/*.db-wal` |
| Missing dependencies | Run: `pip install -e .` |

---

### 2. Ollama Connection Refused

**Symptoms:**
- `elara status` shows `ollama: unreachable`
- `default_provider: ollama`

**Diagnosis:**
```bash
# Check Ollama server
curl http://127.0.0.1:11434/api/tags

# Check if Ollama is running
systemctl status ollama
pgrep -a ollama
```

**Solutions:**
```bash
# Start Ollama
systemctl start ollama
# or: ollama serve

# Check config
elara config get server.ollama_url

# Update Ollama URL
elara config set server.ollama_url http://127.0.0.1:11434
```

---

### 3. WhatsApp Connection Issues

**Symptoms:**
- QR code not loading in onboarding
- WhatsApp worker not starting
- "WhatsApp not paired" after scanning

**Diagnosis:**
```bash
# Check WhatsApp worker status
elara status

# View WhatsApp worker logs
elara logs --agent whatsapp

# Check environment variables
echo $ELARA_WHATSAPP_ENABLED
echo $ELARA_WHATSAPP_VERIFY_TOKEN
```

**Solutions:**
| Issue | Solution |
|-------|----------|
| Tokens too short | Set tokens with 32+ characters: `openssl rand -hex 32` |
| Worker not starting | Check logs: `elara logs --agent whatsapp` |
| QR not loading | Re-run onboarding: `elara onboard --reconfigure` |
| Session expired | Reconnect: `elara onboard --reset` then re-pair |

---

### 4. Memory Issues

**Symptoms:**
- Memory panel shows empty
- `memories.json` not found
- Memory queries return no results

**Diagnosis:**
```bash
# Check memory path
elara config get server.memory_path

# Check memory file
ls -la ~/.elara/memories.json

# Check memory layer stats
# (via dashboard Memory panel)
```

**Solutions:**
| Issue | Solution |
|-------|----------|
| Memory not loaded | Restart server: `elara restart` |
| Corrupted memory file | Stop server, backup and restore from backup, or `elara config reset --confirm` |
| Memory path wrong | Set correct path: `elara config set server.memory_path ~/.elara/memories.json` |

---

### 5. Provider Configuration Issues

**Symptoms:**
- `elara status` shows provider offline
- Chat returns errors

**Diagnosis:**
```bash
# Check provider status
elara status

# Check provider config
elara config show --json
```

**Solutions by Provider:**

| Provider | Check | Fix |
|----------|-------|-----|
| **Ollama** | `curl http://127.0.0.1:11434/api/tags` | Install Ollama: `curl -fsSL https://ollama.com/install.sh \| sh` |
| **FreeLLM** | `curl http://127.0.0.1:3001/v1/models` | Start FreeLLM server on port 3001 |
| **Gemini** | Check `GEMINI_API_KEY` env var | Set key: `export GEMINI_API_KEY=your-key` |
| **Magnitude** | `curl http://127.0.0.1:11435/v1/models` | Start Magnitude server |

---

### 6. Tools Not Working

**Symptoms:**
- Tool not listed
- Tool disabled
- Tool execution fails

**Diagnosis:**
```bash
# List all tools
elara tools list

# Show specific tool info
elara tools info file_read

# Check if tool is registered
python -c "from elara.tools.registry import ToolRegistry; r=ToolRegistry(); print([t.name for t in r.list()])"
```

**Solutions:**
```bash
# Enable a tool
elara tools enable file_read

# Disable a tool
elara tools disable file_read

# Check tool details
elara tools info file_read
```

---

### 7. Voice Issues

**Symptoms:**
- No STT/TTS
- Wake-word not detecting
- Voice chat not working

**Diagnosis:**
```bash
# Check STT availability
# (via voice engine status)

# Check TTS availability
# (via voice engine status)

# Check wake-word status
# (via voice engine status)
```

**Solutions:**

| Issue | Solution |
|-------|----------|
| STT not available | Install Vosk: `pip install vosk` |
| TTS not available | Install Edge TTS: `pip install edge-tts` or Piper: `pip install piper-tts` |
| Wake-word not detecting | Check threshold: `elara config set voice.wakeword_threshold 0.5` |
| Session errors | Restart server: `elara restart` |

---

### 8. Security Vault Issues

**Symptoms:**
- Vault errors on startup
- Credentials not accessible
- "Permission denied" on vault file

**Diagnosis:**
```bash
# Check keyring backend
elara status --json | grep keyring

# Check vault file permissions
ls -la ~/.elara/vault.enc

# Check audit log
ls -la ~/.elara/audit.log
```

**Solutions:**

| Issue | Solution |
|-------|----------|
| Permission denied | Fix file permissions: `chmod 600 ~/.elara/vault.enc` |
| Keyring not available | Check keyring backend: `elara config get security.keyring_backend` |
| Legacy vault detected | Migration should auto-run; check logs for migration messages |
| Vault corrupted | Backup and restore, or `elara config reset --confirm` |

---

### 9. Audit Log Issues

**Symptoms:**
- No audit logs
- Audit logs not being written
- `data/audit.log` not found

**Diagnosis:**
```bash
# Check audit log
ls -la ~/.elara/audit.log

# Check audit middleware enabled
# (audit middleware is registered by default)
```

**Solutions:**
| Issue | Solution |
|-------|----------|
| No logs written | Check file permissions; ensure `data/` directory exists |
| Audit disabled | Check `ELARA_LOG_LEVEL` is not `CRITICAL` |
| File too large | Audit logging is append-only; consider log rotation |

---

### 10. Update/Rollback Issues

**Symptoms:**
- `elara update --check` shows outdated version
- `elara rollback` fails
- Update installation fails

**Diagnosis:**
```bash
# Check current version
elara version

# Check for updates
elara update --check

# List rollback targets
elara rollback list --json
```

**Solutions:**

| Issue | Solution |
|-------|----------|
| Update fails | Check disk space: `df -h`; check logs |
| Rollback fails | Ensure target version exists; check backup |
| Version mismatch | Use `--version` flag to specify version: `elara update --version 0.1.0` |

---

## Diagnostic Commands

### Server Diagnostics

```bash
# Full health check
elara doctor

# Detailed status
elara status --json

# Check API
curl -H "X-API-Key: $ELARA_API_KEY" http://127.0.0.1:8000/status
```

### Log Files

| Log File | Description |
|----------|-------------|
| `~/.elara/logs/server.log` | Server logs |
| `~/.elara/logs/agent/*.log` | Agent logs |
| `~/.elara/audit.log` | Security audit log |
| Environment-specific | Check `ELARA_LOG_LEVEL` |

### Environment Variables

```bash
# Check key configuration
echo $ELARA_ENV
echo $ELARA_LOG_LEVEL
echo $ELARA_DEFAULT_PROVIDER
echo $ELARA_API_KEY

# Check WhatsApp
echo $ELARA_WHATSAPP_ENABLED
echo $ELARA_WHATSAPP_VERIFY_TOKEN
```

---

## Recovery Procedures

### Recovery: Server Unresponsive

```bash
# 1. Stop the server
elara stop

# 2. Check logs
tail -f ~/.elara/logs/server.log

# 3. Start again
elara start
```

### Recovery: Corrupted Memory

```bash
# 1. Stop the server
elara stop

# 2. Back up corrupted file
mv ~/.elara/memories.json ~/.elara/memories.json.bak

# 3. Start server (creates new memory file)
elara start

# 4. Verify memory works
# (check Memory panel in dashboard)
```

### Recovery: Full Reset

```bash
# 1. Stop the server
elara stop

# 2. Reset configuration
elara config reset --confirm

# 3. Start fresh
elara start

# 4. Re-run onboarding
elara onboard --reconfigure
```

### Recovery: Update Rollback

```bash
# 1. List rollback targets
elara rollback list

# 2. Roll back to previous version
elara rollback to 0.0.9

# 3. Verify
elara status
```

---

## Prevention

1. **Keep ELARA updated**: `elara update`
2. **Backup regularly**: `cp -r ~/.elara ~/.elara-backup-$(date +%F)`
3. **Monitor logs**: `tail -f ~/.elara/logs/server.log`
4. **Check health weekly**: `elara doctor`
5. **Review audit logs**: `ls -la ~/.elara/audit.log`
6. **Use strong API keys**: `openssl rand -hex 32`
7. **Keep data directory secure**: `chmod 700 ~/.elara`

---

## Getting Help

- **Issues**: Open an issue in the ELARA repository
- **Security**: Report vulnerabilities privately (see security guide)
- **Documentation**: Check the docs in this directory
- **Community**: Join discussions in the ELARA repository

---

## Roman Urdu Version / رومن اردو ورژن

### تیز تشخیص سازی

#### صحت چیک لانچ کریں
```bash
# مکمل صحت چیک (فراہم کنندہ، ایجنٹس، مانیٹرنگ)
elara doctor

# اسکرپٹنگ کے لیے JSON آؤٹ پٹ
elara doctor --json
```

#### سرور کی اسٹیٹس چیک کریں
```bash
# انسانی قابل فہم اسٹیٹس
elara status

# JSON آؤٹ پٹ
elara status --json
```

#### سرور لاگز دکھائیں
```bash
# سرور لاگز کے ساتھ ڈیلی
elara logs

# لاگز کے ساتھ رہنا
elara logs -f

# خاص ایجنٹ کے لاگز کے ساتھ ڈیلی
elara logs --agent cortex
```

---

## عام مسائل

### 1. سرور شروع نہیں ہو رہا

**علائم:**
- `elara start` میں غلطی آتی ہے
- پورٹ 8000 مصروف ہے
- ڈیٹا بیس مقفل ہے

**تشخیص:**
```bash
# چیک کریں کہ کیا سرور فعال ہے
elara status

# پورٹ کا استعمال چیک کریں
sudo lsof -i :8000

# لاگز دیکھیں
tail -f ~/.elara/logs/server.log
```

**حل:**
| مسئلہ | حل |
|-------|----------|
| پورٹ 8000 مصروف | `elara stop` پھر `elara start` کریں، یا پورٹ بد لیں: `elara config set server.port 8080` |
| ڈیٹا بیس مقفل | سرور روکیں، کلاچ ہٹائیں: `rm ~/.elara/data/*.db-wal` |
| ڈپنڈینسیز کی کمی | چلائیں: `pip install -e .` |

---

### 2. Ollama کنکشن رفض

**علائم:**
- `elara status` میں `ollama: unreachable` دکھائی دیتا ہے
- `default_provider: ollama`

**تشخیص:**
```bash
# Ollama سرور چیک کریں
curl http://127.0.0.1:11434/api/tags

# چیک کریں کہ کیا Ollama چلتا ہے
systemctl status ollama
pgrep -a ollama
```

**حل:**
```bash
# Ollama شروع کریں
systemctl start ollama
# یا: ollama serve

# کنفیگر چیک کریں
elara config get server.ollama_url

# Ollama URL تھر کریں
elara config set server.ollama_url http://127.0.0.1:11434
```

---

### 3. واٹس ایپ کے مسئلے

**علائم:**
- آن بورڈنگ میں QR کوڈ لوڈ نہیں ہو رہا
- واٹس ایپ ورکر شروع نہیں ہو رہا
- اسکرین کروائیے کے بعد "واٹس ایپ نہیں پیئر کیا گیا"

**تشخیص:**
```bash
# واٹس ایپ ورکر کی اسٹیٹس چیک کریں
elara status

# واٹس ایپ ورکر لاگز دیکھیں
elara logs --agent whatsapp

# ماحولیاتی متغیرات چیک کریں
echo $ELARA_WHATSAPP_ENABLED
echo $ELARA_WHATSAPP_VERIFY_TOKEN
```

---

### 4. میموری کے مسائل

**علائم:**
- میموری پینل خالی دکھائی دیتی ہے
- `memories.json` نہیں ملا
- میموری کی کوئی بھی پوچھ کے نتائج نہیں ملیں

**حل:**
| مسئلہ | حل |
|-------|----------|
| میموری لوڈ نہیں ہوا | سرور دہیں کریں: `elara restart` |
| میموری فائل کراپٹڈ | سرور روکیں، فائل بیک اپ لیں اور ری سیٹ کریں، یا `elara config reset --confirm` |
| میموری پاتھ غلط | صحیح پاتھ سیٹ کریں: `elara config set server.memory_path ~/.elara/memories.json` |

---

### 5. فراہم کنندہ کی تنظیم کے مسائل

**حل:**
| فراہم کنندہ | چیک | فکس |
|-----------|-------|-----|
| **Ollama** | `curl http://127.0.0.1:11434/api/tags` | Ollama انسٹال کریں: `curl -fsSL https://ollama.com/install.sh \| sh` |
| **FreeLLM** | `curl http://127.0.0.1:3001/v1/models` | پورٹ 3001 پر FreeLLM سرور شروع کریں |
| **Gemini** | `GEMINI_API_KEY` ماحولیاتی متغیر چیک کریں | کلید سیٹ کریں: `export GEMINI_API_KEY=your-key` |
| **Magnitude** | `curl http://127.0.0.1:11435/v1/models` | Magnitude سرور شروع کریں |

---

### 6. ٹولز کام نہیں کر رہے

**حل:**
```bash
# تمام ٹولز کی لنک
elara tools list

# مخصوص ٹول کی تفصیل دکھائیں
elara tools info file_read

# چیک کریں کہ کیا ٹول رجسٹرڈ ہے
python -c "from elara.tools.registry import ToolRegistry; r=ToolRegistry(); print([t.name for t in r.list()])"
```

---

### 7. آواز کے مسائل

**حل:**
| مسئلہ | حل |
|-------|----------|
| STT دستیاب نہیں | Vosk انسٹال کریں: `pip install vosk` |
| TTS دستیاب نہیں | Edge TTS انسٹال کریں: `pip install edge-tts` یا Piper: `pip install piper-tts` |
| ویک-ورڈ ڈیٹیکشن نہیں کر رہا | ڈھہر چیک کریں: `elara config set voice.wakeword_threshold 0.5` |
| سیشن کی خرابیاں | سرور دہیں کریں: `elara restart` |

---

### 8. سیکیورٹی واؤلٹ کے مسائل

**حل:**
| مسئلہ | حل |
|-------|----------|
| پرمیشن انکار | فائل پرمیشنز صحیح کریں: `chmod 600 ~/.elara/vault.enc` |
| کی رنگ دستیاب نہیں | کی رنگ بیک اینڈ چیک کریں: `elara config get security.keyring_backend` |
| پریمل واؤلٹ دریافت ہوا | مigrے خودکار ہے؛ مigrے کے پیغامات کے لیے لاگز دیکھیں |
| واؤلٹ کراپٹڈ | بیک اپ لیں اور ری سیٹ کریں، یا `elara config reset --confirm` |

---

### 9. آڈٹ لاگ کے مسائل

**حل:**
| مسئلہ | حل |
|-------|----------|
| کوئی لاگ لاکھا | فائل پرمیشنز چیک کریں، یقینی بناوا ранے گا کہ `data/` ڈائریکٹری موجود ہے |
| آڈٹ ڈس ایبل | `ELARA_LOG_LEVEL` کیPTT `CRITICAL` نہیں ہے |
| فائل بھیڑ بھرتی ہے | آڈٹ لاگگنگ_append-only ہے؛ لگیٹ روٹیشن کی نظر رکھیں۔ |

---

### 10. اپ ڈیٹ/رول بیک مسائل

**حل:**
| مسئلہ | حل |
|-------|----------|
| اپ ڈیٹ فیل | ڈسک اسپیس چیک کریں: `df -h`؛ لاگز چیک کریں |
| رول بیک فیل | یقینی بناوا ранے گا کہ ٹارگٹ ورژن موجود ہے؛ بیک اپ چیک کریں |
| ورژن میس میٹچ | `--version` بٹن کا استعمال کریں: `elara update --version 0.1.0` |

---

## اصلاحی کمانڈز

### سرور کی تشخیص

```bash
# مکمل صحت چیک
elara doctor

# تفصیلی اسٹیٹس
elara status --json

# API چیک کریں
curl -H "X-API-Key: $ELARA_API_KEY" http://127.0.0.1:8000/status
```

### لاگ فائلز

| لاگ فائل | وضاحت |
|----------|-------------|
| `~/.elara/logs/server.log` | سرور لاگز |
| `~/.elara/logs/agent/*.log` | ایجنٹ لاگز |
| `~/.elara/audit.log` | سیکیورٹی آڈٹ لاگ |
| ماحولیاتی متغیرات کے مطابق | `ELARA_LOG_LEVEL` چیک کریں |

---

## بازیابی کے طریقے

### بازیابی: سرور غیر فعال

### بازیافت: میموری کھراڑا

### بازیافت: مکمل ری سیٹ

### بازیافت: اپ ڈیٹ رول بیک

---

## بچوائی

1. **ELARA کو اپ ڈیٹ رکھیں**: `elara update`
2. **بارا بار بیک اپ لیں**: `cp -r ~/.elara ~/.elara-backup-$(date +%F)`
3. **لاگز کا مانیٹرنگ کریں**: `tail -f ~/.elara/logs/server.log`
4. **ہیکھ چیک کریں**: `elara doctor`
5. **آڈٹ لاگوں کو_review کریں**: `ls -la ~/.elara/audit.log`
6. **ایک قوی API کلید استعمال کریں**: `openssl rand -hex 32`
7. ** ڈیٹا ڈائریکٹری کو محفوظ رکھیں**: `chmod 700 ~/.elara`

---

## مدد حاصل کریں

- **مسائل**: ELARA ریپوزٹوری میں ایک مسائل کھولیں
- **سیکیورٹی**: نا اعتمادیتوں کا ذریعہ ذریعہ خفیہ رپورٹ کریں (سیکیورٹی گائیڈ دیکھیں)
- **دستاویز**: اس ڈائریکٹری میں دستاویزات کو چیک کریں
- **کمیونٹی**: ELARA ریپوزٹوری میں بحثوں میں شامل ہوں

---

## Roman Urdu Version / رومن اردو ورژن
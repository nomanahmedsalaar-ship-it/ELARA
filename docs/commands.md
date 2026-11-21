# ELARA CLI Commands Reference

> **ELARA** — Personal AI Operating Layer  
> Complete reference for the `elara` command-line interface.

---

## Global Options

| Flag | Description |
|------|-------------|
| `-v`, `--verbose` | Verbose output for debugging |

---

## Command Overview

| Command | Description |
|---------|-------------|
| `status` | Show server and service status |
| `doctor` | Run dependency and system health checks |
| `tools` | List, enable, disable tools |
| `agents` | List, start, stop agents |
| `config` | Get/set configuration |
| `update` | Check and apply updates |
| `rollback` | Roll back to previous version |
| `repair` | Diagnose and fix installation issues |
| `uninstall` | Remove ELARA |
| `admin` | Admin bootstrap — create the first admin (first run) |
| `onboard` | Launch and manage first-run wizard |
| `start` | Start the server |
| `stop` | Stop the server |
| `restart` | Restart the server |
| `logs` | Tail server logs |
| `version` | Print version info |
| `help` | Show this help |

---

## Configuration

### `elara config`

**Description:** Get/set configuration values.

#### Subcommands

| Command | Description |
|---------|-------------|
| `get <key>` | Get a config value (dot notation) |
| `set <key> <value>` | Set a config value (dot notation) |
| `show [--json]` | Show all config (secrets redacted) |
| `reset [--confirm]` | Reset to defaults |
| `providers` | Interactive provider setup wizard |
| `path` | Show config and data directories |

#### Examples

```bash
# Get a config value
elara config get server.port

# Set a config value
elara config set server.port 8000

# Show all config (secrets redacted)
elara config show

# Show config as JSON
elara config show --json

# Reset to defaults
elara config reset --confirm

# Interactive provider setup wizard
elara config providers

# Show config and data directories
elara config path
```

---

## Status

### `elara status`

**Description:** Show server and service status.

#### Options

| Flag | Description |
|------|-------------|
| `--json` | Output as JSON |

#### Examples

```bash
# Human-readable status
elara status

# JSON output
elara status --json

# Output:
# status: online
# service: elara
# provider: ollama
# model: llama3.1:8b
# ollama: online
# magnitude: skipped
# visuals: ready
# monitoring: healthy
```

---

## Doctor

### `elara doctor`

**Description:** Run dependency and system health checks.

#### Options

| Flag | Description |
|------|-------------|
| `--fix` | Auto-fix issues |
| `--json` | Output as JSON |

#### Examples

```bash
# Run health checks
elara doctor

# Auto-fix issues
elara doctor --fix

# JSON output
elara doctor --json
```

---

## Tools

### `elara tools`

**Description:** List, enable, disable tools.

#### Subcommands

| Command | Description |
|---------|-------------|
| `list [--json]` | List all tools |
| `enable <name>` | Enable a tool |
| `disable <name>` | Disable a tool |
| `info <name>` | Show tool details |

#### Examples

```bash
# List all tools
elara tools list

# Enable a tool
elara tools enable calc

# Disable a tool
elara tools disable calc

# Show tool details
elara tools info calc
```

---

## Agents

### `elara agents`

**Description:** List, start, stop agents.

#### Subcommands

| Command | Description |
|---------|-------------|
| `list [--json]` | List all agents |
| `start <name>` | Start an agent |
| `stop <name>` | Stop an agent |
| `logs <name> [--follow]` | Tail agent logs |

#### Examples

```bash
# List all agents
elara agents list

# Start an agent
elara agents start cortex

# Stop an agent
elara agents stop cortex

# Tail agent logs
elara agents logs cortex

# Follow logs
elara agents logs cortex -f
```

---

## Update

### `elara update`

**Description:** Check and apply updates.

#### Options

| Flag | Description |
|------|-------------|
| `--check` | Check only, don't install |
| `--channel` | Switch update channel (`stable` or `beta`) |
| `--version` | Install specific version |

#### Examples

```bash
# Check for updates
elara update --check

# Check and install
elara update

# Switch to beta channel
elara update --channel beta

# Install specific version
elara update --version 0.1.0
```

---

## Rollback

### `elara rollback`

**Description:** Roll back to previous version.

#### Subcommands

| Command | Description |
|---------|-------------|
| `to <version>` | Roll back to specific version |
| `list [--json]` | List available rollback targets |
| `--to <version>` | Roll back to specific version (alternative) |

#### Examples

```bash
# Roll back to a version
elara rollback to 0.0.9

# List available rollback targets
elara rollback list

# JSON output
elara rollback list --json

# Alternative syntax
elara rollback --to 0.0.9
```

---

## Repair

### `elara repair`

**Description:** Diagnose and fix installation issues.

#### Options

| Flag | Description |
|------|-------------|
| `--fix` | Auto-apply all safe fixes |

#### Examples

```bash
# Diagnose issues
elara repair

# Auto-fix
elara repair --fix
```

---

## Uninstall

### `elara uninstall`

**Description:** Remove ELARA.

#### Options

| Flag | Description |
|------|-------------|
| `--force` | Non-interactive, remove everything |
| `--keep-data` | Preserve user data |
| `--keep-config` | Preserve user config |

#### Examples

```bash
# Interactive uninstall (preserves data by default)
elara uninstall

# Force remove everything
elara uninstall --force

# Keep user data and config
elara uninstall --keep-data --keep-config
```

---

## Admin

### `elara admin create`

**Description:** Admin bootstrap — create the first admin (first run only).

#### Examples

```bash
# Create the first admin (bootstrap)
elara admin create
```

---

## Onboard

### `elara onboard`

**Description:** Launch and manage first-run wizard.

#### Subcommands

| Command | Description |
|---------|-------------|
| `--next` | Launch wizard and go to next step |
| `--status` | Show current onboarding status |
| `--reset` | Reset onboarding to initial state |
| `--reconfigure` | Reconfigure after first run |

#### Examples

```bash
# Launch the wizard
elara onboard

# Next step
elara onboard --next

# Check status
elara onboard --status

# Reset
elara onboard --reset

# Reconfigure
elara onboard --reconfigure
```

---

## Server Lifecycle

### `elara start`

**Description:** Start the server.

```bash
elara start
```

### `elara stop`

**Description:** Stop the server.

```bash
elara stop
```

### `elara restart`

**Description:** Restart the server.

```bash
elara restart
```

---

## Logs

### `elara logs`

**Description:** Tail server logs.

#### Options

| Flag | Description |
|------|-------------|
| `--follow`, `-f` | Follow logs |
| `--agent <name>` | Tail specific agent logs |

#### Examples

```bash
# Tail server logs
elara logs

# Tail agent logs
elara logs --agent cortex

# Follow logs
elara logs -f
```

> **Note:** Log tailing is a placeholder in the current implementation. Use `journalctl` or check log files for production use.

---

## Version

### `elara version`

**Description:** Print version info.

```bash
elara version
```

#### Output

```text
ELARA Version Info
version: 0.1.0
profile: full
install_path: /opt/elara/current
python: 3.14.0
os: Linux
uptime: N/A
```

---

## Handy Examples

```bash
# Full health check and status
elara doctor
elara status

# Enable a tool
elara tools enable file_read file_write

# Start an agent and watch logs
elara agents start cortex
elara agents logs cortex -f

# Update and rollback
elara update --check
elara update
elara rollback to 0.0.9

# Repair and restart
elara repair --fix
elara restart

# Re-run onboarding
elara onboard --reconfigure
```

---

## Roman Urdu Version / رومن اردو ورژن

### عام آپشن

| فیق | وضاحت |
|------|-------------|
| `-v`, `--verbose` | تصحیح کے لیے تفصیلی آؤٹ پٹ |

---

### کمانڈ کا مرحلہ بندی

| کمانڈ | وضاحت |
|---------|-------------|
| `status` | سرور اور سروس کی اسٹیٹس دکھائیں |
| `doctor` | ڈپنڈینسی اور سسٹم ہیلتھ چیکز کے لیے |
| `tools` | ٹولز کی لنک، انبی، ڈس ایبل کریں |
| `agents` | ایجنٹس کی لنک، شروع کریں، روکیں |
| `config` | کنفیگر کی حاصل کریں/ سیٹ کریں |
| `update` | اپ ڈیٹس کی جانچ کریں اور لاہی کریں |
| `rollback` | پچھلی ورژن کے لیے ری بیک کریں |
| `repair` | انسٹالیشن کے مسائل کی محسوس اور ٹھیک کریں |
| `uninstall` | ELARA کو ہٹا دیں |
| `admin` | ایڈمن بوٹ اسٹرپ — پہلا ایڈمن بنائیں (پہلا ران) |
| `onboard` | پہلا ران وو زارڈ لانچ کریں اور مینج کریں |
| `start` | سرور شروع کریں |
| `stop` | سرور روکیں |
| `restart` | سرور دہیں کریں |
| `logs` | سرور لاگز کے ساتھ ڈیلی |
| `version` | ورژن کی معلومات کا ایکس کریں |
| `help` | اس ہیل دکھائیں |

---

## کنفیگریشن

### `elara config`

**وضاحت:** کنفیگر فیقوں کو حاصل یا سیٹ کریں۔

#### افراز

| کمانڈ | وضاحت |
|---------|-------------|
| `get <key>` | کنفیگر فیق حاصل کریں (ڈوٹ نوتیشن) |
| `set <key> <value>` | کنفیگر فیق سیٹ کریں (ڈوٹ نوتیشن) |
| `show [--json]` | تمام کنفیگر دکھائیں (سیکریٹس ریڈی کٹے ہوئے) |
| `reset [--confirm]` | ڈیفالٹس کے لیے ری سیٹ کریں |
| `providers` | انٹرایکٹو فراہم کنندہ سیٹ اپ وو زارڈ |
| `path` | کنفیگر اور ڈیٹا ڈائریکٹری دکھائیں |

#### مثال

```bash
# کنفیگر فیق حاصل کریں
elara config get server.port

# کنفیگر فیق سیٹ کریں
elara config set server.port 8000

# تمام کنفیگر دکھائیں (سیکریٹس ریڈی کٹے ہوئے)
elara config show

# کنفیگر کو JSON کے طور پر دکھائیں
elara config show --json

# ڈیفالٹس کے لیے ری سیٹ کریں
elara config reset --confirm

# انٹرایکٹو فراہم کنندہ سیٹ اپ وو زارڈ
elara config providers

# کنفیگر اور ڈیٹا ڈائریکٹری دکھائیں
elara config path
```

---

## اسٹیٹس

### `elara status`

**وضاحت:** سرور اور سروس کی اسٹیٹس دکھائیں۔

#### آپشن

| فیق | وضاحت |
|------|-------------|
| `--json` | JSON کے طور پر آؤٹ پٹ |

#### مثال

```bash
# انسانی قابل فہم اسٹیٹس
elara status

# JSON آؤٹ پٹ
elara status --json
```

---

## ڈاکٹر

### `elara doctor`

**وضاحت:** ڈپنڈینسی اور سسٹم ہیلتھ چیکز کے لیے۔

#### آپشن

| فیق | وضاحت |
|------|-------------|
| `--fix` | خودکار حل کریں |
| `--json` | JSON کے طور پر آؤٹ پٹ |

---

## ٹولز

### `elara tools`

**وضاحت:** ٹولز کی لنک، انبی، ڈس ایبل کریں۔

#### افراز

| کمانڈ | وضاحت |
|---------|-------------|
| `list [--json]` | تمام ٹولز کی لنک |
| `enable <name>` | کوئی بھی ٹول انبی |
| `disable <name>` | کوئی بھی ٹول ڈس ایبل |
| `info <name>` | ٹول کی تفصیل دکھائیں |

---

## ایجنٹس

### `elara agents`

**وضاحت:** ایجنٹس کی لنک، شروع کریں، روکیں۔

#### افراز

| کمانڈ | وضاحت |
|---------|-------------|
| `list [--json]` | تمام ایجنٹس کی لنک |
| `start <name>` | کوئی بھی ایجنٹ شروع کریں |
| `stop <name>` | کوئی بھی ایجنٹ روکیں |
| `logs <name> [--follow]` | ایجنٹ لاگز کے ساتھ ڈیلی |

---

## اپ ڈیٹ

### `elara update`

**وضاحت:** اپ ڈیٹس کی جانچ کریں اور لاہی کریں۔

#### آپشن

| فیق | وضاحت |
|------|-------------|
| `--check` | صرف جانچ کریں، انسٹال نہ کریں |
| `--channel` | چینل سواچ (`stable` یا `beta`) |
| `--version` | خاص ورژن لاہی کریں |

---

## رول بیک

### `elara rollback`

**وضاحت:** پچھلی ورژن کے لیے ری بیک کریں۔

#### افراز

| کمانڈ | وضاحت |
|---------|-------------|
| `to <version>` | خاص ورژن کے لیے ری بیک کریں |
| `list [--json]` | دستیاب ری بیک ٹارگٹس کی لنک |
| `--to <version>` | خاص ورژن کے لیے ری بیک کریں (غير معمولی) |

---

## ریپیر

### `elara repair`

**وضاحت:** انسٹالیشن کے مسائل کی محسوس اور ٹھیک کریں۔

#### آپشن

| فیق | وضاحت |
|------|-------------|
| `--fix` | تمام محفوظ حل خودکار کریں |

---

## آن انسٹال

### `elara uninstall`

**وضاحت:** ELARA کو ہٹا دیں۔

#### آپشن

| فیق | وضاحت |
|------|-------------|
| `--force` | غیر انٹرایکٹو، سب کچھ ہٹا دیں |
| `--keep-data` | صارف کا ڈٹا محفوظ رکھیں |
| `--keep-config` | صارف کا کنفیگر محفوظ رکھیں |

---

## ایڈمن

### `elara admin create`

**وضاحت:** ایڈمن بوٹ اسٹرپ — پہلا ایڈمن بنائیں (صرف پہلا ران)۔

---

## آن بورڈنگ

### `elara onboard`

**وضاحت:** پہلا ران وو زارڈ لانچ کریں اور مینج کریں۔

#### افراز

| فیق | وضاحت |
|------|-------------|
| `--next` | وو زارڈ لانچ کریں اور اگلا مرحلہ جائیں |
| `--status` | موجودہ آن بورڈنگ اسٹیٹس دکھائیں |
| `--reset` | آن بورڈنگ کو ابتدائی حالت میں دہیں کریں |
| `--reconfigure` | پہلا ران کے بعد دہیں کر کے دہیں کریں |

---

## سرور کی لائف سائیکل

### `elara start`
**وضاحت:** سرور شروع کریں۔

### `elara stop`
**وضاحت:** سرور روکیں۔

### `elara restart`
**وضاحت:** سرور دہیں کریں۔

---

## لاگز

### `elara logs`

**وضاحت:** سرور لاگز کے ساتھ ڈیلی۔

#### آپشن

| فیق | وضاحت |
|------|-------------|
| `--follow`, `-f` | لاگز کے ساتھ رہنا |
| `--agent <name>` | خاص ایجنٹ کے لاگز کے ساتھ ڈیلی |

> **نوٹ:** لاگز کی ڈیلی اس sweating میں پلے ہے۔ پروڈکشن کے لیے `journalctl` استعمال کریں یا لاگز فائلز چیک کریں۔

---

## ورژن

### `elara version`

**وضاحت:** ورژن کی معلومات کا ایکس کریں۔

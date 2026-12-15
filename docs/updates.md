> **Implementation status (15 December 2026):** The commands described below are a roadmap/reference, not a promise that updates or restores are currently operational. `elara update` and `elara rollback` intentionally fail closed; `elara update --check` is read-only. ELARA does not currently provide a verified transactional installer rollback. Do not assume an automatic backup was created, and do not use the example restore commands as a substitute for a tested recovery procedure. This warning will remain until backup integrity, atomic activation, migration safety, and post-restore health checks are implemented and tested.

# ELARA Updates & Rollbacks Guide

> **ELARA** — Personal AI Operating Layer  
> Complete guide to updating, rolling back, and maintaining ELARA.

---

## Update System Overview

ELARA includes a built-in update system that supports:
- **Version checking** — Check for new releases
- **Channel management** — Switch between stable and beta channels
- **Version pinning** — Install specific versions
- **Rollback** — Revert to previous versions

---

## Check for Updates

```bash
# Check for updates (does not install)
elara update --check

# Output example:
#   Current version: 0.1.0
#   Latest version: 0.1.1
#   Update available: true
#   Channel: stable
```

---

## Install Updates

```bash
# Check and install update (if available)
elara update

# Install a specific version
elara update --version 0.1.1

# Output:
#   Downloading elara 0.1.1...
#   Installing...
#   Verifying...
#   Update complete: 0.1.0 → 0.1.1
```

---

## Update Channels

ELARA supports two update channels:

| Channel | Description |
|---------|-------------|
| `stable` | Stable releases (default) |
| `beta` | Beta releases with latest features |

### Switch Channels

```bash
# Switch to beta channel
elara update --channel beta

# Switch to stable channel
elara update --channel stable
```

### Check Channel

```bash
# Check current channel
elara update --check
#  → Channel: stable
```

---

## Rollbacks

If an update causes issues, you can roll back to a previous version.

### List Rollback Targets

```bash
# List available rollback targets
elara rollback list

# JSON output
elara rollback list --json
```

### Roll Back to a Version

```bash
# Roll back to a specific version
elara rollback to 0.0.9

# Alternative syntax
elara rollback --to 0.0.9
```

### Rollback Workflow

```bash
# 1. Check current version
elara version
# → version: 0.1.1

# 2. Notice issues, list rollback targets
elara rollback list
# → 0.1.1, 0.1.0, 0.0.9, ...

# 3. Roll back to previous version
elara rollback to 0.1.0

# 4. Verify
elara status
```

---

## Backup Before Updates

### Automatic Backup

ELARA automatically creates backups before updates. Backups are stored in:

```
/opt/elara/backups/          # System installation
~/.elara/backups/            # User data
```

### Manual Backup

```bash
# Backup user data
tar czf elara-backup-$(date +%F).tar.gz ~/.elara

# Backup system installation
tar czf elara-system-backup-$(date +%F).tar.gz /opt/elara
```

### Restore Backup

```bash
# Restore user data
tar xzf elara-backup-2026-11-20.tar.gz -C /

# Restore system installation
sudo tar xzf elara-system-backup-2026-11-20.tar.gz -C /
```

---

## Version Management

### Version Information

```bash
# Print version info
elara version

# Output:
#   ELARA Version Info
#   version: 0.1.0
#   profile: full
#   install_path: /opt/elara/current
#   python: 3.14.0
#   os: Linux
#   uptime: N/A
```

### Version Comparison

| Version Pattern | Meaning |
|-----------------|---------|
| `0.1.0` | Major.minor.patch |
| `0.0.9` | Previous stable |
| `0.1.1` | Latest stable |

---

## Update Locations

### System Installation

```
/opt/elara/
├── current/           # Active version symlink
├── versions/          # Versioned releases
│   ├── 0.1.0/
│   ├── 0.1.1/
│   └── 0.1.2/
└── backups/           # Rollback snapshots
```

### User Data

```
~/.elara/
├── config.yaml        # User config
├── memories.json      # Long-term memory
├── vault.enc          # Encrypted credential vault
├── audit.log          # Security audit log
├── whatsapp/          # WhatsApp session/data
└── backups/           # User data backups
```

---

## Update Verification

### Verify Update

```bash
# Verify server is running after update
elara status

# Check version
elara version

# Run health check
elara doctor
```

### Common Update Issues

| Issue | Solution |
|-------|----------|
| Update download fails | Check internet connection; check disk space |
| Install fails | Check permissions; stop server before updating |
| Version mismatch | Use `--version` flag or check channel |
| Rollback fails | Verify target version exists; check backup |

---

## Backup & Restore

### Full System Backup

```bash
# Backup user data
tar czf ~/elara-user-backup-$(date +%F).tar.gz ~/.elara

# Backup system installation (requires sudo)
tar czf ~/elara-system-backup-$(date +%F).tar.gz /opt/elara
```

### Restore from Backup

```bash
# Restore user data
tar xzf ~/elara-user-backup-2026-11-20.tar.gz -C /

# Restore system installation
sudo tar xzf ~/elara-system-backup-2026-11-20.tar.gz -C /
```

---

## Maintenance

### Monthly Maintenance Checklist

- [ ] Check for updates: `elara update --check`
- [ ] Backup user data: `tar czf ~/.elara-backup-$(date +%F).tar.gz ~/.elara`
- [ ] Review audit logs: `ls -la ~/.elara/audit.log`
- [ ] Check disk space: `df -h`
- [ ] Test `elara doctor`: `elara doctor`

### Before Major Updates

1. Backup user data
2. Stop ELARA server
3. Check current version: `elara version`
4. Check rollback targets: `elara rollback list`
5. Apply update
6. Verify: `elara status` and `elara doctor`

---

## Roman Urdu Version / رومن اردو ورژن

### اپ ڈیٹس سسٹم کا مرحلہ بندی

ELARA میں ایک اٹو میموری انجن ہے جو یہ ممکن بناتی ہے:
- **ورژن کی جانچ** — نیا ریلیز ملیں
- **چینل مینجمنٹ** — استائاب اور بیٹا چینلز کے درمیان بھرائیں
- **ورژن پننگ** — خاص ورژن کی لاہی کریں
- **رول بیک کریں** — پچھلی ورژنز کو واپس کریں

---

## اپ ڈیٹس کی جانچ کریں

```bash
# اپ ڈیٹس کی جانچ کریں (نسٹال نہیں کرتے)
elara update --check

# آؤٹ پٹ کا مثال:
#   حالہ ورژن: 0.1.0
#   آخری ورژن: 0.1.1
#   اپ ڈیٹ دستیاب: true
#   چینل: stable
```

---

## اپ ڈیٹس انسٹال کریں

```bash
# اپ ڈیٹ کی جانچ کریں اور انسٹال کریں (موجود ہو تو)
elara update

# کسی خاص ورژن کی لاہی کریں
elara update --version 0.1.1

# آؤٹ پٹ:
#   ELARA 0.1.1 ڈون لوڈ کر رہا ہے...
#   انسٹال ہو رہا ہے...
#   تصدیق کر رہا ہے...
#   اپ ڈیٹ مکمل: 0.1.0 → 0.1.1
```

---

## اپ ڈیٹ چینلز

ELARA دو اپ ڈیٹ چینلز کی حمایت کرتی ہے:

| چینل | وضاحت |
|---------|-------------|
| `stable` | مستوار ریلیز (ڈیفالٹ) |
| `beta` | بیٹا ریلیز کے ساتھ تازہ ترین فیچرز |

### چینلز تبدیل کریں

```bash
# بیٹا چینل پر بھرائیں
elara update --channel beta

# استائاب چینل پر بھرائیں
elara update --channel stable
```

---

## رول بیکس

اگر کسی اپ ڈیٹ کے باعث مسائل پیش آتے ہیں، تو آپ کسی پچھلے ورژن کے لیے ری بیک کرسکتے ہیں۔

### رول بیک ٹارگٹس کی لنک

```bash
# دستیاب رول بیک ٹارگٹس کی لنک
elara rollback list

# JSON آؤٹ پٹ
elara rollback list --json
```

### کوئی بھی ورژن کے لیے ری بیک کریں

```bash
# کوئی بھی ورژن کے لیے ری بیک کریں
elara rollback to 0.0.9

# غیر معمولی سیکشن کا استعمال
elara rollback --to 0.0.9
```

---

## اپ ڈیٹس سے پہلے بیک اپ

### خودکار بیک اپ

ELARA خودکار طور پر اپ ڈیٹس سے پہلے بیک اپ بناتی ہے۔ بیک اپز میں محفوظ ہیں:

```
/opt/elara/backups/          # سسٹم انسٹلشن
~/.elara/backups/            # صارف کا ڈٹا
```

### مینوئل بیک اپ

```bash
# صارف کا ڈٹا بیک اپ
tar czf elara-backup-$(date +%F).tar.gz ~/.elara

# سسٹم انسٹالیشن بیک اپ
tar czf elara-system-backup-$(date +%F).tar.gz /opt/elara
```

---

## ورژن مینجمنٹ

### ورژن کی معلومات

```bash
# ورژن کی معلومات کا ایکس کریں
elara version
```

---

## اپ ڈیٹ کی تصدیق

### اپ ڈیٹ کی تصدیق کریں

```bash
# اپ ڈیٹ کے بعد سرور چیک کریں
elara status

# ورژن چیک کریں
elara version

# صحت چیک کریں
elara doctor
```

---

## بیک اپ اور ری استور

### مکمل سسٹم بیک اپ

### ری استور کریں بیک اپ کے ساتھ

---

## مینٹیننس

### مکمل مینٹیننس کی چیک لسٹ

- [ ] اپ ڈیٹس کی جانچ کریں: `elara update --check`
- [ ] صارف کا ڈٹا بیک اپ لیں: `tar czf ~/.elara-backup-$(date +%F).tar.gz ~/.elara`
- [ ] آڈٹ لاگز کا جائزہ لیں: `ls -la ~/.elara/audit.log`
- [ ] ڈسک سپیس چیک کریں: `df -h`
- [ ] ٹیسٹ کریں: `elara doctor`

---

## Roman Urdu Version / رومن اردو ورژن
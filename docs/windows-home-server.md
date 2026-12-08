# Windows home-server pilot (LAN access)

This guide is for a **manual home-network pilot** on a Windows 10/11 PC. It is not a claim that ELARA has been live-tested on every Windows machine. Keep the PC on a trusted **Private** Wi-Fi/LAN network and do not expose port 8000 to the public internet.

## 1. Install

Install Python 3.14.x and Git, then open a fresh PowerShell window:

```powershell
$installer = Join-Path $env:TEMP "elara-install.ps1"
Invoke-WebRequest "https://raw.githubusercontent.com/nomanahmedsalaar-ship-it/ELARA/main/install.ps1" -OutFile $installer
& $installer -Yes
```

Open a new PowerShell window after installation so the updated user PATH is loaded. Verify:

```powershell
elara --help
python --version
git --version
```

The current package requires Python 3.14.x.

## 2. Server settings and persistent identity secret

The default server listens on `0.0.0.0:8000`, so devices on the same LAN can connect. You can override the host or port for a special setup:

```powershell
$env:ELARA_HOST = "0.0.0.0"
$env:ELARA_PORT = "8000"
```

ELARA now creates a random JWT signing secret automatically on first authenticated use and stores it in its persistent application-data directory (normally `%LOCALAPPDATA%\\ELARA\\jwt_secret.key`). It reuses the same secret after restart; do not delete this file or share it. Back it up together with ELARA's user data. An explicitly configured `ELARA_JWT_SECRET` still takes precedence for managed deployments.

## 3. Start ELARA

```powershell
elara start
```

The server listens on port 8000. Check the startup output for the LAN dashboard URL. If no address is printed, run `ipconfig` and find the IPv4 address of the active Wi-Fi or Ethernet adapter.

From another device connected to the same home network, open:

```text
http://<WINDOWS-PC-IP>:8000/ui/
```

Do not use this HTTP address for Google OAuth sign-in. Google sign-in from other devices needs a trusted HTTPS hostname and certificate, with the exact HTTPS callback URL registered in Google Cloud Console. Keep HTTP limited to a trusted LAN pilot.

## 4. Windows Firewall (Private network only)

If another device cannot connect, open PowerShell **as Administrator** and add a Private-profile-only inbound rule:

```powershell
New-NetFirewallRule -DisplayName "ELARA home LAN" -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8000 -Profile Private
```

Do not enable this rule for Public networks. Do not configure router port forwarding for ELARA.

## 5. First-run checks

On the Windows host:

```powershell
Invoke-RestMethod "http://127.0.0.1:8000/health"
elara doctor
```

Then use the browser dashboard to create the first account and configure the central AI provider as administrator. The first account is the initial administrator; later accounts must follow the configured approval flow.

**Windows doctor note:** `elara doctor` currently includes a systemd service check and placeholder provider checks. On Windows, a service-registration warning and “provider not checked” warnings are expected; this command is a diagnostic snapshot, not a Windows service installer or a live provider connectivity test.

## 6. Stop and restart

```powershell
elara stop
elara start
```

Keep any custom host/port environment values available to the process each time it starts. The generated JWT secret is persistent and does not need to be recreated. If the server fails, inspect the ELARA server log under `%USERPROFILE%\.elara\logs\` and check whether port 8000 is already in use:

```powershell
Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue
```

## Pilot acceptance checklist

- [ ] Installer completes on a clean Windows user account.
- [ ] `elara --help` and `elara doctor` run.
- [ ] Server starts and `/health` returns successfully.
- [ ] A second device on the same Private LAN opens the dashboard.
- [ ] Two separate accounts cannot access each other's chats or personal data.
- [ ] Admin provider configuration works for a normal member account.
- [ ] Restart preserves account data and sessions behave as expected.
- [ ] Stop/start works without leaving a stale process or PID record.

A successful GitHub Actions run is not a substitute for this real-device checklist. Record any failure with the exact PowerShell command and sanitized log output.

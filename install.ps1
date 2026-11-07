<# 
.SYNOPSIS
    ELARA One-Line Installer for Windows
.DESCRIPTION
    Installs ELARA AI Assistant Platform on Windows via Chocolatey.
    Usage: irm https://raw.githubusercontent.com/skullbrands/Elara/main/install.ps1 | iex
    Or:    powershell -c "irm https://raw.githubusercontent.com/skullbrands/Elara/main/install.ps1 | iex"
.NOTES
    Run in PowerShell 5.1+ or PowerShell 7+
    Requires: Windows 10/11, internet connection
#>

param(
    [switch]$Yes,
    [switch]$WithVoice,
    [switch]$WithVision,
    [switch]$SkipSystemDeps,
    [switch]$SkipShellRc,
    [switch]$Uninstall,
    [switch]$Quiet,
    [switch]$Verbose,
    [string]$InstallDir = "$env:LOCALAPPDATA\elara",
    [string]$BinDir = "$env:USERPROFILE\.local\bin",
    [string]$Branch = "main",
    [switch]$Help
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"

# Colors
$colors = @{
    RED     = [ConsoleColor]::Red
    GREEN   = [ConsoleColor]::Green
    YELLOW  = [ConsoleColor]::Yellow
    BLUE    = [ConsoleColor]::Cyan
    CYAN    = [ConsoleColor]::DarkCyan
    WHITE   = [ConsoleColor]::White
    GRAY    = [ConsoleColor]::Gray
}

function Write-Log {
    param([string]$Message, [string]$Level = "INFO")
    if ($Quiet -and $Level -eq "INFO") { return }
    $timestamp = Get-Date -Format "HH:mm:ss"
    $color = $colors[$Level] ?? $colors.WHITE
    Write-Host "[$timestamp] $Message" -ForegroundColor $color
}

function Write-Ok { Write-Log $args[0] "GREEN" }
function Write-Warn { Write-Log $args[0] "YELLOW" }
function Write-Err { Write-Log $args[0] "RED" }
function Write-Verbose { if ($Verbose) { Write-Log $args[0] "CYAN" } }

function Confirm {
    param([string]$Message)
    if ($Yes) { return $true }
    $choice = Read-Host "`n[$(Write-Host '?' -NoNewline -ForegroundColor Yellow)] $Message [y/N]"
    return $choice -match '^[Yy]$'
}

function Print-Banner {
    @"
╔══════════════════════════════════════════════════════════════╗
║                                                              ║
║    ███████╗██╗   ██╗██████╗ ███████╗██████╗ ███████╗██████╗  ║
║    ██╔════╝██║   ██║██╔══██╗██╔════╝██╔══██╗██╔════╝██╔══██╗ ║
║    ███████╗██║   ██║██████╔╝█████╗  ██████╔╝█████╗  ██████╔╝ ║
║    ╚════██║██║   ██║██╔═══╝ ██╔═══╝ ██╔══██╗██╔═══╝ ██╔══██╗ ║
║    ███████║╚██████╔╝██║     ███████╗██║  ██║███████╗██║  ██║ ║
║    ╚══════╝ ╚═════╝ ╚═╝     ╚══════╝╚═╝  ╚═╝╚══════╝╚═╝  ╚═╝ ║
║                                                              ║
║                    AI Assistant Platform                     ║
║                                                              ║
╚══════════════════════════════════════════════════════════════╝
"@ | ForEach-Object { Write-Host $_ -ForegroundColor Cyan }
}

function Print-Usage {
    @"
Usage: irm https://raw.githubusercontent.com/skullbrands/Elara/main/install.ps1 | iex [options]

Options:
    -Yes                  Non-interactive (assume yes to all prompts)
    -WithVoice            Install Piper TTS voice models
    -WithVision           Install Tesseract OCR
    -SkipSystemDeps       Skip system package installation
    -SkipShellRc          Don't modify PowerShell profile
    -Uninstall            Remove ELARA installation
    -Quiet                Suppress info logs
    -Verbose              Enable debug output
    -InstallDir DIR       Custom install directory (default: \$env:LOCALAPPDATA\elara)
    -BinDir DIR           Custom bin directory (default: \$env:USERPROFILE\.local\bin)
    -Branch BRANCH        Git branch to install (default: main)
    -Help                 Show this help

Examples:
    # Standard install
    irm https://raw.githubusercontent.com/skullbrands/Elara/main/install.ps1 | iex

    # Non-interactive with voice + vision
    irm .../install.ps1 | iex -Yes -WithVoice -WithVision

    # Custom location
    irm .../install.ps1 | iex -InstallDir "C:\elara" -BinDir "C:\bin"

    # Uninstall
    irm .../install.ps1 | iex -Uninstall
"@
}

function Check-Admin {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = [Security.Principal.WindowsPrincipal]::new($identity)
    return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Ensure-Chocolatey {
    if (-not (Get-Command choco -ea SilentlyContinue)) {
        Write-Log "Installing Chocolatey..."
        Set-ExecutionPolicy Bypass -Scope Process -Force
        [System.Net.ServicePointManager]::SecurityProtocol = [System.Net.ServicePointManager]::SecurityProtocol -bor 3072
        iex ((New-Object System.Net.WebClient).DownloadString('https://community.chocolatey.org/install.ps1'))
        $env:Path += ";$env:ALLUSERSPROFILE\chocolatey\bin"
        Write-Ok "Chocolatey installed"
    } else {
        Write-Ok "Chocolatey already installed"
    }
}

function Install-SystemDeps {
    if ($SkipSystemDeps) { Write-Log "Skipping system dependencies"; return }
    
    Write-Log "Installing system dependencies via Chocolatey..."
    $packages = @("git", "python@3.11", "make")
    
    if (-not (Get-Command python -ea SilentlyContinue)) { $packages += "python@3.11" }
    if ($WithVision) { $packages += "tesseract" }
    if ($WithVoice) { $packages += "portaudio" }  # For PyAudio
    
    foreach ($pkg in $packages) {
        Write-Log "Installing $pkg..."
        choco install $pkg -y --no-progress
    }
    Write-Ok "System dependencies installed"
}

function Refresh-Environment {
    $env:Path = [System.Environment]::GetEnvironmentVariable("Path","Machine") + ";" + [System.Environment]::GetEnvironmentVariable("Path","User")
}

function Clone-Repo {
    $repoUrl = "https://github.com/skullbrands/Elara.git"
    Write-Log "Cloning ELARA to $InstallDir..."
    
    if (Test-Path "$InstallDir\.git") {
        Write-Log "Repository exists, updating..."
        Set-Location $InstallDir
        git fetch origin
        git reset --hard "origin/$Branch"
    } else {
        New-Item -ItemType Directory -Force -Path (Split-Path $InstallDir -Parent) | Out-Null
        git clone --depth=1 --branch $Branch $repoUrl $InstallDir
    }
    Write-Ok "Repository ready"
}

function Create-Venv {
    Write-Log "Creating virtual environment..."
    python -m venv "$InstallDir\.venv"
    & "$InstallDir\.venv\Scripts\Activate.ps1"
    python -m pip install --upgrade pip setuptools wheel -q
    Write-Ok "Virtual environment created"
}

function Install-ELARA {
    Write-Log "Installing ELARA in development mode..."
    & "$InstallDir\.venv\Scripts\Activate.ps1"
    pip install -e $InstallDir -q
    Write-Ok "ELARA installed"
}

function Install-OptionalComponents {
    & "$InstallDir\.venv\Scripts\Activate.ps1"
    
    if ($WithVision) {
        Write-Log "Installing Tesseract OCR support..."
        pip install pytesseract -q
        Write-Ok "Tesseract support installed"
    }
    
    if ($WithVoice) {
        Write-Log "Downloading Piper TTS voice models..."
        $modelDir = "$env:LOCALAPPDATA\elara\models\piper"
        New-Item -ItemType Directory -Force -Path $modelDir | Out-Null
        $baseUrl = "https://github.com/rhasspy/piper/releases/download/v1.2.0"
        foreach ($model in @("en_US-lessac-medium.onnx", "en_US-lessac-medium.onnx.json")) {
            $dest = Join-Path $modelDir $model
            if (-not (Test-Path $dest)) {
                Write-Log "Downloading $model..."
                Invoke-WebRequest -Uri "$baseUrl/$model" -OutFile $dest -UseBasicParsing
            }
        }
        Write-Ok "Piper models downloaded to $modelDir"
    }
}

function Verify-Installation {
    Write-Log "Verifying installation..."
    & "$InstallDir\.venv\Scripts\Activate.ps1"
    
    $checks = @(
        @{ cmd = "elara --help"; desc = "ELARA CLI" },
        @{ cmd = "elara status"; desc = "Status command" },
        @{ cmd = 'python -c "import elara; print(\"Import OK\")"'; desc = "Python import" }
    )
    
    foreach ($c in $checks) {
        Write-Log "Testing: $($c.desc)..."
        try {
            Invoke-Expression $c.cmd | Out-Null
            Write-Ok "$($c.desc): PASS"
        } catch {
            Write-Warn "$($c.desc): FAIL (may need shell restart)"
        }
    }
}

function Setup-ShellIntegration {
    if ($SkipShellRc) { return }
    
    Write-Log "Setting up shell integration..."
    New-Item -ItemType Directory -Force -Path $BinDir | Out-Null
    
    # Create wrapper batch file
    $batContent = @"
@echo off
call "$InstallDir\.venv\Scripts\activate.bat"
elara %*
"@
    Set-Content -Path "$BinDir\elara.bat" -Value $batContent -Encoding ASCII
    
    # Create wrapper for PowerShell
    $psContent = @"
& "$InstallDir\.venv\Scripts\Activate.ps1"
elara \$args
"@
    Set-Content -Path "$BinDir\elara.ps1" -Value $psContent -Encoding UTF8
    
    # Add to PATH via PowerShell profile
    $profilePath = $PROFILE.CurrentUserAllHosts
    if (Test-Path $profilePath) {
        $content = Get-Content $profilePath -Raw
        if ($content -notmatch [regex]::Escape($BinDir)) {
            if (Confirm "Add $BinDir to PATH in PowerShell profile?") {
                "`n`$env:Path += ';$BinDir'" | Add-Content $profilePath
                Write-Ok "Added to PATH in $profilePath (restart PowerShell)"
            }
        } else {
            Write-Ok "PATH already configured in profile"
        }
    } else {
        Write-Warn "PowerShell profile not found at $profilePath"
        Write-Warn "Add $BinDir to your PATH manually or run: New-Item -Path `$PROFILE -Type File -Force"
    }
}

function Print-Summary {
    Write-Host ""
    Write-Host ("=" * 60) -ForegroundColor Green
    Write-Host "  ELARA Installation Complete!" -ForegroundColor Green -BackgroundColor Black
    Write-Host ("=" * 60) -ForegroundColor Green
    Write-Host ""
    Write-Host "Install Location:  $InstallDir" -ForegroundColor White
    Write-Host "Binary Directory:  $BinDir" -ForegroundColor White
    Write-Host "Data Directory:    $env:LOCALAPPDATA\elara" -ForegroundColor White
    Write-Host "Logs:              $env:LOCALAPPDATA\elara\logs\" -ForegroundColor White
    Write-Host ""
    Write-Host "Next Steps:" -ForegroundColor Yellow
    Write-Host "  1. Restart PowerShell or run: . `$PROFILE" -ForegroundColor Cyan
    Write-Host "  2. Start ELARA:    elara start" -ForegroundColor Cyan
    Write-Host "  3. Check status:   elara status" -ForegroundColor Cyan
    Write-Host "  4. Stop server:    elara stop" -ForegroundColor Cyan
    Write-Host ""
    Write-Host "Optional:" -ForegroundColor Yellow
    Write-Host "  • Voice models:    $([string]::Format('{0}', $(if ($WithVoice) { "Installed" } else { "Run with -WithVoice" })))" -ForegroundColor Cyan
    Write-Host "  • Vision (OCR):    $([string]::Format('{0}', $(if ($WithVision) { "Installed" } else { "Run with -WithVision" })))" -ForegroundColor Cyan
    Write-Host "  • WebSocket:       cd ~/HermesCockpit; python -m hermes serve" -ForegroundColor Cyan
    Write-Host ""
    Write-Host "Update:         elara self-update (or re-run installer)" -ForegroundColor Gray
    Write-Host "Uninstall:      irm .../install.ps1 | iex -Uninstall" -ForegroundColor Gray
    Write-Host ""
    Write-Host "Documentation:  https://github.com/skullbrands/Elara/blob/$Branch/docs/installation.md" -ForegroundColor Gray
    Write-Host ""
}

function Uninstall-ELARA {
    Write-Log "Uninstalling ELARA..."
    
    # Stop server
    $pidFile = "$env:LOCALAPPDATA\elara\server.pid"
    if (Test-Path $pidFile) {
        $pid = Get-Content $pidFile
        if ($pid -and (Get-Process -Id $pid -ea SilentlyContinue)) {
            Stop-Process -Id $pid -Force
            Write-Log "Stopped ELARA server (PID: $pid)"
        }
    }
    
    # Remove directories
    Remove-Item -Recurse -Force $InstallDir -ea SilentlyContinue
    Remove-Item -Force "$BinDir\elara.bat" -ea SilentlyContinue
    Remove-Item -Force "$BinDir\elara.ps1" -ea SilentlyContinue
    Remove-Item -Recurse -Force "$env:LOCALAPPDATA\elara" -ea SilentlyContinue
    
    # Clean profile
    if (Test-Path $PROFILE.CurrentUserAllHosts) {
        $content = Get-Content $PROFILE.CurrentUserAllHosts
        $content = $content -replace [regex]::Escape("`$env:Path += ';$BinDir'"), ''
        Set-Content $PROFILE.CurrentUserAllHosts -Value $content
    }
    
    Write-Ok "ELARA uninstalled completely"
}

# ============================================================================
# MAIN
# ============================================================================
if ($Help) { Print-Usage; exit 0 }

if (-not $Quiet) { Print-Banner }

if ($Uninstall) {
    if (Confirm "This will completely remove ELARA. Continue?") {
        Uninstall-ELARA
    }
    exit 0
}

Write-Log "Installing ELARA ($Branch) to $InstallDir"
if (-not $Yes) { if (-not (Confirm "Proceed with installation?")) { exit 0 } }

if (-not (Check-Admin)) {
    Write-Warn "Not running as Administrator. Chocolatey installs may require elevation."
}

Ensure-Chocolatey
Install-SystemDeps
Refresh-Environment
Clone-Repo
Create-Venv
Install-ELARA
Install-OptionalComponents
Verify-Installation
Setup-ShellIntegration
Print-Summary
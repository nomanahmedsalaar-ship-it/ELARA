<# 
.SYNOPSIS
    One-click ELARA installation for Windows
.DESCRIPTION
    Installs Python, Git, VS Build Tools, clones ELARA, sets up venv, installs dependencies,
    and verifies the installation. Run as Administrator for best results.
.NOTES
    Requires: Windows 10/11, internet connection
    Run: PowerShell -ExecutionPolicy Bypass -File install_elara.ps1
#>

param(
    [string]$InstallDir = "$env:USERPROFILE\ELARA",
    [string]$PythonVersion = "3.11",
    [switch]$SkipBuildTools,
    [switch]$SkipTesseract,
    [switch]$SkipPiperModels
)

$ErrorActionPreference = "Stop"

function Write-Log {
    param([string]$Message, [string]$Level = "INFO")
    $timestamp = Get-Date -Format "HH:mm:ss"
    $color = switch ($Level) {
        "ERROR" { "Red" }
        "WARN"  { "Yellow" }
        "OK"    { "Green" }
        default { "Cyan" }
    }
    Write-Host "[$timestamp] $Message" -ForegroundColor $color
}

function Check-Admin {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = [Security.Principal.WindowsPrincipal]::new($identity)
    return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Ensure-Chocolatey {
    if (-not (Get-Command choco -ea SilentlyContinue)) {
        Write-Log "Installing Chocolatey..." "INFO"
        Set-ExecutionPolicy Bypass -Scope Process -Force
        [System.Net.ServicePointManager]::SecurityProtocol = [System.Net.ServicePointManager]::SecurityProtocol -bor 3072
        iex ((New-Object System.Net.WebClient).DownloadString('https://community.chocolatey.org/install.ps1'))
        $env:Path += ";$env:ALLUSERSPROFILE\chocolatey\bin"
        Write-Log "Chocolatey installed" "OK"
    } else {
        Write-Log "Chocolatey already installed" "OK"
    }
}

function Install-Prerequisites {
    Write-Log "Installing prerequisites via Chocolatey..."
    
    $packages = @(
        "git",
        "python@$PythonVersion",
        "make"
    )
    
    if (-not $SkipBuildTools) {
        $packages += "visualstudio2022buildtools"
    }
    
    if (-not $SkipTesseract) {
        $packages += "tesseract"
    }
    
    foreach ($pkg in $packages) {
        Write-Log "Installing $pkg..."
        choco install $pkg -y --no-progress
    }
    
    Write-Log "Prerequisites installed" "OK"
}

function Refresh-Environment {
    $env:Path = [System.Environment]::GetEnvironmentVariable("Path","Machine") + ";" + [System.Environment]::GetEnvironmentVariable("Path","User")
    Write-Log "Environment refreshed"
}

function Clone-ELARA {
    if (Test-Path $InstallDir) {
        Write-Log "Directory $InstallDir exists, pulling latest..." "WARN"
        Set-Location $InstallDir
        git pull
    } else {
        Write-Log "Cloning ELARA to $InstallDir..."
        git clone https://github.com/skullbrands/ELARA.git $InstallDir
        Set-Location $InstallDir
    }
    Write-Log "Repository ready" "OK"
}

function Setup-Venv {
    Write-Log "Creating virtual environment..."
    python -m venv .venv
    .venv\Scripts\activate
    python -m pip install --upgrade pip setuptools wheel
    Write-Log "Virtual environment ready" "OK"
}

function Install-ELARA {
    Write-Log "Installing ELARA in development mode..."
    .venv\Scripts\activate
    pip install -e .
    Write-Log "ELARA installed" "OK"
}

function Install-TesseractModels {
    if ($SkipTesseract) { return }
    Write-Log "Tesseract OCR already installed via Chocolatey (includes language data)"
}

function Install-PiperModels {
    if ($SkipPiperModels) { return }
    
    Write-Log "Downloading Piper TTS voice models..."
    $modelDir = "$env:LOCALAPPDATA\elara\models\piper"
    New-Item -ItemType Directory -Force -Path $modelDir | Out-Null
    
    $voices = @(
        @{ name="en_US-lessac-medium"; url="https://github.com/rhasspy/piper/releases/download/v1.2.0/en_US-lessac-medium.onnx" },
        @{ name="en_US-lessac-medium.json"; url="https://github.com/rhasspy/piper/releases/download/v1.2.0/en_US-lessac-medium.onnx.json" }
    )
    
    foreach ($v in $voices) {
        $dest = Join-Path $modelDir $v.name
        if (-not (Test-Path $dest)) {
            Write-Log "Downloading $($v.name)..."
            Invoke-WebRequest -Uri $v.url -OutFile $dest -UseBasicParsing
        }
    }
    Write-Log "Piper models downloaded to $modelDir" "OK"
}

function Verify-Installation {
    Write-Log "Verifying installation..."
    .venv\Scripts\activate
    
    $checks = @(
        @{ cmd = "elara --help"; desc = "ELARA CLI" },
        @{ cmd = "elara status"; desc = "Status command" },
        @{ cmd = 'python -c "import elara; print(\"Import OK\")"'; desc = "Python import" }
    )
    
    foreach ($c in $checks) {
        Write-Log "Testing: $($c.desc)..."
        try {
            $result = Invoke-Expression $c.cmd
            Write-Log "$($c.desc): OK" "OK"
        } catch {
            Write-Log "$($c.desc): FAILED - $_" "ERROR"
        }
    }
}

function Create-StartScript {
    $script = @"
@echo off
cd /d "$InstallDir"
call .venv\Scripts\activate.bat
elara start
pause
"@
    $path = Join-Path $InstallDir "start_elara.bat"
    Set-Content -Path $path -Value $script -Encoding ASCII
    Write-Log "Created start_elara.bat"
}

function Create-Service {
    if (-not (Check-Admin)) {
        Write-Log "Skipping service creation (requires Admin). Run as Admin to enable auto-start." "WARN"
        return
    }
    
    Write-Log "Creating Windows service for auto-start..."
    $svcName = "ELARA"
    $exe = "$InstallDir\.venv\Scripts\python.exe"
    $args = "-m elara.pc_server"
    
    # Using NSSM (Non-Sucking Service Manager)
    if (Get-Command nssm -ea SilentlyContinue) {
        nssm install $svcName $exe $args
        nssm set $svcName Description "ELARA AI Assistant Server"
        nssm set $svcName AppDirectory $InstallDir
        nssm set $svcName Start SERVICE_AUTO_START
        Write-Log "Service $svcName installed. Start with: net start $svcName" "OK"
    } else {
        Write-Log "NSSM not found. Install with: choco install nssm" "WARN"
    }
}

# ===== MAIN =====
Write-Log "========================================="
Write-Log "  ELARA Windows Installation Script"
Write-Log "========================================="

if (-not (Check-Admin)) {
    Write-Log "Not running as Administrator. Some features (service, PATH) may need manual setup." "WARN"
}

# Check Chocolatey
Ensure-Chocolatey

# Install prerequisites
Install-Prerequisites

# Refresh environment to pick up new PATH
Refresh-Environment

# Clone and setup
Clone-ELARA
Setup-Venv
Install-ELARA

# Optional components
Install-TesseractModels
Install-PiperModels

# Verify
Verify-Installation

# Create helper scripts
Create-StartScript

# Offer service creation
if (Check-Admin) {
    Create-Service
}

Write-Log "========================================="
Write-Log "  INSTALLATION COMPLETE"
Write-Log "========================================="
Write-Log ""
Write-Log "To start ELARA:"
Write-Log "  cd $InstallDir"
Write-Log "  .venv\Scripts\activate"
Write-Log "  elara start"
Write-Log ""
Write-Log "Or double-click: start_elara.bat"
Write-Log ""
Write-Log "WebSocket server (Hermes): ws://localhost:8642"
Write-Log "Run: python -m hermes serve (from HermesCockpit)"
Write-Log ""
Write-Log "Logs: $env:LOCALAPPDATA\elara\logs\"
Write-Log "PID:  $env:LOCALAPPDATA\elara\server.pid"
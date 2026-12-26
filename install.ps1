<#
.SYNOPSIS
    ELARA installer for Windows.
.DESCRIPTION
    Installs ELARA from the official GitHub repository into a local Python virtual environment.
.PARAMETER Yes
    Run without confirmation.
.PARAMETER InstallDir
    Installation directory.
.PARAMETER BinDir
    Directory for the ELARA launcher.
.PARAMETER Uninstall
    Remove the ELARA application installation.
.PARAMETER SkipSystemDeps
    Do not attempt to install system dependencies.
#>
[CmdletBinding()]
param(
    [switch]$Yes,
    [string]$InstallDir = $(if ($env:LOCALAPPDATA) { Join-Path $env:LOCALAPPDATA "Programs\ELARA\app" } else { Join-Path $HOME "AppData/Local/Programs/ELARA/app" }),
    [string]$BinDir = $(if ($env:LOCALAPPDATA) { Join-Path $env:LOCALAPPDATA "Programs\ELARA\bin" } else { Join-Path $HOME "AppData/Local/Programs/ELARA/bin" }),
    [switch]$Uninstall,
    [switch]$SkipSystemDeps,
    [string]$Branch = "main",
    [switch]$WithVoice,
    [switch]$WithVision,
    [switch]$Help
)
$ErrorActionPreference = "Stop"
$Owner = "nomanahmedsalaar-ship-it"
$Repo = "ELARA"

function Refresh-ProcessPath {
    $machinePath = [Environment]::GetEnvironmentVariable("Path", "Machine")
    $userPath = [Environment]::GetEnvironmentVariable("Path", "User")

    # WinGet can finish installing tools before the current PowerShell process
    # receives their PATH entries. Add the standard per-machine and per-user
    # install locations explicitly so users do not need to reopen the terminal.
    $knownToolPaths = @(
        (Join-Path $env:ProgramFiles "Git\\cmd"),
        (Join-Path $env:ProgramFiles "Git\\bin"),
        (Join-Path $env:LOCALAPPDATA "Programs\\Git\\cmd"),
        ((Get-ChildItem (Join-Path $env:LOCALAPPDATA "Programs\\Python") -Directory -Filter "Python3*" -ErrorAction SilentlyContinue | ForEach-Object { $_.FullName; Join-Path $_.FullName "Scripts" })),
        ((Get-ChildItem $env:ProgramFiles -Directory -Filter "Python3*" -ErrorAction SilentlyContinue | ForEach-Object { $_.FullName; Join-Path $_.FullName "Scripts" }))
    ) | Where-Object { $_ -and (Test-Path $_) }

    $pathEntries = @($knownToolPaths) + @($machinePath -split ";") + @($userPath -split ";")
    $uniqueEntries = @($pathEntries | Where-Object { $_ } | Select-Object -Unique)
    $env:Path = $uniqueEntries -join ";"
}

function Ensure-OllamaLocalBrain {
    param([string]$Model = "qwen2.5:1.5b")

    $ollama = Get-Command ollama -ErrorAction SilentlyContinue
    if (-not $ollama) {
        if ($SkipSystemDeps) {
            throw "Ollama is required for ELARA's local brain. Install Ollama manually, then rerun the installer."
        }
        $winget = Get-Command winget -ErrorAction SilentlyContinue
        if (-not $winget) { throw "Ollama is required but winget is unavailable. Install Ollama from https://ollama.com/download, then rerun." }
        Write-Host "Installing Ollama (ELARA local brain runtime)..."
        & $winget.Source install --id Ollama.Ollama --exact --silent --accept-package-agreements --accept-source-agreements
        if ($LASTEXITCODE -ne 0) { throw "Ollama installation failed. Install it from https://ollama.com/download and rerun." }
        Refresh-ProcessPath
        $ollama = Get-Command ollama -ErrorAction SilentlyContinue
        if (-not $ollama) { throw "Ollama was installed but is not on PATH. Restart PowerShell and rerun the installer." }
    }

    $ready = $false
    try { Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/tags" -TimeoutSec 3 | Out-Null; $ready = $true } catch {}
    if (-not $ready) {
        Start-Process -FilePath $ollama.Source -ArgumentList "serve" -WindowStyle Hidden
        for ($i = 0; $i -lt 30; $i++) {
            Start-Sleep -Seconds 2
            try { Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/tags" -TimeoutSec 3 | Out-Null; $ready = $true; break } catch {}
        }
    }
    if (-not $ready) { throw "Ollama did not start. Open Ollama, confirm localhost port 11434 is available, then rerun the installer." }

    Write-Host "Downloading ELARA local model: $Model (this may take several minutes)..."
    & $ollama.Source pull $Model
    if ($LASTEXITCODE -ne 0) { throw "Model download failed. Check internet and disk space, then rerun; Ollama can resume the download." }

    Write-Host "Testing ELARA local brain..."
    $reply = & $ollama.Source run $Model "Reply with exactly: ELARA local brain ready." 2>&1
    $replyText = ($reply -join " ").Trim()
    # Models can paraphrase the requested phrase; a successful non-empty
    # generation is the readiness signal, not exact wording.
    if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($replyText)) {
        throw "Ollama model test failed or returned an empty response. Run 'ollama run $Model' to diagnose, then rerun the ELARA installer."
    }
    Write-Host "ELARA local brain verified: $Model"
}

function Ensure-WindowsDependency {
    param(
        [Parameter(Mandatory = $true)][string]$CommandName,
        [Parameter(Mandatory = $true)][string]$PackageId,
        [Parameter(Mandatory = $true)][string]$DisplayName
    )

    if (Get-Command $CommandName -ErrorAction SilentlyContinue) { return }
    if ($SkipSystemDeps) {
        throw "$DisplayName is required but missing. Install it manually or rerun without -SkipSystemDeps."
    }

    $winget = Get-Command winget -ErrorAction SilentlyContinue
    if (-not $winget) {
        throw "$DisplayName is required but missing, and winget is unavailable. Install $DisplayName manually, then rerun install.ps1."
    }

    Write-Host "Installing missing dependency: $DisplayName"
    & $winget.Source install --id $PackageId --exact --silent --accept-package-agreements --accept-source-agreements
    if ($LASTEXITCODE -ne 0) {
        throw "winget could not install $DisplayName (exit code $LASTEXITCODE). Install it manually and rerun."
    }

    Refresh-ProcessPath
    if (-not (Get-Command $CommandName -ErrorAction SilentlyContinue)) {
        throw "$DisplayName was installed, but $CommandName is not available in this terminal yet. Open a new PowerShell window and rerun install.ps1."
    }
}

if ($Help) { Get-Help $MyInvocation.MyCommand.Path -Detailed; exit 0 }
if ($Uninstall) {
    # Never recursively remove an installation directory that also contains
    # ELARA's persistent data root. Older Windows installs used the same path
    # for both, so uninstall must fail closed until data has been migrated.
    $installRoot = [IO.Path]::GetFullPath($InstallDir).TrimEnd("\")
    $dataRootValue = $env:ELARA_DATA_DIR
    if (-not $dataRootValue) {
        $dataRootValue = if ($env:LOCALAPPDATA) {
            Join-Path $env:LOCALAPPDATA "ELARA"
        } elseif ($env:APPDATA) {
            Join-Path $env:APPDATA "ELARA"
        } else {
            Join-Path $HOME "AppData\Local\ELARA"
        }
    }
    $dataRoot = [IO.Path]::GetFullPath($dataRootValue).TrimEnd("\")
    $dataIsInsideInstall = $dataRoot.Equals($installRoot, [StringComparison]::OrdinalIgnoreCase) -or
        $dataRoot.StartsWith($installRoot + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)
    if ($dataIsInsideInstall) {
        throw "Uninstall stopped to protect ELARA data at '$dataRoot'. The install and data directories overlap; back up and migrate data before removing this installation."
    }
    if (-not $Yes) {
        $answer = Read-Host "Remove ELARA from $InstallDir? [y/N]"
        if ($answer -notmatch '^[Yy]$') { exit 0 }
    }
    if (Test-Path $InstallDir) { Remove-Item -Recurse -Force $InstallDir }
    $launcher = Join-Path $BinDir "elara.cmd"
    if (Test-Path $launcher) { Remove-Item -Force $launcher }
    $userPath = [Environment]::GetEnvironmentVariable("Path", "User")
    if ($userPath) {
        $cleanPath = ($userPath -split ";" | Where-Object { $_.TrimEnd("\") -ine $BinDir.TrimEnd("\") }) -join ";"
        [Environment]::SetEnvironmentVariable("Path", $cleanPath, "User")
    }
    Write-Host "ELARA application removed. Data outside the install directory was preserved."
    exit 0
}
Ensure-WindowsDependency -CommandName "git" -PackageId "Git.Git" -DisplayName "Git"
$python = Get-Command python -ErrorAction SilentlyContinue
$pythonIsSupported = $false
if ($python) {
    & $python.Source -c "import sys; raise SystemExit(0 if (3, 12, 3) <= sys.version_info < (4, 0) else 1)" 2>$null
    $pythonIsSupported = ($LASTEXITCODE -eq 0)
}
if (-not $pythonIsSupported) {
    if ($SkipSystemDeps) { throw "Python >= 3.12.3 is required. Install it manually or rerun without -SkipSystemDeps." }
    $winget = Get-Command winget -ErrorAction SilentlyContinue
    if (-not $winget) { throw "Python >= 3.12.3 is required. Install it from https://www.python.org/downloads/." }
    Write-Host "Installing Python 3.12 (minimum supported version: 3.12.3)"
    & $winget.Source install --id Python.Python.3.12 --exact --silent --accept-package-agreements --accept-source-agreements
    if ($LASTEXITCODE -ne 0) { throw "winget could not install Python 3.12. Install Python >= 3.12.3 manually." }
    Refresh-ProcessPath
    $python = Get-Command python -ErrorAction SilentlyContinue
    if (-not $python) { throw "Python was installed but is not available in PATH. Open a new PowerShell window and rerun." }
    & $python.Source -c "import sys; raise SystemExit(0 if (3, 12, 3) <= sys.version_info < (4, 0) else 1)" 2>$null
    if ($LASTEXITCODE -ne 0) { throw "Python >= 3.12.3 is required; the selected Python is still too old." }
}
if (-not $Yes) {
    $answer = Read-Host "Install ELARA into $InstallDir? [y/N]"
    if ($answer -notmatch '^[Yy]$') { exit 0 }
}
if (Test-Path $InstallDir) {
    throw "An installation path already exists at $InstallDir. In-place updates are disabled until transactional backup, verification, and rollback are available. No existing files were changed. Use a new empty install directory for a separate installation."
}
New-Item -ItemType Directory -Force -Path (Split-Path $InstallDir) | Out-Null
git clone --depth 1 --branch $Branch "https://github.com/$Owner/$Repo.git" $InstallDir
if ($LASTEXITCODE -ne 0) { throw "Git clone failed." }
$venvPython = Join-Path $InstallDir ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPython)) {
    & $python.Source -m venv (Join-Path $InstallDir ".venv")
    if ($LASTEXITCODE -ne 0) { throw "Virtual environment creation failed." }
}
& $venvPython -m pip install --upgrade pip setuptools wheel
if ($LASTEXITCODE -ne 0) { throw "pip upgrade failed." }
$packageSpec = $InstallDir
if ($WithVoice) {
    $packageSpec = "$($InstallDir)[voice]"
}
& $venvPython -m pip install -e $packageSpec
if ($LASTEXITCODE -ne 0) { throw "ELARA installation failed." }

if ($WithVoice) {
    & $venvPython -m pip install "piper-tts<2"
    if ($LASTEXITCODE -ne 0) { throw "Piper TTS runtime installation failed." }
    & $venvPython -c "import piper"
    if ($LASTEXITCODE -ne 0) { throw "Piper TTS import verification failed." }

    $modelDir = Join-Path $HOME ".elara\models\piper"
    New-Item -ItemType Directory -Force -Path $modelDir | Out-Null
    $modelBase = "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium"
    foreach ($model in @("en_US-lessac-medium.onnx", "en_US-lessac-medium.onnx.json")) {
        $destination = Join-Path $modelDir $model
        if (-not (Test-Path $destination)) {
            Invoke-WebRequest "$modelBase/$model" -OutFile $destination
        }
    }
}

Ensure-OllamaLocalBrain

if ($WithVision) {
    & $venvPython -m pip install pytesseract
    if ($LASTEXITCODE -ne 0) { throw "Python OCR integration installation failed." }
    $tesseract = Get-Command tesseract -ErrorAction SilentlyContinue
    if (-not $tesseract) {
        $defaultTesseract = Join-Path $env:ProgramFiles "Tesseract-OCR\tesseract.exe"
        if (Test-Path $defaultTesseract) {
            $env:Path += ";" + (Split-Path $defaultTesseract)
            $tesseract = Get-Command tesseract -ErrorAction SilentlyContinue
        }
    }
    if (-not $tesseract) {
        Write-Warning "pytesseract is installed, but the Tesseract executable is missing. Install Tesseract and add it to PATH to enable OCR."
    }
}
New-Item -ItemType Directory -Force -Path $BinDir | Out-Null
$launcher = Join-Path $BinDir "elara.cmd"
$elaraExe = Join-Path (Split-Path $venvPython) "elara.exe"
@"
@echo off
"$elaraExe" %*
"@ | Set-Content -Encoding ASCII $launcher
& $venvPython -c "import elara"
if ($LASTEXITCODE -ne 0) { throw "ELARA import verification failed." }
$userPath = [Environment]::GetEnvironmentVariable("Path", "User")
$pathEntries = @()
if ($userPath) { $pathEntries = @($userPath -split ";" | Where-Object { $_ }) }
if (-not ($pathEntries | Where-Object { $_.TrimEnd("\") -ieq $BinDir.TrimEnd("\") })) {
    $pathEntries += $BinDir
    [Environment]::SetEnvironmentVariable("Path", ($pathEntries -join ";"), "User")
}
if (($env:Path -split ";") -notcontains $BinDir) {
    $env:Path = "$BinDir;$env:Path"
}
Write-Host "ELARA installed successfully."
Write-Host "Launcher: $launcher"
Write-Host "The ELARA launcher directory was added to your user PATH. Open a new terminal if needed."

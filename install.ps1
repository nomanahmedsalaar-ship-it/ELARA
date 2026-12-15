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
    [string]$InstallDir = (Join-Path $env:LOCALAPPDATA "ELARA"),
    [string]$BinDir = (Join-Path $env:LOCALAPPDATA "Programs\ELARA\bin"),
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
        (Join-Path $env:LOCALAPPDATA "Programs\\Python\\Python314"),
        (Join-Path $env:LOCALAPPDATA "Programs\\Python\\Python314\\Scripts"),
        (Join-Path $env:ProgramFiles "Python314"),
        (Join-Path $env:ProgramFiles "Python314\\Scripts")
    ) | Where-Object { $_ -and (Test-Path $_) }

    $pathEntries = @($knownToolPaths) + @($machinePath -split ";") + @($userPath -split ";")
    $uniqueEntries = @($pathEntries | Where-Object { $_ } | Select-Object -Unique)
    $env:Path = $uniqueEntries -join ";"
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
    $installRoot = [IO.Path]::GetFullPath($InstallDir).TrimEnd("\\")
    $dataRootValue = $env:ELARA_DATA_DIR
    if (-not $dataRootValue) {
        $dataRootValue = if ($env:LOCALAPPDATA) {
            Join-Path $env:LOCALAPPDATA "ELARA"
        } elseif ($env:APPDATA) {
            Join-Path $env:APPDATA "ELARA"
        } else {
            Join-Path $HOME "AppData\\Local\\ELARA"
        }
    }
    $dataRoot = [IO.Path]::GetFullPath($dataRootValue).TrimEnd("\\")
    $dataIsInsideInstall = $dataRoot.Equals($installRoot, [StringComparison]::OrdinalIgnoreCase) -or
        $dataRoot.StartsWith($installRoot + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)
    if ($dataIsInsideInstall) {
        throw "Uninstall stopped to protect ELARA data at '$dataRoot'. The install and data directories overlap; back up and migrate data before removing this installation."
    }
    if (-not $Yes) {
        $answer = Read-Host "Remove ELARA from $InstallDir? [y/N]"
        if ($answer -notmatch '^[Yy]
Ensure-WindowsDependency -CommandName "git" -PackageId "Git.Git" -DisplayName "Git"
Ensure-WindowsDependency -CommandName "python" -PackageId "Python.Python.3.14" -DisplayName "Python 3.14"
$python = Get-Command python -ErrorAction SilentlyContinue
if (-not $python) { throw "Python 3.14 is required. Install it from https://www.python.org/downloads/ and enable Add to PATH." }
$version = & $python.Source -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')"
if ($version -ne "3.14") { throw "ELARA currently requires Python 3.14; found Python $version." }
if (-not $Yes) {
    $answer = Read-Host "Install ELARA into $InstallDir? [y/N]"
    if ($answer -notmatch '^[Yy]$') { exit 0 }
}
if (Test-Path (Join-Path $InstallDir ".git")) {
    $workingTree = git -C $InstallDir status --porcelain
    if ($LASTEXITCODE -ne 0) { throw "Could not inspect existing installation." }
    if ($workingTree) {
        throw "Install directory has local changes. Back them up or commit/stash them before updating: $InstallDir"
    }
    git -C $InstallDir fetch origin
    if ($LASTEXITCODE -ne 0) { throw "Git fetch failed." }
    git -C $InstallDir checkout $Branch
    if ($LASTEXITCODE -ne 0) { throw "Git checkout failed." }
    git -C $InstallDir merge --ff-only "origin/$Branch"
    if ($LASTEXITCODE -ne 0) { throw "Git update failed." }
} else {
    if (Test-Path $InstallDir) { throw "Install directory exists but is not an ELARA git checkout: $InstallDir" }
    New-Item -ItemType Directory -Force -Path (Split-Path $InstallDir) | Out-Null
    git clone --depth 1 --branch $Branch "https://github.com/$Owner/$Repo.git" $InstallDir
    if ($LASTEXITCODE -ne 0) { throw "Git clone failed." }
}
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
) { exit 0 }
    }
    if (Test-Path $InstallDir) { Remove-Item -Recurse -Force $InstallDir }
    $launcher = Join-Path $BinDir "elara.cmd"
    if (Test-Path $launcher) { Remove-Item -Force $launcher }
    $userPath = [Environment]::GetEnvironmentVariable("Path", "User")
    if ($userPath) {
        $cleanPath = ($userPath -split ";" | Where-Object { $_.TrimEnd("\\") -ine $BinDir.TrimEnd("\\") }) -join ";"
        [Environment]::SetEnvironmentVariable("Path", $cleanPath, "User")
    }
    Write-Host "ELARA application removed. Data outside the install directory was preserved."
    exit 0
}
Ensure-WindowsDependency -CommandName "git" -PackageId "Git.Git" -DisplayName "Git"
Ensure-WindowsDependency -CommandName "python" -PackageId "Python.Python.3.14" -DisplayName "Python 3.14"
$python = Get-Command python -ErrorAction SilentlyContinue
if (-not $python) { throw "Python 3.14 is required. Install it from https://www.python.org/downloads/ and enable Add to PATH." }
$version = & $python.Source -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')"
if ($version -ne "3.14") { throw "ELARA currently requires Python 3.14; found Python $version." }
if (-not $Yes) {
    $answer = Read-Host "Install ELARA into $InstallDir? [y/N]"
    if ($answer -notmatch '^[Yy]$') { exit 0 }
}
if (Test-Path (Join-Path $InstallDir ".git")) {
    $workingTree = git -C $InstallDir status --porcelain
    if ($LASTEXITCODE -ne 0) { throw "Could not inspect existing installation." }
    if ($workingTree) {
        throw "Install directory has local changes. Back them up or commit/stash them before updating: $InstallDir"
    }
    git -C $InstallDir fetch origin
    if ($LASTEXITCODE -ne 0) { throw "Git fetch failed." }
    git -C $InstallDir checkout $Branch
    if ($LASTEXITCODE -ne 0) { throw "Git checkout failed." }
    git -C $InstallDir merge --ff-only "origin/$Branch"
    if ($LASTEXITCODE -ne 0) { throw "Git update failed." }
} else {
    if (Test-Path $InstallDir) { throw "Install directory exists but is not an ELARA git checkout: $InstallDir" }
    New-Item -ItemType Directory -Force -Path (Split-Path $InstallDir) | Out-Null
    git clone --depth 1 --branch $Branch "https://github.com/$Owner/$Repo.git" $InstallDir
    if ($LASTEXITCODE -ne 0) { throw "Git clone failed." }
}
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

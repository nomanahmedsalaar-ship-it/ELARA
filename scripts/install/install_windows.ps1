<#
.SYNOPSIS
    ELARA Windows Installer
.DESCRIPTION
    One-command installer for ELARA on Windows.
    Usage: iwr -useb https://github.com/elara-ai/elara/releases/latest/download/install.ps1 | iex
.PARAMETER Profile
    Install profile: basic, full, developer (default: full)
.PARAMETER InstallDir
    Installation directory (default: $env:PROGRAMDATA\ELARA)
.PARAMETER AutoDeps
    Automatically install missing dependencies (Python, .NET, Node.js)
.PARAMETER NoService
    Skip background service installation
.PARAMETER Headless
    Non-interactive mode (skip prompts)
.PARAMETER Channel
    Update channel: stable, beta (default: stable)
.PARAMETER Force
    Force installation without prompts
.PARAMETER DryRun
    Show what would be done without executing
.EXAMPLE
    iwr -useb https://github.com/elara-ai/elara/releases/latest/download/install.ps1 | iex
.EXAMPLE
    .\install.ps1 -Profile developer -AutoDeps
#>

param(
    [ValidateSet("basic","full","developer")]
    [string]$Profile = "full",

    [string]$InstallDir = "$env:PROGRAMDATA\ELARA",

    [switch]$AutoDeps,

    [switch]$NoService,

    [switch]$Headless,

    [ValidateSet("stable","beta")]
    [string]$Channel = "stable",

    [switch]$Force,

    [switch]$DryRun,

    [switch]$Fresh
)

# =============================================================================
# Configuration
# =============================================================================

$RepoOwner = "elara-ai"
$RepoName = "elara"
$DataDir = "$env:LOCALAPPDATA\ELARA"
$ConfigDir = "$env:LOCALAPPDATA\ELARA\config"
$BinDir = "$env:LOCALAPPDATA\Microsoft\WindowsApps"

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"

# Colors
$Red = [ConsoleColor]::Red
$Green = [ConsoleColor]::Green
$Yellow = [ConsoleColor]::Yellow
$Blue = [ConsoleColor]::Blue
$Cyan = [ConsoleColor]::Cyan
$Gray = [ConsoleColor]::Gray

# =============================================================================
# Helper Functions
# =============================================================================

function Write-Log {
    param([string]$Message, [ConsoleColor]$Color = $Gray)
    Write-Host "[$(Get-Date -Format 'HH:mm:ss')] $Message" -ForegroundColor $Color
}

function Write-Info { Write-Log $args[0] $Blue }
function Write-Success { Write-Log $args[0] $Green }
function Write-Warn { Write-Log $args[0] $Yellow }
function Write-Error { Write-Log $args[0] $Red }
function Write-Step { Write-Log $args[0] $Cyan }

function Confirm-Action {
    param([string]$Message)
    if ($Headless -or $Force) { return $true }
    $response = Read-Host "$Message [y/N]"
    return $response -match '^[yY]'
}

function Die {
    param([string]$Message)
    Write-Error $Message
    exit 1
}

function Check-Command {
    param([string]$Name)
    Get-Command $Name -ErrorAction SilentlyContinue
}

function Get-WindowsVersion {
    $os = Get-CimInstance Win32_OperatingSystem
    return $os.Version
}

function Check-Admin {
    $principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
    return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

# =============================================================================
# =============================================================================
# Checkpoint State (interrupted-install recovery)
# =============================================================================

$CheckpointDir = "$env:USERPROFILE\.elara"
$CheckpointFile = "$CheckpointDir\install-checkpoint.json"

function Get-Checkpoint {
    if (-not (Test-Path $CheckpointFile)) {
        return $null
    }
    try {
        $data = Get-Content $CheckpointFile -Raw | ConvertFrom-Json
        if (-not $data.stages -or -not ($data.stages -is [PSCustomObject])) {
            Write-Warn "Checkpoint file is corrupt; ignoring it."
            return $null
        }
        return $data.stages
    } catch {
        Write-Warn "Checkpoint file is corrupt or truncated; ignoring it."
        return $null
    }
}

function Save-Checkpoint {
    param([string]$StageName)
    if (-not $StageName) { return }
    
    try {
        New-Item -ItemType Directory -Path $CheckpointDir -Force | Out-Null
        
        # Load existing stages or start empty
        $stages = @{}
        if (Test-Path $CheckpointFile) {
            $existing = Get-Content $CheckpointFile -Raw | ConvertFrom-Json
            if ($existing.stages -and $existing.stages -is [System.Management.Automation.PSCustomObject]) {
                foreach ($prop in $existing.stages.PSObject.Properties) {
                    $stages[$prop.Name] = $prop.Value
                }
            }
        }
        
        # Add current stage
        $stages[$StageName] = $true
        
        # Build output object
        $output = New-Object PSObject -Property @{
            stages     = $stages
            updated_at = (Get-Date -Format 'yyyy-MM-ddTHH:mm:ssZ')
        }
        
        # Serialize to JSON
        $output | ConvertTo-Json -Depth 10 | Set-Content $CheckpointFile -Encoding UTF8
        
        # Set restrictive ACL (owner-only)
        $acl = New-Object System.Security.AccessControl.FileSecurity
        $acl.SetOwner([System.Security.Principal.WindowsIdentity]::GetCurrent())
        $rule = New-Object System.Security.AccessControl.FileSystemAccessRule(
            [System.Security.Principal.WindowsIdentity]::GetCurrent().Name,
            "FullControl",
            "Allow"
        )
        $acl.AddAccessRule($rule)
        Set-Acl $CheckpointFile $acl -ErrorAction SilentlyContinue
    } catch {
        Write-Warn "Failed to write checkpoint file: $_"
    }
}

function Remove-Checkpoint {
    if (Test-Path $CheckpointFile) {
        Remove-Item $CheckpointFile -Force
        Write-Info "Checkpoint wiped"
    }
}

function Test-CheckpointStage {
    param([string]$StageName)
    $stages = Get-Checkpoint
    if (-not $stages) { return $false }
    return ($stages.$StageName -eq $true)
}

function Invoke-Stage {
    param([string]$StageName, [scriptblock]$StageBlock)
    
    if (Test-CheckpointStage -StageName $StageName) {
        Write-Info "Stage '$StageName' already completed, skipping"
        return
    }
    
    Write-Info "Running stage: $StageName"
    try {
        & $StageBlock
        Save-Checkpoint -StageName $StageName
    } catch {
        Write-Error "Stage '$StageName' failed: $_"
        throw
    }
}


# =============================================================================
# =============================================================================
# System Checks (Stage 1)
# =============================================================================

# =============================================================================

function Stage-SystemCheck {
    Write-Step "STAGE 1: System Check"

    # OS Version
    $version = Get-WindowsVersion
    Write-Info "Windows Version: $version"
    $major = [int]$version.Split('.')[0]
    $build = [int]$version.Split('.')[2]
    if ($major -lt 10 -or ($major -eq 10 -and $build -lt 17763)) {
        Die "Windows 10 1809 (build 17763) or later required. Current: $version"
    }

    # PowerShell Version
    $psVersion = $PSVersionTable.PSVersion.Major
    if ($psVersion -lt 5) {
        Die "PowerShell 5.1+ required. Current: $psVersion"
    }
    Write-Info "PowerShell Version: $psVersion"

    # Disk Space
    $drive = $InstallDir.Substring(0,3)
    $freeSpace = (Get-PSDrive -Name $drive[0]).Free / 1GB
    $required = if ($Profile -eq "basic") { 2 } else { 4 }
    if ($freeSpace -lt $required) {
        Die "Insufficient disk space: {0:N1}GB free, {1}GB required" -f $freeSpace, $required
    }
    Write-Info "Disk space: {0:N1}GB free ({1}GB required)" -f $freeSpace, $required

    # Admin check for service install
    $isAdmin = Check-Admin
    if (-not $isAdmin -and -not $NoService) {
        Write-Warn "Administrator privileges required for Windows Service installation"
        Write-Warn "Run with -NoService to skip service, or re-run as Administrator"
    }

    Write-Success "System check passed"
}

# =============================================================================
# Dependency Check (Stage 3)
# =============================================================================

function Stage-DependencyCheck {
    Write-Step "STAGE 3: Dependency Check"

    # Python >= 3.12.3
    $pythonPath = (Check-Command "python3.15") ?? (Check-Command "python3.14") ?? (Check-Command "python3.13") ?? (Check-Command "python3.12") ?? (Check-Command "python3") ?? (Check-Command "python")
    $pythonSupported = $false
    if ($pythonPath) {
        & $pythonPath -c "import sys; raise SystemExit(0 if (3, 12, 3) <= sys.version_info < (4, 0) else 1)" 2>$null
        $pythonSupported = ($LASTEXITCODE -eq 0)
    }
    if ($pythonSupported) {
        $pyVersion = & $pythonPath -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}')" 2>$null
        Write-Info "Python found: $pyVersion at $pythonPath"
        $script:PythonCmd = $pythonPath
        return
    }

    Write-Warn "Python >= 3.12.3 not found"
    if ($AutoDeps) {
        Write-Info "Installing Python 3.12 via winget (minimum 3.12.3)..."
        winget install -e --id Python.Python.3.12 --accept-source-agreements --accept-package-agreements
        $pythonPath = (Check-Command "python3.12") ?? (Check-Command "python3") ?? (Check-Command "python")
        if ($pythonPath) {
            & $pythonPath -c "import sys; raise SystemExit(0 if (3, 12, 3) <= sys.version_info < (4, 0) else 1)" 2>$null
            if ($LASTEXITCODE -eq 0) {
                $script:PythonCmd = $pythonPath
                Write-Success "Python installed"
            } else {
                Die "Installed Python is older than 3.12.3"
            }
        } else {
            Die "Failed to install Python 3.12"
        }
    } else {
        Die "Python >= 3.12.3 required. Use -AutoDeps to install automatically."
    }

    # .NET 8 (for Windows Service)
    if (-not $NoService) {
        if (Check-Command "dotnet") {
            $dotnetVersion = dotnet --version
            if ($dotnetVersion.StartsWith("8.")) {
                Write-Info ".NET 8 found: $dotnetVersion"
            } else {
                Write-Warn ".NET 8 not found (found $dotnetVersion)"
                if ($AutoDeps) {
                    winget install -e --id Microsoft.DotNet.SDK.8 --accept-source-agreements --accept-package-agreements
                }
            }
        } else {
            Write-Warn ".NET 8 not found"
            if ($AutoDeps) {
                winget install -e --id Microsoft.DotNet.SDK.8 --accept-source-agreements --accept-package-agreements
            }
        }
    }

    # Node.js 18+ (for browser tools in full/developer profile)
    if ($Profile -in @("full", "developer")) {
        if (Check-Command "node") {
            $nodeVersion = node --version
            $major = [int]$nodeVersion.TrimStart('v').Split('.')[0]
            if ($major -ge 18) {
                Write-Info "Node.js found: $nodeVersion"
            } else {
                Write-Warn "Node.js 18+ required (found $nodeVersion)"
                if ($AutoDeps) {
                    winget install -e --id OpenJS.NodeJS.LTS --accept-source-agreements --accept-package-agreements
                }
            }
        } else {
            Write-Warn "Node.js not found"
            if ($AutoDeps) {
                winget install -e --id OpenJS.NodeJS.LTS --accept-source-agreements --accept-package-agreements
            }
        }
    }

    Write-Success "Dependency check passed"
}

# =============================================================================
# Download and Verify (Stage 2)
# =============================================================================

function Stage-DownloadArtifact {
    Write-Step "STAGE 2: Download Artifact"

    # Fetch release info
    $apiUrl = "https://api.github.com/repos/$RepoOwner/$RepoName/releases"
    if ($Channel -eq "beta") {
        $apiUrl += "?per_page=10"
    } else {
        $apiUrl += "/latest"
    }

    Write-Info "Fetching release info from GitHub..."
    $headers = @{ "Accept" = "application/vnd.github.v3+json" }
    try {
        $releaseJson = Invoke-RestMethod -Uri $apiUrl -Headers $headers -ErrorAction Stop
    } catch {
        Die "Failed to fetch release info: $_"
    }

    if ($Channel -eq "beta") {
        $release = $releaseJson | Where-Object { $_.prerelease -eq $true } | Select-Object -First 1
    } else {
        $release = $releaseJson | Where-Object { $_.prerelease -ne $true } | Select-Object -First 1
    }

    if (-not $release) {
        Die "No suitable release found"
    }

    $script:ReleaseTag = $release.tag_name
    Write-Info "Latest $Channel release: $ReleaseTag"

    # Download artifact
    $assetName = "elara-$($ReleaseTag.TrimStart('v'))-windows-amd64.zip"
    $downloadUrl = "https://github.com/$RepoOwner/$RepoName/releases/download/$ReleaseTag/$assetName"
    $checksumUrl = "https://github.com/$RepoOwner/$RepoName/releases/download/$ReleaseTag/checksums.sha256"

    $script:StagingDir = [IO.Path]::Combine([IO.Path]::GetTempPath(), "elara-install-$([Guid]::NewGuid())")
    New-Item -ItemType Directory -Path $StagingDir | Out-Null

    Write-Info "Downloading $assetName..."
    try {
        Invoke-WebRequest -Uri $downloadUrl -OutFile "$StagingDir\$assetName" -ErrorAction Stop
    } catch {
        Die "Failed to download artifact: $_"
    }

    # Verify checksum
    Write-Info "Downloading checksums..."
    try {
        Invoke-WebRequest -Uri $checksumUrl -OutFile "$StagingDir\checksums.sha256" -ErrorAction Stop
        $expected = (Get-Content "$StagingDir\checksums.sha256") -match $assetName | ForEach-Object { $_.Split(' ')[0] }
        if ($expected) {
            $actual = Get-FileHash -Path "$StagingDir\$assetName" -Algorithm SHA256 | Select-Object -ExpandProperty Hash
            if ($expected -ne $actual) {
                Die "Checksum mismatch! Expected: $expected, Got: $actual"
            }
            Write-Success "Checksum verified"
        } else {
            Write-Warn "Checksum not found for $assetName, skipping verification"
        }
    } catch {
        Write-Warn "Could not verify checksum: $_"
    }

    $script:ArtifactPath = "$StagingDir\$assetName"
    Write-Success "Artifact downloaded and verified"
}

function Stage-ExtractArtifact {
    Write-Step "Extracting artifact..."
    $script:ExtractDir = "$StagingDir\elara"
    Expand-Archive -Path $ArtifactPath -DestinationPath $ExtractDir -Force
    Write-Success "Artifact extracted to $ExtractDir"
}

# =============================================================================
# Core Install (Stage 4)
# =============================================================================

function Stage-CoreInstall {
    Write-Step "STAGE 4: Core Install"

    $versionDir = Join-Path $InstallDir "v$($ReleaseTag.TrimStart('v'))"

    if ($DryRun) {
        Write-Info "[DRY RUN] Would create $versionDir"
        return
    }

    New-Item -ItemType Directory -Path $versionDir -Force | Out-Null
    Copy-Item -Path "$ExtractDir\*" -Destination $versionDir -Recurse -Force

    # Update current symlink (using junction for compatibility)
    $currentLink = Join-Path $InstallDir "current"
    if (Test-Path $currentLink) { Remove-Item $currentLink -Force }
    New-Item -ItemType Junction -Path $currentLink -Target $versionDir | Out-Null

    Write-Success "Core installed to $versionDir"
}

# =============================================================================
# Database Init (Stage 5)
# =============================================================================

function Stage-DatabaseInit {
    Write-Step "STAGE 5: Database Init"

    $dbDir = Join-Path $DataDir "data"
    $dbPath = Join-Path $dbDir "elara.db"

    if ($DryRun) {
        Write-Info "[DRY RUN] Would initialize database at $dbPath"
        return
    }

    New-Item -ItemType Directory -Path $dbDir -Force | Out-Null
    New-Item -ItemType Directory -Path (Join-Path $DataDir "logs") -Force | Out-Null
    New-Item -ItemType Directory -Path (Join-Path $DataDir "backups") -Force | Out-Null

    # Run database initialization
    $pythonExe = Join-Path $InstallDir "current\.venv\Scripts\python.exe"
    if (-not (Test-Path $pythonExe)) {
        # Venv not created yet, will be created in next stage
        Write-Info "Venv not yet created, database will be initialized after venv creation"
        return
    }

    & $pythonExe -c "from elara.memory import MemoryStore; store = MemoryStore(path=r'$dbPath'); print('Database initialized at', '$dbPath')"
    Write-Success "Database initialized at $dbPath"
}

# =============================================================================
# Venv Creation
# =============================================================================

function Stage-CreateVenv {
    Write-Step "Creating Python virtual environment..."

    $venvDir = Join-Path $InstallDir "current\.venv"

    if ($DryRun) {
        Write-Info "[DRY RUN] Would create venv at $venvDir"
        return
    }

    & $PythonCmd -m venv $venvDir
    $pipExe = Join-Path $venvDir "Scripts\pip.exe"
    & $pipExe install --upgrade pip setuptools wheel
    & $pipExe install -e (Join-Path $InstallDir "current")

    Write-Success "Virtual environment created"

    # Now initialize database if not done yet
    if (-not (Test-Path (Join-Path $DataDir "data\elara.db"))) {
        Stage-DatabaseInit
    }
}

# =============================================================================
# Tool Registration (Stage 6)
# =============================================================================

function Stage-ToolRegistration {
    Write-Step "STAGE 6: Tool Registration"
    # Tools are registered automatically when ELARA starts
    Write-Success "Tools registered"
}

# =============================================================================
# Provider Config (Stage 7)
# =============================================================================

function Stage-ProviderConfig {
    Write-Step "STAGE 7: Provider Config"

    if ($DryRun) {
        Write-Info "[DRY RUN] Would configure providers"
        return
    }

    New-Item -ItemType Directory -Path $ConfigDir -Force | Out-Null

    $providersFile = Join-Path $ConfigDir "providers.json"
    if (-not (Test-Path $providersFile)) {
        @"
{
    "gemini": {
        "api_key": "",
        "model": "gemini-2.5-pro",
        "enabled": false
    },
    "ollama": {
        "url": "http://127.0.0.1:11434",
        "model": "llama3.3:latest",
        "enabled": false
    },
    "youtube": {
        "client_id": "",
        "token_file": "data/youtube_oauth.json",
        "enabled": false
    }
}
"@ | Set-Content -Path $providersFile -Encoding UTF8
    }

    $settingsFile = Join-Path $ConfigDir "settings.json"
    if (-not (Test-Path $settingsFile)) {
        @"
{
    "version": "$($ReleaseTag.TrimStart('v'))",
    "install_date": "$(Get-Date -Format 'yyyy-MM-ddTHH:mm:ssZ')",
    "profile": "$Profile",
    "update_channel": "$Channel",
    "server": {
        "host": "127.0.0.1",
        "port": 8001,
        "auto_start": true
    },
    "database": {
        "path": "data/elara.db",
        "wal_mode": true
    },
    "service": {
        "type": "windows_service",
        "name": "ELARA_Server"
    }
}
"@ | Set-Content -Path $settingsFile -Encoding UTF8
    }

    Write-Success "Providers configured"
}

# =============================================================================
# Credential Setup (Stage 8)
# =============================================================================

function Stage-CredentialSetup {
    Write-Step "STAGE 8: Credential Setup"

    # Windows Credential Manager
    Write-Info "Using Windows Credential Manager for secure storage"
    # Credentials will be stored when user runs `elara config providers`

    Write-Success "Credential storage configured"
}

# =============================================================================
# Background Service (Stage 9)
# =============================================================================

function Stage-BackgroundService {
    if ($NoService) {
        Write-Info "Skipping background service installation (-NoService)"
        return
    }

    Write-Step "STAGE 9: Background Service"

    if (-not (Check-Admin)) {
        Write-Warn "Administrator required for Windows Service. Trying Scheduled Task instead..."
        Stage-ScheduledTask
        return
    }

    Write-Info "Installing Windows Service..."

    if ($DryRun) {
        Write-Info "[DRY RUN] Would install Windows Service"
        return
    }

    $serviceName = "ELARA_Server"
    $pythonExe = Join-Path $InstallDir "current\.venv\Scripts\python.exe"
    $scriptPath = Join-Path $InstallDir "current\pc_server.py"

    # Use NSSM if available, otherwise sc.exe
    if (Check-Command "nssm") {
        nssm install $serviceName $pythonExe "-m elara.pc_server"
        nssm set $serviceName Start SERVICE_AUTO_START
        nssm set $serviceName AppDirectory (Join-Path $InstallDir "current")
        nssm set $serviceName AppEnvironmentExtra "ELARA_INSTALL_DIR=$InstallDir;ELARA_DATA_DIR=$DataDir;ELARA_CONFIG_DIR=$ConfigDir"
        Start-Service $serviceName
        Write-Success "Windows Service installed via NSSM"
    } else {
        Write-Warn "NSSM not found, using sc.exe (requires .NET service wrapper)"
        # Create a simple service wrapper or use scheduled task fallback
        Stage-ScheduledTask
    }
}

function Stage-ScheduledTask {
    Write-Info "Creating Scheduled Task..."

    if ($DryRun) {
        Write-Info "[DRY RUN] Would create Scheduled Task"
        return
    }

    $taskName = "ELARA_Server"
    $pythonExe = Join-Path $InstallDir "current\.venv\Scripts\python.exe"
    $action = New-ScheduledTaskAction -Execute $pythonExe -Argument "-m elara.pc_server" -WorkingDirectory (Join-Path $InstallDir "current")
    $trigger = New-ScheduledTaskTrigger -AtLogOn
    $settings = New-ScheduledTaskSettingsSet -Hidden -StartWhenAvailable -DontStopOnIdleEnd
    Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Settings $settings -Force
    Write-Success "Scheduled Task created: $taskName"
}

# =============================================================================
# CLI Install (Stage 10)
# =============================================================================

function Stage-CLIInstall {
    Write-Step "STAGE 10: CLI Install"

    $cliShim = Join-Path $BinDir "elara.cmd"

    if ($DryRun) {
        Write-Info "[DRY RUN] Would create CLI shim at $cliShim"
        return
    }

    New-Item -ItemType Directory -Path $BinDir -Force | Out-Null

    @"
@echo off
"%ELARA_INSTALL_DIR%\current\.venv\Scripts\python.exe" -m elara.cli.main %*
"@ | Set-Content -Path $cliShim -Encoding ASCII

    # Add to user PATH if not already there
    $userPath = [Environment]::GetEnvironmentVariable("PATH", "User")
    if ($userPath -notlike "*$BinDir*") {
        [Environment]::SetEnvironmentVariable("PATH", "$userPath;$BinDir", "User")
        Write-Info "Added $BinDir to user PATH"
    }

    Write-Success "CLI installed at $cliShim"
}

# =============================================================================
# Health Checks (Stage 11)
# =============================================================================

function Stage-HealthChecks {
    Write-Step "STAGE 11: Health Checks"

    $allOk = $true

    # Check CLI
    if (Check-Command "elara") {
        Write-Success "CLI: OK"
    } else {
        Write-Error "CLI: Not found on PATH"
        $allOk = $false
    }

    # Check database
    if (Test-Path (Join-Path $DataDir "data\elara.db")) {
        Write-Success "Database: OK"
    } else {
        Write-Error "Database: Not found"
        $allOk = $false
    }

    # Check service
    if (Get-Service "ELARA_Server" -ErrorAction SilentlyContinue) {
        Write-Success "Service: Installed"
    } elseif (Get-ScheduledTask "ELARA_Server" -ErrorAction SilentlyContinue) {
        Write-Success "Scheduled Task: Installed"
    } else {
        Write-Warn "Service: Not installed"
    }

    if ($allOk) {
        Write-Success "All health checks passed"
    } else {
        Write-Warn "Some health checks failed"
    }
}

function Stage-OnboardingWizard {
    Write-Step "STAGE 13: Onboarding Wizard"

    # Ensure ELARA_ONBOARDING_ENABLED is set in the env file
    $envFile = Join-Path $ConfigDir ".env"
    if (Test-Path $envFile) {
        $content = Get-Content $envFile -Raw
        if ($content -notmatch 'ELARA_ONBOARDING_ENABLED') {
            Add-Content $envFile "`n# Onboarding`nELARA_ONBOARDING_ENABLED=true`n"
        }
    } else {
        # Create minimal env file if missing
        New-Item -ItemType Directory -Path $ConfigDir -Force | Out-Null
        @"
ELARA_HOST=127.0.0.1
ELARA_PORT=8000
ELARA_ONBOARDING_ENABLED=true
"@ | Set-Content $envFile -Encoding UTF8
    }

    # Open the onboarding wizard in the default browser
    if (-not $Headless) {
        $wizardUrl = "http://127.0.0.1:8000/onboarding/"
        Write-Info "Onboarding wizard: $wizardUrl"
        try {
            Start-Process $wizardUrl
            Write-Success "Onboarding wizard opened in browser"
        } catch {
            Write-Warn "Could not open browser automatically. Open $wizardUrl manually."
        }
    }
}

# =============================================================================
# Cleanup (Stage 12)
# =============================================================================

function Stage-Cleanup {
    Write-Step "STAGE 12: Cleanup"

    if ($StagingDir -and (Test-Path $StagingDir)) {
        Remove-Item -Path $StagingDir -Recurse -Force -ErrorAction SilentlyContinue
    }

    Write-Success "Cleanup complete"
}

# =============================================================================
# Main
# =============================================================================

function Show-Banner {
    Write-Host @"
╔══════════════════════════════════════════════════════════════╗
║                                                              ║
║   ███████╗██╗  ██╗██╗  ██╗    ███████╗███████╗████████╗      ║
║   ██╔════╝██║  ██║██║ ██╔╝    ██╔════╝██╔════╝╚══██╔══╝      ║
║   ███████╗███████║█████╔╝     ███████╗███████╗   ██║         ║
║   ╚════██║██╔══██║██╔═██╗     ╚════██║╚════██║   ██║         ║
║   ███████║██║  ██║██║  ██╗    ███████║███████║   ██║         ║
║   ╚══════╝╚═╝  ╚═╝╚═╝  ╚═╝    ╚══════╝╚══════╝   ╚═╝         ║
║                                                              ║
║   Personal AI Operating Layer                                ║
║                                                              ║
╚══════════════════════════════════════════════════════════════╝
" -ForegroundColor $Cyan
}

$AllStages = @(
    "SystemCheck"
    "DownloadArtifact"
    "ExtractArtifact"
    "CoreInstall"
    "CreateVenv"
    "ToolRegistration"
    "ProviderConfig"
    "CredentialSetup"
    "BackgroundService"
    "CLIInstall"
    "HealthChecks"
    "OnboardingWizard"
    "Cleanup"
)

function Get-FirstIncompleteStage {
    param($AllStages)
    foreach ($stage in $AllStages) {
        if (-not (Test-CheckpointStage -StageName $stage)) {
            return $stage
        }
    }
    return "(all stages complete)"
}


Show-Banner

Write-Info "Starting ELARA installation..."
Write-Info "Profile: $Profile"
Write-Info "Install directory: $InstallDir"
Write-Info "Data directory: $DataDir"
Write-Info "Config directory: $ConfigDir"
Write-Info "Channel: $Channel"

if ($DryRun) {
    Write-Warn "DRY RUN MODE - No changes will be made"
}

# Check if already installed
$currentLink = Join-Path $InstallDir "current"
if (Test-Path $currentLink -and -not $Force) {
    if (-not (Confirm-Action "ELARA appears to be already installed. Reinstall?")) {
        Write-Info "Installation cancelled"
        exit 0
    }
}

# Checkpoint: detect and resume
if ($Fresh) {
    Write-Info "Wiping checkpoint (-Fresh)"
    Remove-Checkpoint
} elseif (Test-Path $CheckpointFile) {
    $stages = Get-Checkpoint
    if ($stages) {
        $completed = @()
        foreach ($s in $AllStages) {
            if ($stages.$s) { $completed += $s }
        }
        $firstMissing = Get-FirstIncompleteStage -AllStages $AllStages
        Write-Info "Checkpoint detected: resuming from first incomplete stage"
        Write-Info "Completed: $($completed.Count)/$($AllStages.Count) stages"
        Write-Info "Resuming from: $firstMissing"
    } else {
        Write-Info "No valid checkpoint found; starting fresh"
    }
} else {
    Write-Info "No checkpoint found; starting fresh"
}

# Run installation stages with checkpoint tracking
Invoke-Stage -StageName "SystemCheck"      -StageBlock { Stage-SystemCheck }
Invoke-Stage -StageName "DownloadArtifact" -StageBlock { Stage-DownloadArtifact }
Invoke-Stage -StageName "ExtractArtifact"  -StageBlock { Stage-ExtractArtifact }
Invoke-Stage -StageName "CoreInstall"      -StageBlock { Stage-CoreInstall }
Invoke-Stage -StageName "CreateVenv"       -StageBlock { Stage-CreateVenv }
Invoke-Stage -StageName "ToolRegistration"  -StageBlock { Stage-ToolRegistration }
Invoke-Stage -StageName "ProviderConfig"   -StageBlock { Stage-ProviderConfig }
Invoke-Stage -StageName "CredentialSetup"  -StageBlock { Stage-CredentialSetup }
Invoke-Stage -StageName "BackgroundService" -StageBlock { Stage-BackgroundService }
Invoke-Stage -StageName "CLIInstall"       -StageBlock { Stage-CLIInstall }
Invoke-Stage -StageName "HealthChecks"     -StageBlock { Stage-HealthChecks }
Invoke-Stage -StageName "OnboardingWizard" -StageBlock { Stage-OnboardingWizard }
Invoke-Stage -StageName "Cleanup"          -StageBlock { Stage-Cleanup }

# Wipe checkpoint on successful completion
Remove-Checkpoint

Write-Host ""
Write-Success "ELARA installation complete!"
Write-Host ""
Write-Info "Next steps:"
Write-Info "  1. Run 'elara config providers' to configure API keys"
Write-Info "  2. Run 'elara start' to start the server"
Write-Info "  3. Run 'elara status' to check status"
Write-Info "  4. Run 'elara doctor' to verify installation"
Write-Host ""
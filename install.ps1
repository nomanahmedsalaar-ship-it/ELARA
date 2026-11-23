<#
.SYNOPSIS
    ELARA One-Line Installer for Windows (Release Mode)
.DESCRIPTION
    One-command installer: iwr -useb https://github.com/skullbrands/Elara/releases/latest/download/install.ps1 | iex
    Downloads latest release, verifies checksum, installs ELARA from local build.
    Usage: iwr -useb https://github.com/skullbrands/Elara/releases/latest/download/install.ps1 | iex
    Or:    powershell -c "iwr -useb https://github.com/skullbrands/Elara/releases/latest/download/install.ps1 | iex"
.NOTES
    Run in PowerShell 5.1+ or PowerShell 7+
    Requires: Windows 10/11, internet connection
    For git-based install, use: irm https://raw.githubusercontent.com/skullbrands/Elara/main/install.ps1 | iex
#>
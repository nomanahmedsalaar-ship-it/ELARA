@echo off
REM =========================================
REM  ELARA Windows Installer - Batch Wrapper
REM =========================================
REM Runs the PowerShell installer with proper execution policy

echo.
echo  ╔══════════════════════════════════════╗
echo  ║     ELARA Windows Installer          ║
echo  ╚══════════════════════════════════════╝
echo.

REM Check for admin
net session >nul 2>&1
if %errorLevel% == 0 (
    echo [OK] Running as Administrator
) else (
    echo [WARN] Not running as Administrator
    echo        Some features (service, system PATH) may need manual setup
    echo.
)

REM Run PowerShell script
powershell -ExecutionPolicy Bypass -File "%~dp0install_windows.ps1" %*

echo.
echo Installation complete. Press any key to exit...
pause >nul
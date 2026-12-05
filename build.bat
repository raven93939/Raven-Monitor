@echo off
REM Raven Monitor — build a one-file Windows exe locally.
REM Requires Python 3.10+ on PATH. Produces dist\RavenMonitor.exe.
REM Run this file by double-clicking it, or from a terminal:
REM   build.bat
setlocal
cd /d "%~dp0"

if not exist .venv (
    echo Creating virtual environment...
    python -m venv .venv
    if errorlevel 1 (
        echo ERROR: Python was not found on PATH. Install Python 3.10+ from python.org
        echo and tick "Add python.exe to PATH", then try again.
        pause
        exit /b 1
    )
)
call .venv\Scripts\activate.bat

echo Installing dependencies...
python -m pip install --upgrade pip
pip install -r requirements.txt
pip install wmi pyinstaller

echo Building RavenMonitor.exe (this takes a few minutes)...
pyinstaller RavenMonitor.spec --noconfirm
if errorlevel 1 (
    echo ERROR: the build failed — see the output above.
    pause
    exit /b 1
)

echo.
echo Done. The exe is at dist\RavenMonitor.exe
echo Double-click it to run — no Python needed on the target PC.
echo Note: Windows SmartScreen will warn on first run because the exe is unsigned.
echo Click "More info", then "Run anyway".
pause

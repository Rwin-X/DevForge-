@echo off
rem Double-click to start CipherBox. The first run installs the dependencies.
cd /d "%~dp0"

where py >nul 2>nul
if %errorlevel%==0 (
    py -3 run.py %*
    if errorlevel 1 pause
    goto end
)

where python >nul 2>nul
if %errorlevel%==0 (
    python run.py %*
    if errorlevel 1 pause
    goto end
)

echo Python 3.10 or newer was not found.
echo Install it from https://www.python.org/downloads/
echo and enable the option "Add python.exe to PATH" in the installer.
pause

:end

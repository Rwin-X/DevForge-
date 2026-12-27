@echo off
rem Builds dist\netcanvas.exe. Requires Python 3.10 or newer.
cd /d "%~dp0"
py -m venv .venv || goto :fail
call .venv\Scripts\activate.bat
python -m pip install . pyinstaller || goto :fail
python build.py || goto :fail
echo.
echo Done: dist\netcanvas.exe
pause
exit /b 0
:fail
echo Build failed. See the messages above.
pause
exit /b 1

@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (py -3 -m venv .venv || python -m venv .venv)
.venv\Scripts\python.exe -m pip install -q -r requirements.txt || (pause & exit /b 1)
start "" .venv\Scripts\pythonw.exe -m filesentry

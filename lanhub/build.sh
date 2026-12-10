#!/usr/bin/env sh
# Build a single-file executable for the current OS (Linux or macOS). Output: dist/Hub
set -e
python3 -m pip install -r requirements.txt pyinstaller
python3 -m PyInstaller --noconfirm --clean --onefile --windowed --name Hub \
  --exclude-module PyQt6.QtWebEngineCore --exclude-module PyQt6.QtQml --exclude-module PyQt6.QtQuick \
  --exclude-module PyQt6.QtNetwork --exclude-module PyQt6.QtSql --exclude-module PyQt6.QtMultimedia \
  --exclude-module PyQt6.QtPdf --exclude-module tkinter --collect-submodules segno run_hub.py
echo "Built dist/Hub"

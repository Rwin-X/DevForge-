@echo off
rem Build Hub.exe (single file, no console window). Run this on Windows. Output: dist\Hub.exe
py -m pip install -r requirements.txt pyinstaller || goto :error
py -m PyInstaller --noconfirm --clean --onefile --windowed --name Hub ^
  --exclude-module PyQt6.QtWebEngineCore --exclude-module PyQt6.QtQml --exclude-module PyQt6.QtQuick ^
  --exclude-module PyQt6.QtNetwork --exclude-module PyQt6.QtSql --exclude-module PyQt6.QtMultimedia ^
  --exclude-module PyQt6.QtPdf --exclude-module tkinter --collect-submodules segno run_hub.py || goto :error
echo Built dist\Hub.exe
exit /b 0
:error
echo Build failed
exit /b 1

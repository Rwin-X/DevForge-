@echo off
setlocal
rem Builds cryptx.exe from cryptx_standalone.py (put both files in the same folder).
set PY=python
where python >nul 2>nul || set PY=py -3
%PY% --version >nul 2>nul || (echo Python 3.9+ is required: https://www.python.org/downloads/ & exit /b 1)
%PY% -m pip install --upgrade pip cryptography pyinstaller || exit /b 1
%PY% -m PyInstaller --onefile --clean --name cryptx cryptx_standalone.py || exit /b 1
echo.
echo Done: dist\cryptx.exe
echo Try:  dist\cryptx.exe --help
endlocal

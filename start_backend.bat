@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
set "PYTHONUTF8=1"
title Aogs Backend

set "PY=%~dp0toolkit\python.exe"
if not exist "%PY%" set "PY=%~dp0.venv\Scripts\python.exe"

if not exist "%PY%" (
    echo [ERROR] Python executable not found:
    echo   - %~dp0toolkit\python.exe
    echo   - %~dp0.venv\Scripts\python.exe
    echo.
    echo Please create the virtual environment first ^(see README.md^):
    echo   py -3.12 -m venv .venv
    echo   .\.venv\Scripts\python.exe -m pip install -e ..\Alasio[image,backend,test]
    echo.
    if not "%AOGS_NO_PAUSE%"=="1" pause
    exit /b 1
)

echo ============================================================
echo   Starting Aogs Backend
echo   Python: %PY%
echo   Args:   %*
echo ============================================================
echo.

"%PY%" gui.py %*
set "EXIT_CODE=%ERRORLEVEL%"

echo.
echo Aogs backend exited with code %EXIT_CODE%.
if not "%AOGS_NO_PAUSE%"=="1" pause
exit /b %EXIT_CODE%

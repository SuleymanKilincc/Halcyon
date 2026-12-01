@echo off
REM Halcyon in a window (python -m ui). Extra arguments are passed on, for example --demo.
setlocal
cd /d "%~dp0"
title Halcyon

if exist "venv\Scripts\activate.bat" call "venv\Scripts\activate.bat"

call "%~dp0find_python.bat" webview,ollama,faster_whisper
if not defined HALCYON_PY (
    echo ERROR: no Python with the window's requirements was found.
    echo Install them with:  python -m pip install -r requirements.txt
    pause
    exit /b 1
)

ollama list >nul 2>&1
if errorlevel 1 (
    echo WARNING: Ollama is not running or not installed: https://ollama.com
    echo.
)

%HALCYON_PY% -m ui %*
if errorlevel 1 pause

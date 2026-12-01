@echo off
REM Halcyon launcher for Windows: checks the basics, then starts the voice assistant.
REM Extra arguments are passed on, for example:  start_halcyon.bat --profile battery
setlocal
cd /d "%~dp0"
title Halcyon

echo ========================================
echo   HALCYON - local voice assistant
echo ========================================
echo.

if exist "venv\Scripts\activate.bat" call venv\Scripts\activate.bat

REM Finds a Python that has the voice modules, looking without importing them, so it is instant.
call "%~dp0find_python.bat" faster_whisper,sounddevice,silero_vad,piper,ollama,torch
if not defined HALCYON_PY (
    echo ERROR: Voice dependencies are missing.
    echo Install them with:  pip install -r requirements.txt
    pause
    exit /b 1
)

ollama list >nul 2>&1
if errorlevel 1 (
    echo ERROR: Ollama is not running or not installed. Start Ollama first.
    pause
    exit /b 1
)

echo Use headphones: there is no echo cancellation yet.
echo Just talk. Press Ctrl+C to quit.
echo.
%HALCYON_PY% -m voice.cli --llm %*

if errorlevel 1 (
    echo.
    echo Halcyon stopped with an error.
    pause
)

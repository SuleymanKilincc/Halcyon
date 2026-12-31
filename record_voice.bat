@echo off
REM Records your voice for measuring "Hey Halcyon" (python -m bench.record_voice).
REM Arguments are passed on: --check tries the microphone, --again far records one part anew.
setlocal
cd /d "%~dp0"
title Halcyon - ses kaydi
chcp 65001 >nul

call "%~dp0find_python.bat" sounddevice,silero_vad,onnxruntime
if not defined HALCYON_PY (
    echo ERROR: no Python with the microphone's requirements was found.
    echo Install them with:  python -m pip install -r requirements.txt
    pause
    exit /b 1
)

%HALCYON_PY% -m bench.record_voice %*
pause

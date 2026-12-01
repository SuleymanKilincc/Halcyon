@echo off
REM Used by the launchers: sets HALCYON_PY to a Python that can import every module named in %1
REM (a comma-separated list, for example: call find_python.bat webview,ollama).
REM Tries the project's venv, then "python", then every version the py launcher knows. With
REM several Pythons installed, "python" may be one without Halcyon's requirements: installing
REM Python 3.15 made the window fail with "pywebview is missing" although 3.10 had everything.
set "HALCYON_PY="
set "HALCYON_CHECK=import importlib.util as u, sys; sys.exit(any(u.find_spec(m) is None for m in '%~1'.split(',')))"
if exist "venv\Scripts\python.exe" (
    "venv\Scripts\python.exe" -c "%HALCYON_CHECK%" >nul 2>&1 && set "HALCYON_PY=venv\Scripts\python.exe" && goto :eof
)
python -c "%HALCYON_CHECK%" >nul 2>&1 && set "HALCYON_PY=python" && goto :eof
for /f "tokens=1" %%V in ('py -0 2^>nul') do (
    if not defined HALCYON_PY (
        py %%V -c "%HALCYON_CHECK%" >nul 2>&1 && set "HALCYON_PY=py %%V"
    )
)
goto :eof

@echo off
REM Halcyon setup. Finds Python 3.12, 3.11 or 3.10 (or offers to install 3.12 with winget),
REM then runs "python -m installer", which says what it will download and asks first.
REM Arguments are passed on: --plan shows the plan only, --uninstall removes the environment.
setlocal
cd /d "%~dp0"
title Halcyon setup
chcp 65001 >nul

REM The new Python install manager may offer to install a missing version: it must not, here.
set "PYTHON_MANAGER_AUTOMATIC_INSTALL=false"
set "HALCYON_SETUP_PY="
for %%V in (3.12 3.11 3.10) do (
    if not defined HALCYON_SETUP_PY (
        py -%%V -c "import sys" <nul >nul 2>&1 && set "HALCYON_SETUP_PY=py -%%V"
    )
)
if defined HALCYON_SETUP_PY goto :run
python -c "import sys; sys.exit(not (3, 10) <= sys.version_info[:2] <= (3, 12))" <nul >nul 2>&1 && set "HALCYON_SETUP_PY=python"
if defined HALCYON_SETUP_PY goto :run

set "HALCYON_NEW_PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if exist "%HALCYON_NEW_PY%" goto :installed
echo Halcyon, Python 3.10, 3.11 ya da 3.12 ister; bu bilgisayarda yok.
echo Halcyon needs Python 3.10, 3.11 or 3.12, and this computer has none.
echo.
REM --plan promises to change nothing, and there is nothing to uninstall without Python.
echo.%* | findstr /i /c:"--plan" /c:"--uninstall" >nul && goto :nothing_to_do
where winget >nul 2>&1
if errorlevel 1 goto :no_winget
set "HALCYON_ANSWER=e"
set /p "HALCYON_ANSWER=Python 3.12 winget ile kurulsun mu (27 MB)? / Install Python 3.12 with winget (27 MB)? [E/Y/h/n] "
if /i "%HALCYON_ANSWER:~0,1%"=="h" goto :cancelled
if /i "%HALCYON_ANSWER:~0,1%"=="n" goto :cancelled
winget install -e --id Python.Python.3.12 --scope user
if not exist "%HALCYON_NEW_PY%" goto :no_python

:installed
set "HALCYON_SETUP_PY="%HALCYON_NEW_PY%""

:run
%HALCYON_SETUP_PY% -m installer %*
set "HALCYON_CODE=%errorlevel%"
echo.
pause
exit /b %HALCYON_CODE%

:no_winget
echo winget bulunamadı. Python 3.12'yi https://www.python.org/downloads/ adresinden kurup bunu yeniden çalıştırın.
echo winget was not found. Install Python 3.12 from https://www.python.org/downloads/ and run this again.
pause
exit /b 1

:nothing_to_do
echo Hiçbir şey değiştirilmedi. Kurmak için install.bat'ı seçeneksiz çalıştırın.
echo Nothing was changed. Run install.bat with no options to install.
pause
exit /b 1

:no_python
echo Python kurulamadı. / Python could not be installed.
pause
exit /b 1

:cancelled
echo İptal edildi. / Cancelled.
pause
exit /b 1

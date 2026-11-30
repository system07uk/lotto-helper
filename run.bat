@echo off
rem ============================================================
rem  Lotto 6/45 helper - launch
rem  Uses venv/temp at C:\PY_venvs\Excel lotto (outside OneDrive)
rem ============================================================
setlocal

set "ENV_ROOT=C:\PY_venvs\Excel lotto"
set "VENV_DIR=%ENV_ROOT%\venv"
set "TMP_DIR=%ENV_ROOT%\tmp"

if not exist "%VENV_DIR%\Scripts\python.exe" (
    echo Virtual environment not found. Running setup first...
    call "%~dp0setup.bat"
    if not exist "%VENV_DIR%\Scripts\python.exe" exit /b 1
)

if not exist "%TMP_DIR%" mkdir "%TMP_DIR%"
set "TMP=%TMP_DIR%"
set "TEMP=%TMP_DIR%"

"%VENV_DIR%\Scripts\python.exe" -m streamlit run "%~dp0lotto_app.py" --browser.gatherUsageStats false

pause

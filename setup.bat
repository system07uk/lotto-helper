@echo off
rem ============================================================
rem  Lotto 6/45 helper - one-time setup
rem  Creates venv and temp dirs OUTSIDE OneDrive to avoid
rem  sync/build problems: C:\PY_venvs\Excel lotto
rem ============================================================
setlocal

set "ENV_ROOT=C:\PY_venvs\Excel lotto"
set "VENV_DIR=%ENV_ROOT%\venv"
set "TMP_DIR=%ENV_ROOT%\tmp"

if not exist "%TMP_DIR%" mkdir "%TMP_DIR%"
set "TMP=%TMP_DIR%"
set "TEMP=%TMP_DIR%"

echo.
echo [1/3] Creating virtual environment at "%VENV_DIR%" ...
if exist "%VENV_DIR%\Scripts\python.exe" (
    echo       Already exists - skipping creation.
) else (
    py -3 -m venv "%VENV_DIR%"
    if errorlevel 1 python -m venv "%VENV_DIR%"
    if not exist "%VENV_DIR%\Scripts\python.exe" (
        echo [ERROR] Failed to create venv. Is Python installed?
        pause
        exit /b 1
    )
)

echo.
echo [2/3] Upgrading pip ...
"%VENV_DIR%\Scripts\python.exe" -m pip install --upgrade pip --quiet

echo.
echo [3/3] Installing packages (streamlit, pandas, ...) ...
"%VENV_DIR%\Scripts\python.exe" -m pip install -r "%~dp0requirements.txt"
if errorlevel 1 (
    echo [ERROR] Package installation failed. Check network/proxy.
    pause
    exit /b 1
)

echo.
echo Setup complete. Use run.bat to start the app.
pause

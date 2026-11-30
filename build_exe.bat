@echo off
rem ============================================================
rem  Lotto 6/45 helper - build single EXE (PyInstaller onefile)
rem  Intermediate artifacts go to C:\PY_venvs\Excel lotto\build
rem  (outside OneDrive); final exe lands in .\dist\LottoHelper.exe
rem ============================================================
setlocal

set "ENV_ROOT=C:\PY_venvs\Excel lotto"
set "VENV_DIR=%ENV_ROOT%\venv"
set "TMP_DIR=%ENV_ROOT%\tmp"
set "BUILD_DIR=%ENV_ROOT%\build"

if not exist "%VENV_DIR%\Scripts\python.exe" (
    echo Virtual environment not found. Running setup first...
    call "%~dp0setup.bat"
    if not exist "%VENV_DIR%\Scripts\python.exe" exit /b 1
)

if not exist "%TMP_DIR%" mkdir "%TMP_DIR%"
set "TMP=%TMP_DIR%"
set "TEMP=%TMP_DIR%"

echo.
echo [1/3] Installing PyInstaller into venv...
"%VENV_DIR%\Scripts\python.exe" -m pip install pyinstaller --quiet --disable-pip-version-check
if errorlevel 1 (
    echo [ERROR] PyInstaller installation failed.
    pause
    exit /b 1
)

echo.
echo [2/3] Building LottoHelper.exe (this can take 5-15 minutes)...
"%VENV_DIR%\Scripts\pyinstaller.exe" --noconfirm --clean --onefile ^
 --name "LottoHelper" ^
 --distpath "%~dp0dist" ^
 --workpath "%BUILD_DIR%\work" ^
 --specpath "%BUILD_DIR%" ^
 --runtime-tmpdir "%TMP_DIR%" ^
 --add-data "%~dp0lotto_app.py;." ^
 --add-data "%~dp0lotto_data.py;." ^
 --add-data "%~dp0lotto_phone.py;." ^
 --add-data "%~dp0lotto_helper.png;." ^
 --icon "%~dp0lotto_helper.ico" ^
 --collect-all streamlit ^
 --collect-all altair ^
 "%~dp0run_lotto.py"
if errorlevel 1 (
    echo [ERROR] Build failed. See messages above.
    pause
    exit /b 1
)

echo.
echo [3/3] Done.
echo.
echo Build complete: dist\LottoHelper.exe
echo  - Double-click dist\LottoHelper.exe to run (first start takes 10-30s).
echo  - Data files (lotto_history.csv, lotto_settings.json,
echo    excel output) are created next to the exe.
pause

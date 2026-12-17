@echo off
REM ============================================================
REM  Indigo Book Explorer - one-time setup
REM  Double-click this file. It creates a private Python
REM  environment in this folder and installs MkDocs Material.
REM ============================================================

echo Checking for Python...
python --version >nul 2>&1
if errorlevel 1 (
    echo.
    echo Python was not found. Install it from https://www.python.org/downloads/
    echo IMPORTANT: on the first install screen, check the box that says
    echo "Add python.exe to PATH" before clicking Install.
    echo Then re-run this setup.bat.
    pause
    exit /b 1
)

echo Creating virtual environment in .venv ...
python -m venv .venv

echo Installing MkDocs Material ...
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip >nul
pip install -r requirements.txt

echo.
echo ============================================================
echo  Setup complete. Double-click serve.bat to preview the site.
echo ============================================================
pause

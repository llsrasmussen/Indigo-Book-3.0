@echo off
REM ============================================================
REM  Indigo Book Explorer - convert the saved manual into site files
REM
REM  Usage: drag your saved indigobook HTML file onto this file,
REM  or run:  convert.bat path\to\indigobook-2.0.html
REM
REM  One-time needs: Python (setup.bat already checked it) and
REM  pandoc:  winget install JohnMacFarlane.Pandoc   (then reopen this window)
REM ============================================================

if "%~1"=="" (
    echo Drag the saved HTML file onto convert.bat, or run: convert.bat file.html
    pause
    exit /b 1
)

where pandoc >nul 2>&1
if errorlevel 1 (
    echo pandoc was not found. Install it with:
    echo     winget install JohnMacFarlane.Pandoc
    echo then close and reopen this window and try again.
    pause
    exit /b 1
)

call .venv\Scripts\activate.bat
pip install -q -r tools\requirements.txt
python tools\convert_indigo.py "%~1"

echo.
echo Done. Double-click serve.bat to preview, and spot-check a few rules.
pause

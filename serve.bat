@echo off
REM ============================================================
REM  Indigo Book Explorer - local preview
REM  Double-click this file, then open http://127.0.0.1:8000
REM  in your browser. Leave this window open while you work;
REM  the page live-reloads whenever you save a .md file.
REM  Press Ctrl+C in this window to stop the preview.
REM ============================================================

call .venv\Scripts\activate.bat
mkdocs serve
pause

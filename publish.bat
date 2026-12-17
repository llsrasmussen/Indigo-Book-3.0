@echo off
REM ============================================================
REM  Indigo Book Explorer - publish to GitHub Pages
REM  Only needed if you are NOT using the automatic GitHub
REM  Actions workflow in .github\workflows\deploy.yml.
REM  Requires: this folder is already a git repo with a
REM  "origin" remote pointing at your GitHub repository.
REM ============================================================

call .venv\Scripts\activate.bat
mkdocs gh-deploy --force

echo.
echo ============================================================
echo  Published. It may take a minute or two to go live at your
echo  GitHub Pages URL (Settings -^> Pages in your repo).
echo ============================================================
pause

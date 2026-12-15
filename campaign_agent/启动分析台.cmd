@echo off
setlocal
cd /d "%~dp0"
set "PYTHON=python"
"%PYTHON%" -B -X utf8 app.py --open
if errorlevel 1 pause

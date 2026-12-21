@echo off
setlocal
cd /d "%~dp0"
if not defined ZERO_VENV set "ZERO_VENV=%~dp0..\.venv"
if not exist "%ZERO_VENV%\Scripts\pythonw.exe" (
  echo See windows\README.md for setup.
  exit /b 1
)
start "" "%ZERO_VENV%\Scripts\pythonw.exe" -B main.py --bar

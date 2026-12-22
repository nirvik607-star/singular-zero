@echo off
setlocal
set "WIN_DIR=%~dp0"
set "REPO_ROOT=%WIN_DIR%.."
if not defined ZERO_VENV set "ZERO_VENV=%REPO_ROOT%\.venv"
if /I "%~1"=="--v2" (
  if not exist "%ZERO_VENV%\Scripts\python.exe" (
    echo See windows\README.md for setup.
    exit /b 1
  )
  pushd "%REPO_ROOT%"
  shift
  "%ZERO_VENV%\Scripts\python.exe" -B -m zero_core.app %1 %2 %3 %4 %5 %6 %7 %8 %9
  set "ERR=%ERRORLEVEL%"
  popd
  exit /b %ERR%
)
cd /d "%WIN_DIR%"
if not exist "%ZERO_VENV%\Scripts\pythonw.exe" (
  echo See windows\README.md for setup.
  exit /b 1
)
start "" "%ZERO_VENV%\Scripts\pythonw.exe" -B preview_1221_6\main.py --bar

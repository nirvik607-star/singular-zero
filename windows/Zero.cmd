@echo off
setlocal
set "ROOT=%~dp0.."
if not defined ZERO_VENV set "ZERO_VENV=%ROOT%\.venv"
if not exist "%ZERO_VENV%\Scripts\pythonw.exe" (
    echo See windows\README.md for setup.
    exit /b 1
)
cd /d "%ROOT%"
if /I "%~1"=="--legacy" goto legacy
if /I "%~1"=="--v2" goto diagnostics
start "" "%ZERO_VENV%\Scripts\pythonw.exe" -B -m zero_core.app --windows
exit /b 0
:diagnostics
shift
"%ZERO_VENV%\Scripts\python.exe" -B -m zero_core.app %1 %2 %3 %4 %5 %6 %7 %8 %9
exit /b %errorlevel%
:legacy
cd /d "%~dp0"
start "" "%ZERO_VENV%\Scripts\pythonw.exe" -B preview_1221_6\main.py --bar

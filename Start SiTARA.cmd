@echo off
setlocal
cd /d "%~dp0" || exit /b 1
title SiTARA setup
if exist ".venv\Scripts\python.exe" goto setup
py -3.14 -c "import sys; sys.exit(sys.maxsize < 2**32)" >nul 2>&1
if errorlevel 1 goto usepath
py -3.14 -m venv .venv
if errorlevel 1 goto failed
goto setup
:usepath
python -c "import sys; sys.exit(sys.version_info[:2] != (3,14) or sys.maxsize < 2**32)" >nul 2>&1
if errorlevel 1 goto needpython
python -m venv .venv
if errorlevel 1 goto failed
:setup
".venv\Scripts\python.exe" scripts\setup_windows.py %*
if errorlevel 1 goto failed
exit /b 0
:needpython
echo Install 64-bit Python 3.14 from https://www.python.org/downloads/windows/
echo Include the Python launcher and Tcl/Tk, then run this file again.
:failed
echo Setup stopped. See the message above or open README.md for help.
if /i not "%~1"=="--install-only" pause
exit /b 1

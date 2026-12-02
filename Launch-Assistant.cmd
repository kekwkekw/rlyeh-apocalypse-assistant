@echo off
setlocal
cd /d "%~dp0"
if exist "%~dp0runtime\pythonw.exe" (
  start "" "%~dp0runtime\pythonw.exe" "%~dp0packaging\launch_gui.py"
) else if exist "%~dp0.venv\Scripts\pythonw.exe" (
  start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0packaging\launch_gui.py"
) else (
  echo Bundled Python or the development .venv is required.
  pause
  exit /b 1
)

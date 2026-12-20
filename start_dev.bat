@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist "%~dp0.venv\Scripts\python.exe" (
    call "%~dp0setup.bat" --no-launch
    if errorlevel 1 exit /b 1
)
"%~dp0.venv\Scripts\python.exe" -m agentwatch --debug %*
pause

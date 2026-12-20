@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist "%~dp0.venv\Scripts\pythonw.exe" (
    call "%~dp0setup.bat"
    exit /b %errorlevel%
)
start "" "%~dp0.venv\Scripts\pythonw.exe" -m agentwatch %*

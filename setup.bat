@echo off
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"

echo ============================================================
echo   AgentWatch — 一键环境初始化与启动 (Windows)
echo ============================================================
echo.

set "PY_CMD="
where py >nul 2>nul && (
    py -3 -c "import sys; assert sys.version_info >= (3, 11)" >nul 2>nul && set "PY_CMD=py -3"
)
if not defined PY_CMD (
    where python >nul 2>nul && (
        python -c "import sys; assert sys.version_info >= (3, 11)" >nul 2>nul && set "PY_CMD=python"
    )
)

if not defined PY_CMD (
    echo [错误] 未检测到 Python 3.11 或更高版本。
    echo 请先安装 Python 3.11+（如运行：winget install Python.Python.3.12），
    echo 安装时勾选 "Add Python to PATH"，然后重新双击 setup.bat。
    echo.
    pause
    exit /b 1
)

if not exist "%~dp0.venv\Scripts\python.exe" (
    echo [1/3] 正在创建独立虚拟环境 .venv ...
    %PY_CMD% -m venv "%~dp0.venv"
    if errorlevel 1 (
        echo [错误] 创建虚拟环境失败。
        pause
        exit /b 1
    )
) else (
    echo [1/3] 已检测到 .venv 虚拟环境。
)

echo [2/3] 正在安装 / 更新 AgentWatch 依赖 ...
"%~dp0.venv\Scripts\python.exe" -m pip install --upgrade pip >nul 2>nul
"%~dp0.venv\Scripts\python.exe" -m pip install -e "%~dp0."
if errorlevel 1 (
    echo [错误] 依赖安装失败，请检查网络连接后重试。
    pause
    exit /b 1
)

echo [3/3] 初始化完成！
echo.
echo 提示：
echo   - 以后直接双击 start.bat 启动（或打开应用内「偏好设置」创建桌面快捷方式）
echo   - 如需安装 Antigravity 官方侧边栏插件，请运行 install-antigravity-plugin.bat
echo   - 终端状态条命令：aw.bat status --compact
echo.

if /I "%~1"=="--no-launch" exit /b 0
echo 正在启动 AgentWatch ...
start "" "%~dp0.venv\Scripts\pythonw.exe" -m agentwatch
exit /b 0

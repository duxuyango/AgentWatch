@echo off
setlocal EnableExtensions EnableDelayedExpansion
chcp 65001 >nul
cd /d "%~dp0"

set "TARGET_DIR=%USERPROFILE%\.gemini\config\plugins\agentwatch"
set "SRC_DIR="
if exist "%~dp0integrations\antigravity-plugin\plugin.json" set "SRC_DIR=%~dp0integrations\antigravity-plugin"
if not defined SRC_DIR if exist "%~dp0agentwatch\plugin.json" set "SRC_DIR=%~dp0agentwatch"

echo ============================================================
echo   AgentWatch — 安装 Antigravity 侧边栏扩展（基于官方插件规范）
echo ============================================================
echo.

if not defined SRC_DIR (
    echo [错误] 未找到插件源文件（plugin.json）。
    pause
    exit /b 1
)

if not exist "%TARGET_DIR%" mkdir "%TARGET_DIR%"
robocopy "%SRC_DIR%" "%TARGET_DIR%" /E /NFL /NDL /NJH /NJS /NC /NS >nul

if exist "%~dp0pyproject.toml" (
    set "ROOT_DIR=%~dp0"
    if "!ROOT_DIR:~-1!"=="\" set "ROOT_DIR=!ROOT_DIR:~0,-1!"
    > "%TARGET_DIR%\agentwatch_root.txt" echo !ROOT_DIR!
    echo [完成] 已安装至：%TARGET_DIR%
    echo        已关联主程序目录：!ROOT_DIR!
) else (
    echo [完成] 已安装至：%TARGET_DIR%
    echo        提示：如主程序不在 D:\AgentWatch，可在插件目录创建 agentwatch_root.txt 写入主程序路径。
)

echo.
echo 请在 Antigravity 插件管理中启用/刷新 AgentWatch 侧边栏面板。
echo.
pause

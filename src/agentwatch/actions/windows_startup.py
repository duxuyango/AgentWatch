from __future__ import annotations

import logging
import os
import platform
import plistlib
import subprocess
import sys
from pathlib import Path

from agentwatch.core.config import get_project_root

logger = logging.getLogger(__name__)

RUN_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE_NAME = "AgentWatch"
MACOS_LAUNCH_AGENT_LABEL = "com.agentwatch.app"


def _macos_launch_agent_path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{MACOS_LAUNCH_AGENT_LABEL}.plist"


def _resolve_startup_command(minimized: bool = True) -> str:
    root = get_project_root()
    venv_pythonw = root / ".venv" / "Scripts" / "pythonw.exe"
    if venv_pythonw.exists():
        exe = str(venv_pythonw)
    else:
        py = Path(sys.executable)
        pyw = py.with_name("pythonw.exe")
        exe = str(pyw if pyw.exists() else py)
    flag = " --minimized" if minimized else ""
    return f'"{exe}" -m agentwatch{flag}'


def _resolve_macos_python() -> str:
    root = get_project_root()
    for cand in (root / ".venv" / "bin" / "python", root / ".venv" / "bin" / "python3"):
        if cand.exists():
            return str(cand)
    return str(Path(sys.executable))


def get_startup_enabled() -> bool:
    sys_name = platform.system()
    if sys_name == "Windows":
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_REG_PATH, 0, winreg.KEY_READ) as key:
                val, _ = winreg.QueryValueEx(key, RUN_VALUE_NAME)
                return bool(str(val).strip())
        except FileNotFoundError:
            return False
        except Exception as exc:
            logger.warning("Failed to query startup registry: %s", exc)
            return False
    if sys_name == "Darwin":
        return _macos_launch_agent_path().exists()
    return False


def set_startup_enabled(enable: bool, minimized: bool = True) -> bool:
    """Configure per-user auto-start on Windows (HKCU Run) or macOS (LaunchAgent plist), no admin needed."""
    sys_name = platform.system()
    if sys_name == "Windows":
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_REG_PATH, 0, winreg.KEY_SET_VALUE) as key:
                if enable:
                    cmd = _resolve_startup_command(minimized=minimized)
                    winreg.SetValueEx(key, RUN_VALUE_NAME, 0, winreg.REG_SZ, cmd)
                    logger.info("Registered Windows startup entry: %s", cmd)
                else:
                    try:
                        winreg.DeleteValue(key, RUN_VALUE_NAME)
                        logger.info("Removed Windows startup entry")
                    except FileNotFoundError:
                        pass
            return True
        except Exception as exc:
            logger.warning("Failed to update Windows startup registry: %s", exc)
            return False

    if sys_name == "Darwin":
        plist_path = _macos_launch_agent_path()
        try:
            if enable:
                root = get_project_root()
                log_dir = root / "data"
                log_dir.mkdir(parents=True, exist_ok=True)
                plist_path.parent.mkdir(parents=True, exist_ok=True)
                args = [_resolve_macos_python(), "-m", "agentwatch"]
                if minimized:
                    args.append("--minimized")
                payload = {
                    "Label": MACOS_LAUNCH_AGENT_LABEL,
                    "ProgramArguments": args,
                    "WorkingDirectory": str(root),
                    "RunAtLoad": True,
                    "KeepAlive": False,
                    "EnvironmentVariables": {"PYTHONUTF8": "1"},
                    "StandardOutPath": str(log_dir / "launchagent.log"),
                    "StandardErrorPath": str(log_dir / "launchagent.log"),
                }
                with open(plist_path, "wb") as f:
                    plistlib.dump(payload, f)
                logger.info("Registered macOS LaunchAgent: %s", plist_path)
            else:
                if plist_path.exists():
                    try:
                        uid = getattr(os, "getuid", lambda: 501)()
                        subprocess.run(
                            ["launchctl", "bootout", f"gui/{uid}/{MACOS_LAUNCH_AGENT_LABEL}"],
                            check=False,
                            capture_output=True,
                            timeout=5,
                        )
                    except Exception:
                        pass
                    plist_path.unlink(missing_ok=True)
                    logger.info("Removed macOS LaunchAgent: %s", plist_path)
            return True
        except Exception as exc:
            logger.warning("Failed to update macOS LaunchAgent: %s", exc)
            return False

    return False

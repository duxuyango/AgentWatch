from __future__ import annotations

import logging
import platform
import sys
from pathlib import Path

from agentwatch.core.config import get_project_root

logger = logging.getLogger(__name__)

RUN_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE_NAME = "AgentWatch"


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


def get_startup_enabled() -> bool:
    if platform.system() != "Windows":
        return False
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


def set_startup_enabled(enable: bool, minimized: bool = True) -> bool:
    """Configure per-user Windows auto-start under HKCU\\...\\Run (no admin needed)."""
    if platform.system() != "Windows":
        return False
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

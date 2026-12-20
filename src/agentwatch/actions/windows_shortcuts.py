from __future__ import annotations

import logging
import os
import platform
import subprocess
import sys
from pathlib import Path
from typing import Any

from agentwatch.core.branding import ensure_brand_ico
from agentwatch.core.config import get_project_root

logger = logging.getLogger(__name__)


def _ps_escape(val: str) -> str:
    return val.replace("'", "''")


def _resolve_windows_folders() -> tuple[Path, Path]:
    home = Path.home()
    desktop = home / "Desktop"
    appdata = Path(os.environ.get("APPDATA", str(home / "AppData" / "Roaming")))
    start_menu = appdata / "Microsoft" / "Windows" / "Start Menu" / "Programs"

    if platform.system() == "Windows":
        try:
            import ctypes
            from ctypes import wintypes

            buf = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
            # CSIDL_DESKTOPDIRECTORY = 0x0010 (respects OneDrive redirected Desktop!)
            if ctypes.windll.shell32.SHGetFolderPathW(None, 0x0010, None, 0, buf) == 0 and buf.value:
                desktop = Path(buf.value)
            # CSIDL_PROGRAMS = 0x0002
            if ctypes.windll.shell32.SHGetFolderPathW(None, 0x0002, None, 0, buf) == 0 and buf.value:
                start_menu = Path(buf.value)
        except Exception:
            pass
    return desktop, start_menu


def get_ico_path(accent_color: str = "#5eead4", force_rebuild: bool = False) -> Path:
    root = get_project_root()
    return ensure_brand_ico(root / "assets" / "agentwatch.ico", accent_color=accent_color, force=force_rebuild)


def get_shortcut_status() -> dict[str, Any]:
    desktop, start_menu = _resolve_windows_folders()
    root = get_project_root()
    ico = root / "assets" / "agentwatch.ico"
    return {
        "ico_exists": ico.exists(),
        "ico_path": str(ico),
        "desktop_exists": (desktop / "AgentWatch.lnk").exists(),
        "desktop_path": str(desktop / "AgentWatch.lnk"),
        "start_menu_exists": (start_menu / "AgentWatch.lnk").exists(),
        "start_menu_path": str(start_menu / "AgentWatch.lnk"),
    }


def create_windows_shortcut(location: str = "desktop", accent_color: str = "#5eead4") -> tuple[bool, str]:
    """Create a native Windows .lnk shortcut with the custom 03 Interlock .ico mark."""
    if platform.system() != "Windows":
        return False, "仅支持 Windows 平台"

    loc = (location or "desktop").strip().lower()
    desktop, start_menu = _resolve_windows_folders()
    if loc == "desktop":
        target_lnk = desktop / "AgentWatch.lnk"
        loc_label = "桌面"
    elif loc in ("start_menu", "startmenu"):
        target_lnk = start_menu / "AgentWatch.lnk"
        loc_label = "开始菜单"
    else:
        return False, f"不支持的快捷方式位置: {location}"

    root = get_project_root()
    ico_path = get_ico_path(accent_color=accent_color, force_rebuild=True)
    pythonw = root / ".venv" / "Scripts" / "pythonw.exe"
    if not pythonw.exists():
        pythonw = Path(sys.executable)

    target_lnk.parent.mkdir(parents=True, exist_ok=True)
    ps_script = (
        "$ws = New-Object -ComObject WScript.Shell; "
        f"$sc = $ws.CreateShortcut('{_ps_escape(str(target_lnk))}'); "
        f"$sc.TargetPath = '{_ps_escape(str(pythonw))}'; "
        "$sc.Arguments = '-m agentwatch'; "
        f"$sc.WorkingDirectory = '{_ps_escape(str(root))}'; "
        f"$sc.IconLocation = '{_ps_escape(str(ico_path))},0'; "
        "$sc.Description = 'AgentWatch — AI Agent Monitor & Auto-Shutdown Guard'; "
        "$sc.Save();"
    )

    try:
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        res = subprocess.run(
            ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_script],
            capture_output=True,
            text=True,
            timeout=10,
            creationflags=creationflags,
        )
        if res.returncode != 0:
            err = (res.stderr or res.stdout or "").strip()[:160]
            logger.warning("Failed to create shortcut (%s): %s", loc, err)
            return False, f"创建{loc_label}快捷方式失败: {err or '未知错误'}"
        return True, f"已创建{loc_label}快捷方式（{target_lnk.name}）"
    except Exception as exc:
        logger.warning("Shortcut creation error: %s", exc)
        return False, f"创建{loc_label}快捷方式失败: {exc}"

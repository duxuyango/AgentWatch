from __future__ import annotations

import logging
import os
import platform
import plistlib
import shlex
import shutil
import stat
import subprocess
import sys
from pathlib import Path
from typing import Any

from agentwatch.core.branding import ensure_brand_icns, ensure_brand_ico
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


def _resolve_macos_folders() -> tuple[Path, Path]:
    home = Path.home()
    return home / "Desktop", home / "Applications"


def get_ico_path(accent_color: str = "#5eead4", force_rebuild: bool = False) -> Path:
    root = get_project_root()
    if platform.system() == "Darwin":
        return ensure_brand_icns(root / "assets" / "agentwatch.icns", accent_color=accent_color, force=force_rebuild)
    return ensure_brand_ico(root / "assets" / "agentwatch.ico", accent_color=accent_color, force=force_rebuild)


def get_shortcut_status() -> dict[str, Any]:
    root = get_project_root()
    if platform.system() == "Darwin":
        desktop, apps_dir = _resolve_macos_folders()
        icns = root / "assets" / "agentwatch.icns"
        return {
            "ico_exists": icns.exists(),
            "ico_path": str(icns),
            "desktop_exists": (desktop / "AgentWatch.app").exists(),
            "desktop_path": str(desktop / "AgentWatch.app"),
            "start_menu_exists": (apps_dir / "AgentWatch.app").exists(),
            "start_menu_path": str(apps_dir / "AgentWatch.app"),
        }
    desktop, start_menu = _resolve_windows_folders()
    ico = root / "assets" / "agentwatch.ico"
    return {
        "ico_exists": ico.exists(),
        "ico_path": str(ico),
        "desktop_exists": (desktop / "AgentWatch.lnk").exists(),
        "desktop_path": str(desktop / "AgentWatch.lnk"),
        "start_menu_exists": (start_menu / "AgentWatch.lnk").exists(),
        "start_menu_path": str(start_menu / "AgentWatch.lnk"),
    }


def _create_macos_app_bundle(location: str = "desktop", accent_color: str = "#5eead4") -> tuple[bool, str]:
    loc = (location or "desktop").strip().lower()
    desktop, apps_dir = _resolve_macos_folders()
    if loc == "desktop":
        app_bundle = desktop / "AgentWatch.app"
        loc_label = "桌面"
    elif loc in ("start_menu", "startmenu", "applications"):
        app_bundle = apps_dir / "AgentWatch.app"
        loc_label = "应用程序 (~/Applications)"
    else:
        return False, f"不支持的快捷方式位置: {location}"

    root = get_project_root()
    icns_src = ensure_brand_icns(root / "assets" / "agentwatch.icns", accent_color=accent_color, force=True)

    py_bin = root / ".venv" / "bin" / "python"
    if not py_bin.exists():
        py3 = root / ".venv" / "bin" / "python3"
        py_bin = py3 if py3.exists() else Path(sys.executable)

    try:
        contents = app_bundle / "Contents"
        macos_dir = contents / "MacOS"
        res_dir = contents / "Resources"
        macos_dir.mkdir(parents=True, exist_ok=True)
        res_dir.mkdir(parents=True, exist_ok=True)

        info_plist = {
            "CFBundleName": "AgentWatch",
            "CFBundleDisplayName": "AgentWatch",
            "CFBundleIdentifier": "com.agentwatch.desktop",
            "CFBundleVersion": "1.1.0",
            "CFBundleShortVersionString": "1.1.0",
            "CFBundleExecutable": "AgentWatch",
            "CFBundleIconFile": "AppIcon",
            "CFBundlePackageType": "APPL",
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": "12.0",
        }
        with open(contents / "Info.plist", "wb") as f:
            plistlib.dump(info_plist, f)

        shutil.copy2(icns_src, res_dir / "AppIcon.icns")

        launcher = macos_dir / "AgentWatch"
        script = (
            "#!/bin/bash\n"
            f"cd {shlex.quote(str(root))} || exit 1\n"
            "export PYTHONUTF8=1\n"
            f"exec {shlex.quote(str(py_bin))} -m agentwatch \"$@\"\n"
        )
        launcher.write_bytes(script.encode("utf-8"))
        try:
            launcher.chmod(launcher.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        except Exception:
            pass

        return True, f"已创建{loc_label}应用图标（AgentWatch.app）"
    except Exception as exc:
        logger.warning("macOS app bundle creation failed (%s): %s", loc, exc)
        return False, f"创建{loc_label}应用图标失败: {exc}"


def create_windows_shortcut(location: str = "desktop", accent_color: str = "#5eead4") -> tuple[bool, str]:
    """Create a native Windows .lnk shortcut or macOS .app bundle with the custom 03 Interlock icon."""
    sys_name = platform.system()
    if sys_name == "Darwin":
        return _create_macos_app_bundle(location=location, accent_color=accent_color)
    if sys_name != "Windows":
        return False, "仅支持 Windows 与 macOS 平台"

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
        win_kw = {"creationflags": subprocess.CREATE_NO_WINDOW} if hasattr(subprocess, "CREATE_NO_WINDOW") else {}
        res = subprocess.run(
            ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_script],
            capture_output=True,
            text=True,
            timeout=10,
            **win_kw,
        )
        if res.returncode != 0:
            err = (res.stderr or res.stdout or "").strip()[:160]
            logger.warning("Failed to create shortcut (%s): %s", loc, err)
            return False, f"创建{loc_label}快捷方式失败: {err or '未知错误'}"
        return True, f"已创建{loc_label}快捷方式（{target_lnk.name}）"
    except Exception as exc:
        logger.warning("Shortcut creation error: %s", exc)
        return False, f"创建{loc_label}快捷方式失败: {exc}"

from __future__ import annotations

import asyncio
import ctypes
import logging
import os
import platform
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from typing import Any

try:
    import pystray  # type: ignore
except Exception:  # pragma: no cover - optional on macOS
    pystray = None  # type: ignore
import uvicorn

from agentwatch.actions.windows_hotkeys import WindowsHotkeyManager
from agentwatch.actions.windows_shortcuts import get_ico_path
from agentwatch.core.branding import get_accent_theme, render_brand_icon, render_tray_gauge_icon
from agentwatch.core.models import ProviderStatus, ShutdownState
from agentwatch.server.app import AgentWatchRuntime, create_app

logger = logging.getLogger(__name__)


def _apply_native_rounded_corners(win: Any, radius_css: int = 16) -> None:
    """Clip a frameless Windows window to crisp native rounded corners (Win10 + Win11)."""
    if platform.system() != "Windows" or win is None:
        return
    try:
        hwnd = 0
        native = getattr(win, "native", None)
        if native is not None and hasattr(native, "Handle"):
            hwnd = int(native.Handle.ToInt64())
        if not hwnd:
            hwnd = int(ctypes.windll.user32.FindWindowW(None, str(getattr(win, "title", ""))))
        if not hwnd:
            return

        # Windows 11 (build >= 22000): native anti-aliased rounded corners via DWM
        build = getattr(sys.getwindowsversion(), "build", 0)
        if build >= 22000:
            pref = ctypes.c_int(2)  # DWMWCP_ROUND
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, 33, ctypes.byref(pref), ctypes.sizeof(pref)
            )
            return

        # Windows 10: clip physical window bounds to exact rounded rect region matching CSS radius
        class RECT(ctypes.Structure):
            _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long), ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

        rect = RECT()
        if not ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return
        w = rect.right - rect.left
        h = rect.bottom - rect.top
        # Never clip minimized or uninitialized tiny windows (allow 6px docked edge bar & 36px slim capsule)
        if ctypes.windll.user32.IsIconic(hwnd) or w < 80 or h < 4:
            return
        try:
            dpi = ctypes.windll.user32.GetDpiForWindow(hwnd)
            scale = max(1.0, dpi / 96.0) if dpi else 1.0
        except Exception:
            scale = 1.0
        diam = max(8, int(round(radius_css * 2 * scale)))
        hrgn = ctypes.windll.gdi32.CreateRoundRectRgn(0, 0, w + 1, h + 1, diam, diam)
        if hrgn:
            # Windows takes ownership of hrgn upon success; no DeleteObject needed
            ctypes.windll.user32.SetWindowRgn(hwnd, hrgn, True)
    except Exception as exc:
        logger.debug("Rounded corners skipped: %s", exc)


def _find_available_port(preferred: int) -> int:
    for p in (preferred, preferred + 1, preferred + 2, 0):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", p))
                return int(s.getsockname()[1])
            except OSError:
                continue
    return preferred


def _make_tray_icon(accent_color: str = "#5eead4"):
    return render_brand_icon(accent_color=accent_color, size=64)


def _apply_native_window_icon(win: Any, accent_color: str = "#5eead4") -> None:
    """Attach the custom 03 Interlock .ico to the native Windows taskbar & titlebar icon."""
    if platform.system() != "Windows" or win is None:
        return
    try:
        ico = get_ico_path(accent_color=accent_color, force_rebuild=False)
        hwnd = 0
        native = getattr(win, "native", None)
        if native is not None and hasattr(native, "Handle"):
            hwnd = int(native.Handle.ToInt64())
        if not hwnd:
            hwnd = int(ctypes.windll.user32.FindWindowW(None, str(getattr(win, "title", ""))))
        if not hwnd:
            return
        IMAGE_ICON = 1
        LR_LOADFROMFILE = 0x0010
        WM_SETICON = 0x0080
        hicon_big = ctypes.windll.user32.LoadImageW(None, str(ico), IMAGE_ICON, 48, 48, LR_LOADFROMFILE)
        hicon_small = ctypes.windll.user32.LoadImageW(None, str(ico), IMAGE_ICON, 16, 16, LR_LOADFROMFILE)
        if hicon_big:
            ctypes.windll.user32.SendMessageW(hwnd, WM_SETICON, 1, hicon_big)
        if hicon_small:
            ctypes.windll.user32.SendMessageW(hwnd, WM_SETICON, 0, hicon_small)
    except Exception as exc:
        logger.debug("Window icon skipped: %s", exc)


HUD_WIDTH = 432
HUD_MODE_WIDTHS = {"minimal": 286, "standard": 432, "multi": 500}
HUD_COLLAPSED_H = 36
HUD_EXPANDED_H = 468
HUD_DOCK_W = 240
HUD_DOCK_H = 6


def _get_hwnd(win: Any) -> int:
    if platform.system() != "Windows" or win is None:
        return 0
    try:
        native = getattr(win, "native", None)
        if native is not None and hasattr(native, "Handle"):
            return int(native.Handle.ToInt64())
        return int(ctypes.windll.user32.FindWindowW(None, str(getattr(win, "title", ""))))
    except Exception:
        return 0


def _apply_hud_click_through(win: Any, enabled: bool) -> None:
    """Toggle Windows WS_EX_TRANSPARENT click-through on the floating HUD window."""
    if platform.system() != "Windows" or win is None:
        return
    try:
        hwnd = _get_hwnd(win)
        if not hwnd:
            return
        GWL_EXSTYLE = -20
        WS_EX_LAYERED = 0x00080000
        WS_EX_TRANSPARENT = 0x00000020
        style = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        if enabled:
            new_style = style | WS_EX_LAYERED | WS_EX_TRANSPARENT
        else:
            new_style = style & ~WS_EX_TRANSPARENT
        if new_style != style:
            ctypes.windll.user32.SetWindowLongW(hwnd, GWL_EXSTYLE, new_style)
    except Exception as exc:
        logger.debug("HUD click-through toggle skipped: %s", exc)


def _is_foreground_fullscreen(exclude_hwnds: set[int]) -> bool:
    """Detect fullscreen games / videos on Windows so the floating HUD auto-hides."""
    if platform.system() != "Windows":
        return False
    try:
        user32 = ctypes.windll.user32
        fg = int(user32.GetForegroundWindow() or 0)
        if not fg or fg in exclude_hwnds:
            return False
        # Skip desktop / taskbar shell windows
        cls_buf = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(fg, cls_buf, 64)
        if cls_buf.value in ("Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"):
            return False

        class RECT(ctypes.Structure):
            _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long), ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

        class MONITORINFO(ctypes.Structure):
            _fields_ = [("cbSize", ctypes.c_uint), ("rcMonitor", RECT), ("rcWork", RECT), ("dwFlags", ctypes.c_uint)]

        wrect = RECT()
        if not user32.GetWindowRect(fg, ctypes.byref(wrect)):
            return False
        hmon = user32.MonitorFromWindow(fg, 2)  # MONITOR_DEFAULTTONEAREST
        if not hmon:
            return False
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        if not user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
            return False
        mr = mi.rcMonitor
        return (
            wrect.left <= mr.left + 2
            and wrect.top <= mr.top + 2
            and wrect.right >= mr.right - 2
            and wrect.bottom >= mr.bottom - 2
        )
    except Exception:
        return False


def _monitor_key_for_point(x: int, y: int) -> str:
    """Build a stable monitor identifier for multi-monitor HUD position memory."""
    if platform.system() == "Windows":
        try:
            class POINT(ctypes.Structure):
                _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

            class RECT(ctypes.Structure):
                _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long), ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

            class MONITORINFO(ctypes.Structure):
                _fields_ = [("cbSize", ctypes.c_uint), ("rcMonitor", RECT), ("rcWork", RECT), ("dwFlags", ctypes.c_uint)]

            user32 = ctypes.windll.user32
            hmon = user32.MonitorFromPoint(POINT(x, y), 2)
            if hmon:
                mi = MONITORINFO()
                mi.cbSize = ctypes.sizeof(MONITORINFO)
                if user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
                    mr = mi.rcMonitor
                    return f"{mr.left},{mr.top},{mr.right - mr.left}x{mr.bottom - mr.top}"
        except Exception:
            pass
    return "primary"


def _escape_applescript_str(text: str) -> str:
    return (text or "").replace("\\", "\\\\").replace('"', '\\"').replace("\r", " ").replace("\n", " ")


def _send_macos_notification(title: str, message: str) -> None:
    """Deliver a native macOS Notification Center banner via osascript (no extra dependencies)."""
    if platform.system() != "Darwin":
        return
    t = _escape_applescript_str((title or "AgentWatch")[:64])
    m = _escape_applescript_str((message or "")[:240])
    try:
        subprocess.Popen(
            ["osascript", "-e", f'display notification "{m}" with title "{t}"'],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except Exception as exc:
        logger.debug("macOS notification skipped: %s", exc)


class DesktopApp:
    """Runs the local FastAPI engine, native desktop shell (Windows/macOS), tray/notifications, and topbar HUD."""

    def __init__(self, web_only: bool = False, start_minimized: bool = False) -> None:
        self.web_only = web_only
        self.start_minimized = start_minimized
        self.runtime = AgentWatchRuntime()
        self.port = _find_available_port(self.runtime.config_manager.config.port)
        self.url = f"http://127.0.0.1:{self.port}"
        self._window: Any = None
        self._window_visible: bool = not start_minimized
        self._hud_window: Any = None
        self._hud_visible: bool = bool(self.runtime.config_manager.config.mini_hud_enabled)
        self._hud_expanded: bool = False
        self._hud_docked: bool = False
        self._hud_hidden_by_fullscreen: bool = False
        self._hud_restored_pos: tuple[int, int] = (24, 4)
        self._hud_save_timer: threading.Timer | None = None
        self._hotkeys = WindowsHotkeyManager()
        self._tray: pystray.Icon | None = None
        self._uvicorn_server: uvicorn.Server | None = None
        self._server_loop: asyncio.AbstractEventLoop | None = None
        self._exiting = threading.Event()
        self._last_icon_sig: Any = None

        self.runtime.window_callbacks = {
            "minimize": self._minimize_window,
            "close": self._close_or_hide_window,
            "show": self._show_window,
            "quit": self.quit_app,
            "hud_show": self._show_hud,
            "hud_hide": self._hide_hud,
            "hud_toggle": self._toggle_hud_from_tray,
            "hud_expand": self._expand_hud,
            "hud_collapse": self._collapse_hud,
            "hud_dock": self._dock_hud,
            "hud_undock": self._undock_hud,
            "hud_dock_sync": self._sync_hud_dock_mode,
            "hud_style_sync": self._sync_hud_style,
            "theme_changed": self._on_theme_changed,
            "hotkeys_reload": self._reload_hotkeys,
        }
        self.runtime.guard.set_stall_alert_callback(self._on_stall_countdown)
        self.runtime.notifier.set_toast_callback(self._send_tray_toast)

    def _accent_color(self) -> str:
        return str(get_accent_theme(self.runtime.config_manager.config.accent_theme)["primary"])

    def _on_theme_changed(self) -> None:
        col = self._accent_color()
        try:
            get_ico_path(accent_color=col, force_rebuild=True)
            _apply_native_window_icon(self._window, col)
            self._last_icon_sig = None  # Force next tray sync to re-render with new style/accent
            if self._tray is not None and self.runtime.config_manager.config.tray_icon_style != "gauge":
                self._tray.icon = _make_tray_icon(col)
        except Exception:
            pass

    def _reload_hotkeys(self) -> None:
        try:
            cfg = self.runtime.config_manager.config.hotkeys
            self._hotkeys.apply(
                cfg,
                {
                    "toggle_window": self._toggle_window_visibility,
                    "toggle_hud": self._toggle_hud_from_tray,
                    "toggle_shutdown": self._toggle_shutdown_from_tray,
                },
            )
        except Exception as exc:
            logger.debug("Hotkey reload failed: %s", exc)

    def _toggle_window_visibility(self) -> None:
        if self._window is None:
            self._show_window()
            return
        if self._window_visible:
            try:
                self._window.hide()
                self._window_visible = False
                return
            except Exception:
                pass
        self._show_window()

    def _send_tray_toast(self, title: str, message: str) -> None:
        if platform.system() == "Darwin":
            _send_macos_notification(title, message)
            return
        if self._tray is None:
            return
        try:
            self._tray.notify((message or "")[:240], (title or "AgentWatch")[:64])
        except Exception as exc:
            logger.debug("Tray toast skipped: %s", exc)

    def _on_hud_moved(self, *args: Any) -> None:
        """Persist user-dragged topbar capsule position with an 800ms debounce."""
        if not self._hud_visible or self._hud_window is None or self._hud_docked:
            return
        try:
            if len(args) >= 2 and isinstance(args[0], (int, float)) and isinstance(args[1], (int, float)):
                x, y = int(args[0]), int(args[1])
            else:
                x, y = int(self._hud_window.x), int(self._hud_window.y)
        except Exception:
            return
        if x < -2000 or y < -2000:
            return
        self._hud_restored_pos = (x, y)
        if self._hud_save_timer is not None:
            self._hud_save_timer.cancel()

        def _commit() -> None:
            try:
                mkey = _monitor_key_for_point(x, y)
                cur_map = dict(self.runtime.config_manager.config.hud.monitor_positions or {})
                cur_map[mkey] = [x, y]
                self.runtime.config_manager.update({
                    "hud_x": x,
                    "hud_y": y,
                    "hud": {"monitor_positions": cur_map},
                })
            except Exception:
                pass

        self._hud_save_timer = threading.Timer(0.8, _commit)
        self._hud_save_timer.daemon = True
        self._hud_save_timer.start()

    def _hud_collapsed_width(self) -> int:
        mode = getattr(self.runtime.config_manager.config.hud, "mode", "standard")
        return HUD_MODE_WIDTHS.get(mode, HUD_WIDTH)

    def _sync_hud_style(self) -> None:
        if self._hud_window is None:
            return
        hud_cfg = self.runtime.config_manager.config.hud
        _apply_hud_click_through(self._hud_window, bool(hud_cfg.click_through))
        if self._hud_visible and not self._hud_expanded and not self._hud_docked:
            try:
                w = self._hud_collapsed_width()
                self._hud_window.resize(w, HUD_COLLAPSED_H)
                _apply_native_rounded_corners(self._hud_window, radius_css=18)
            except Exception:
                pass

    def _hud_fullscreen_guard_loop(self) -> None:
        """Auto-hide HUD during fullscreen games/videos and release click-through when Alt is held."""
        while not self._exiting.is_set():
            try:
                if self._hud_window is not None and self._hud_visible:
                    hud_cfg = self.runtime.config_manager.config.hud
                    # Alt key temporarily unlocks click-through so user can drag or click the capsule
                    if hud_cfg.click_through and platform.system() == "Windows":
                        alt_down = bool(ctypes.windll.user32.GetAsyncKeyState(0x12) & 0x8000)
                        _apply_hud_click_through(self._hud_window, not alt_down)
                    if hud_cfg.hide_on_fullscreen:
                        excl = {_get_hwnd(self._hud_window), _get_hwnd(self._window)}
                        is_fs = _is_foreground_fullscreen(excl)
                        if is_fs and not self._hud_hidden_by_fullscreen:
                            self._hud_hidden_by_fullscreen = True
                            self._hud_window.hide()
                        elif not is_fs and self._hud_hidden_by_fullscreen:
                            self._hud_hidden_by_fullscreen = False
                            self._hud_window.show()
                            _apply_native_rounded_corners(self._hud_window, radius_css=self._hud_radius())
                    elif self._hud_hidden_by_fullscreen:
                        self._hud_hidden_by_fullscreen = False
                        self._hud_window.show()
            except Exception:
                pass
            self._exiting.wait(1.5)

    def _hud_radius(self) -> int:
        if self._hud_docked:
            return 3
        return 14 if self._hud_expanded else 18

    def _dock_hud(self) -> None:
        if self._hud_window is None or not self._hud_visible:
            return
        if not self._hud_docked:
            try:
                self._hud_restored_pos = (int(self._hud_window.x), int(self._hud_window.y))
            except Exception:
                pass
        self._hud_docked = True
        self._hud_expanded = False
        try:
            rx, _ry = self._hud_restored_pos
            dock_x = max(0, rx + (HUD_WIDTH - HUD_DOCK_W) // 2)
            dock_y = 28 if platform.system() == "Darwin" else 0
            self._hud_window.resize(HUD_DOCK_W, HUD_DOCK_H)
            self._hud_window.move(dock_x, dock_y)
            _apply_native_rounded_corners(self._hud_window, radius_css=3)
        except Exception:
            pass

    def _undock_hud(self) -> None:
        if self._hud_window is None or not self._hud_docked:
            return
        self._hud_docked = False
        try:
            rx, ry = self._hud_restored_pos
            min_y = 28 if platform.system() == "Darwin" else 4
            self._hud_window.move(max(0, rx), max(min_y, ry))
            self._hud_window.resize(self._hud_collapsed_width(), HUD_COLLAPSED_H)
            _apply_native_rounded_corners(self._hud_window, radius_css=18)
        except Exception:
            pass

    def _sync_hud_dock_mode(self) -> None:
        if not self._hud_visible:
            return
        if self.runtime.config_manager.config.hud_auto_dock:
            if not self._hud_expanded:
                self._dock_hud()
        else:
            self._undock_hud()

    def _expand_hud(self) -> None:
        if self._hud_window is None:
            return
        if self._hud_docked:
            self._undock_hud()
        self._hud_expanded = True
        try:
            self._hud_window.resize(max(HUD_WIDTH, self._hud_collapsed_width()), HUD_EXPANDED_H)
            _apply_native_rounded_corners(self._hud_window, radius_css=14)
            threading.Timer(
                0.08,
                lambda: _apply_native_rounded_corners(self._hud_window, radius_css=self._hud_radius()),
            ).start()
        except Exception:
            pass

    def _collapse_hud(self) -> None:
        if self._hud_window is None:
            return
        self._hud_expanded = False
        try:
            self._hud_window.resize(self._hud_collapsed_width(), HUD_COLLAPSED_H)
            _apply_native_rounded_corners(self._hud_window, radius_css=18)
            threading.Timer(
                0.08,
                lambda: _apply_native_rounded_corners(self._hud_window, radius_css=self._hud_radius()),
            ).start()
        except Exception:
            pass

    def _show_hud(self) -> None:
        self._hud_visible = True
        self._hud_expanded = False
        self._hud_hidden_by_fullscreen = False
        if self._hud_window is not None:
            try:
                self._hud_window.resize(self._hud_collapsed_width(), HUD_COLLAPSED_H)
                self._hud_window.show()
                _apply_hud_click_through(self._hud_window, bool(self.runtime.config_manager.config.hud.click_through))
                _apply_native_rounded_corners(self._hud_window, radius_css=18)
                threading.Timer(
                    0.15,
                    lambda: _apply_native_rounded_corners(self._hud_window, radius_css=self._hud_radius()),
                ).start()
            except Exception:
                pass

    def _hide_hud(self) -> None:
        self._hud_visible = False
        self._hud_expanded = False
        if self._hud_window is not None:
            try:
                self._hud_window.hide()
            except Exception:
                pass

    def _toggle_hud_from_tray(self, _icon=None, _item=None) -> None:
        target = not self._hud_visible
        self.runtime.config_manager.update({"mini_hud_enabled": target})
        if target:
            self._show_hud()
        else:
            self._hide_hud()

    def _on_stall_countdown(self, snap: Any) -> None:
        """Bring desktop window to front & fire tray alert on stall (200s) or deadline shutdown."""
        try:
            self._show_window()
        except Exception:
            pass
        ncfg = self.runtime.config_manager.config.notifications
        # Avoid duplicate Windows toast if NotificationDispatcher already handles this event
        event_key = "stall_detected" if getattr(snap, "trigger_reason", "stall") == "stall" else "shutdown_countdown"
        if ncfg.enabled and ncfg.windows_toast and event_key in (ncfg.events or []):
            return
        if self._tray is not None or platform.system() == "Darwin":
            try:
                reason = getattr(snap, "trigger_reason", "stall")
                secs = getattr(snap, "countdown_remaining_seconds", 200)
                if reason == "deadline":
                    dl = getattr(snap, "deadline_time", "")
                    self._send_tray_toast(
                        "AgentWatch · 兜底时间提醒",
                        f"已到达最晚兜底时间 {dl}，将于 {secs} 秒后执行电源动作（打开窗口可取消）",
                    )
                else:
                    names = "、".join(getattr(snap, "stalled_providers", []) or []) or "监控任务"
                    self._send_tray_toast(
                        "AgentWatch · 卡死关机预警",
                        f"检测到 {names} 疑似卡死，将于 {secs} 秒后自动关机（打开窗口可取消）",
                    )
            except Exception:
                pass

    def _minimize_window(self) -> None:
        if self._window is not None:
            try:
                self._window.minimize()
            except Exception:
                pass

    def _close_or_hide_window(self) -> None:
        if self.runtime.config_manager.config.minimize_to_tray and self._window is not None and self._tray is not None:
            try:
                self._window.hide()
                self._window_visible = False
                return
            except Exception:
                pass
        self.quit_app()

    def _show_window(self) -> None:
        if self._window is not None:
            try:
                self._window.show()
                self._window.restore()
                self._window_visible = True
                # Pulse TopMost True->False to reliably bypass Windows foreground lock when revived from tray
                try:
                    self._window.on_top = True
                    self._window.on_top = False
                except Exception:
                    pass
                if platform.system() == "Windows":
                    try:
                        hwnd = 0
                        native = getattr(self._window, "native", None)
                        if native is not None and hasattr(native, "Handle"):
                            hwnd = int(native.Handle.ToInt64())
                        if not hwnd:
                            hwnd = int(ctypes.windll.user32.FindWindowW(None, "AgentWatch"))
                        if hwnd:
                            ctypes.windll.user32.ShowWindow(hwnd, 9)  # SW_RESTORE
                            ctypes.windll.user32.SetForegroundWindow(hwnd)
                    except Exception:
                        pass
                threading.Timer(
                    0.15,
                    lambda: _apply_native_rounded_corners(self._window, radius_css=12),
                ).start()
                return
            except Exception:
                pass
        self._open_edge_app_fallback()

    def _open_edge_app_fallback(self) -> None:
        if platform.system() == "Darwin":
            mac_candidates = [
                "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
                "/Applications/Chromium.app/Contents/MacOS/Chromium",
            ]
            for exe in mac_candidates:
                if os.path.exists(exe):
                    try:
                        subprocess.Popen([exe, f"--app={self.url}", "--window-size=1180,780"])
                        return
                    except Exception:
                        pass
            webbrowser.open(self.url)
            return

        candidates = [
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        ]
        for exe in candidates:
            if os.path.exists(exe):
                try:
                    subprocess.Popen([exe, f"--app={self.url}", "--window-size=1180,780"])
                    return
                except Exception:
                    pass
        webbrowser.open(self.url)

    def _start_server_thread(self) -> None:
        app = create_app(self.runtime, start_scheduler=True)
        cfg = uvicorn.Config(
            app,
            host="127.0.0.1",
            port=self.port,
            log_config=None,
            access_log=False,
        )
        self._uvicorn_server = uvicorn.Server(cfg)

        def _run() -> None:
            loop = asyncio.new_event_loop()
            self._server_loop = loop
            asyncio.set_event_loop(loop)
            try:
                loop.run_until_complete(self._uvicorn_server.serve())
            except Exception:
                logger.exception("Local server thread exited with error")
            finally:
                loop.close()

        t = threading.Thread(target=_run, name="agentwatch-server", daemon=True)
        t.start()

        # Wait until local server accepts connections
        deadline = time.time() + 10.0
        ready = False
        while time.time() < deadline:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                if s.connect_ex(("127.0.0.1", self.port)) == 0:
                    ready = True
                    break
            time.sleep(0.1)
        logger.info("Local API server ready=%s at %s", ready, self.url)

    def _toggle_shutdown_from_tray(self, _icon=None, _item=None) -> None:
        cur = self.runtime.guard.snapshot().enabled
        self.runtime.guard.set_enabled(not cur)
        if not cur:
            self.runtime.guard.evaluate(self.runtime.scheduler.activities)

    def _cancel_shutdown_from_tray(self, _icon=None, _item=None) -> None:
        self.runtime.scheduler.reset_stall_timers()
        self.runtime.guard.cancel_countdown()

    def _refresh_from_tray(self, _icon=None, _item=None) -> None:
        if self._server_loop and not self._server_loop.is_closed():
            asyncio.run_coroutine_threadsafe(self.runtime.scheduler.poll_activity_once(), self._server_loop)
            asyncio.run_coroutine_threadsafe(self.runtime.scheduler.poll_quota_once(), self._server_loop)

    def _toggle_hud_click_through_from_tray(self, _icon=None, _item=None) -> None:
        cur = bool(self.runtime.config_manager.config.hud.click_through)
        self.runtime.config_manager.update({"hud": {"click_through": not cur}})
        self._sync_hud_style()

    def _start_tray(self) -> None:
        # On macOS, AppKit/Cocoa requires UI loops on the main thread (owned by pywebview).
        # Skip background pystray on Darwin and rely on native Dock + Topbar Capsule HUD + Notification Center.
        if platform.system() == "Darwin" or pystray is None:
            logger.info("Skipping background pystray on %s (native Dock/HUD/Notification Center active)", platform.system())
            return
        menu = pystray.Menu(
            pystray.MenuItem("打开 AgentWatch", lambda i, it: self._show_window(), default=True),
            pystray.MenuItem(
                "迷你悬浮胶囊",
                self._toggle_hud_from_tray,
                checked=lambda _item: self._hud_visible,
            ),
            pystray.MenuItem(
                "胶囊鼠标穿透 (按住Alt可拖动)",
                self._toggle_hud_click_through_from_tray,
                checked=lambda _item: bool(self.runtime.config_manager.config.hud.click_through),
                visible=lambda _item: self._hud_visible,
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                "跑完自动关机",
                self._toggle_shutdown_from_tray,
                checked=lambda _item: self.runtime.guard.snapshot().enabled,
            ),
            pystray.MenuItem(
                "取消关机倒计时",
                self._cancel_shutdown_from_tray,
                visible=lambda _item: self.runtime.guard.snapshot().state == ShutdownState.COUNTDOWN,
            ),
            pystray.MenuItem("立即刷新", self._refresh_from_tray),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("退出", lambda i, it: self.quit_app()),
        )
        self._tray = pystray.Icon("AgentWatch", _make_tray_icon(self._accent_color()), "AgentWatch · 启动中", menu)
        threading.Thread(target=self._tray.run, name="agentwatch-tray", daemon=True).start()
        threading.Thread(target=self._tray_updater_loop, name="agentwatch-tray-sync", daemon=True).start()

    def _tray_updater_loop(self) -> None:
        while not self._exiting.is_set():
            try:
                if self._tray is not None:
                    acts = self.runtime.scheduler.activities
                    running = [a.display_name for a in acts.values() if a.status == ProviderStatus.RUNNING]
                    total_tps = sum(a.live_tps for a in acts.values())
                    sd = self.runtime.guard.snapshot()

                    if sd.state == ShutdownState.COUNTDOWN:
                        color = "#f5b14c"
                        if sd.trigger_reason == "stall":
                            title = f"AgentWatch · 任务疑似卡死 · {sd.countdown_remaining_seconds}s 后关机"
                        else:
                            title = f"AgentWatch · {sd.countdown_remaining_seconds}s 后关机"
                    elif running:
                        color = self._accent_color()
                        title = f"AgentWatch · 运行中({len(running)}) · {total_tps:.1f} tok/s"
                    else:
                        color = "#7aa2ff"
                        title = "AgentWatch · 全部空闲" + (" (关机已开)" if sd.enabled else "")

                    self._tray.title = title[:120]
                    style = self.runtime.config_manager.config.tray_icon_style
                    if style == "gauge":
                        min_pct: int | None = None
                        warn_q = sd.state == ShutdownState.COUNTDOWN
                        for q in self.runtime.scheduler.quotas.values():
                            for b in q.buckets:
                                if b.remaining_percent is not None:
                                    p_int = int(round(b.remaining_percent))
                                    if min_pct is None or p_int < min_pct:
                                        min_pct = p_int
                                    if b.is_warning or b.will_exhaust_before_reset:
                                        warn_q = True
                        sig = ("gauge", min_pct, color, bool(running), warn_q)
                        if sig != self._last_icon_sig:
                            self._tray.icon = render_tray_gauge_icon(
                                percent=min_pct,
                                accent_color=color,
                                is_running=bool(running),
                                is_warn=warn_q,
                                size=64,
                            )
                            self._last_icon_sig = sig
                    else:
                        sig = ("brand", color)
                        if sig != self._last_icon_sig:
                            self._tray.icon = _make_tray_icon(color)
                            self._last_icon_sig = sig
            except Exception:
                pass
            self._exiting.wait(3.0)

    def quit_app(self) -> None:
        if self._exiting.is_set():
            return
        self._exiting.set()
        try:
            self._hotkeys.stop()
        except Exception:
            pass
        if self._hud_save_timer is not None:
            try:
                self._hud_save_timer.cancel()
            except Exception:
                pass
        try:
            if self.runtime.guard.snapshot().state == ShutdownState.COUNTDOWN:
                self.runtime.guard.cancel_countdown()
        except Exception:
            pass
        self.runtime.power.set_keep_awake(False)
        if self._tray is not None:
            try:
                self._tray.stop()
            except Exception:
                pass
        if self._hud_window is not None:
            try:
                self._hud_window.destroy()
            except Exception:
                pass
        if self._window is not None:
            try:
                self._window.destroy()
            except Exception:
                pass
        if self._uvicorn_server is not None:
            self._uvicorn_server.should_exit = True

    def run(self) -> None:
        # Single-instance check: if AgentWatch is already running, bring its window to front.
        if not self.web_only:
            pref_port = self.runtime.config_manager.config.port
            if self.port != pref_port:
                try:
                    import urllib.request

                    req = urllib.request.Request(
                        f"http://127.0.0.1:{pref_port}/api/v1/window/show",
                        method="POST",
                    )
                    with urllib.request.urlopen(req, timeout=1.5):
                        logger.info("Existing AgentWatch instance focused on port %s", pref_port)
                        return
                except Exception:
                    pass

        self._start_server_thread()

        if self.web_only:
            print(f"AgentWatch running at {self.url} (Ctrl+C to stop)")
            try:
                while not self._exiting.is_set():
                    time.sleep(0.5)
            except KeyboardInterrupt:
                self.quit_app()
            return

        self._start_tray()
        self._reload_hotkeys()

        try:
            import webview  # type: ignore

            logger.info("Launching pywebview desktop window at %s (minimized=%s)", self.url, self.start_minimized)
            self._window = webview.create_window(
                title="AgentWatch",
                url=self.url,
                width=1220,
                height=800,
                min_size=(900, 620),
                frameless=True,
                easy_drag=False,
                hidden=self.start_minimized,
                background_color="#0f1013",
            )
            # Optional floating always-on-top ultra-slim topbar capsule + expandable dropdown card
            is_mac = platform.system() == "Darwin"
            default_hud_y = 28 if is_mac else 4
            hud_x, hud_y = 24, default_hud_y
            screen_w, screen_h = 1536, 864
            try:
                screens = webview.screens
                if screens:
                    screen_w = max(640, int(screens[0].width))
                    screen_h = max(480, int(screens[0].height))
                    # Sit cleanly in the top titlebar empty space (or just below macOS menu bar)
                    hud_x = max(24, screen_w - HUD_WIDTH - (48 if is_mac else 176))
                    hud_y = default_hud_y
            except Exception:
                pass
            cfg_now = self.runtime.config_manager.config
            if cfg_now.hud_x is not None and cfg_now.hud_y is not None:
                hud_x = max(0, min(max(0, screen_w - HUD_WIDTH), int(cfg_now.hud_x)))
                hud_y = max(default_hud_y if is_mac else 0, min(max(0, screen_h - HUD_COLLAPSED_H), int(cfg_now.hud_y)))
            self._hud_restored_pos = (hud_x, hud_y)
            self._hud_window = webview.create_window(
                title="AgentWatch HUD",
                url=f"{self.url}/hud",
                width=self._hud_collapsed_width(),
                height=HUD_COLLAPSED_H,
                min_size=(200, 4),
                x=hud_x,
                y=hud_y,
                resizable=False,
                frameless=True,
                easy_drag=False,
                on_top=True,
                hidden=not self._hud_visible,
                background_color="#12141a",
            )
            self._hud_window.events.shown += lambda *_: (
                _apply_native_rounded_corners(self._hud_window, self._hud_radius()),
                _apply_hud_click_through(self._hud_window, bool(self.runtime.config_manager.config.hud.click_through)),
            )
            self._hud_window.events.loaded += lambda *_: (
                _apply_native_rounded_corners(self._hud_window, self._hud_radius()),
                _apply_hud_click_through(self._hud_window, bool(self.runtime.config_manager.config.hud.click_through)),
            )
            self._hud_window.events.resized += lambda *_: _apply_native_rounded_corners(self._hud_window, self._hud_radius())
            self._hud_window.events.moved += self._on_hud_moved
            threading.Thread(target=self._hud_fullscreen_guard_loop, name="agentwatch-hud-guard", daemon=True).start()
            self._window.events.shown += lambda *_: (
                _apply_native_rounded_corners(self._window, 12),
                _apply_native_window_icon(self._window, self._accent_color()),
            )
            self._window.events.resized += lambda *_: _apply_native_rounded_corners(self._window, 12)
            if platform.system() == "Windows":
                webview.start(gui="edgechromium")
            else:
                webview.start()
            logger.info("pywebview main loop exited")
        except Exception as exc:
            logger.exception("pywebview failed (%s), opening standalone Edge app window.", exc)
            self._open_edge_app_fallback()
            try:
                while not self._exiting.is_set():
                    time.sleep(0.5)
            except KeyboardInterrupt:
                pass
        finally:
            self.quit_app()

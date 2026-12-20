from __future__ import annotations

import ctypes
import logging
import platform
import threading
from ctypes import wintypes
from typing import Callable

from agentwatch.core.models import HotkeyConfig

logger = logging.getLogger(__name__)

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312
WM_QUIT = 0x0012


def parse_hotkey(spec: str) -> tuple[int, int] | None:
    """Parse human-readable shortcut string (e.g. 'Ctrl+Shift+A') into (modifiers, vk_code)."""
    raw = (spec or "").strip()
    if not raw:
        return None
    parts = [p.strip().upper() for p in raw.replace("-", "+").split("+") if p.strip()]
    if len(parts) < 2:
        return None

    mods = 0
    key_part = parts[-1]
    for m in parts[:-1]:
        if m in ("CTRL", "CONTROL"):
            mods |= MOD_CONTROL
        elif m == "SHIFT":
            mods |= MOD_SHIFT
        elif m == "ALT":
            mods |= MOD_ALT
        elif m in ("WIN", "META", "SUPER"):
            mods |= MOD_WIN
        else:
            return None

    if mods == 0:
        return None

    vk: int | None = None
    if len(key_part) == 1 and ("A" <= key_part <= "Z" or "0" <= key_part <= "9"):
        vk = ord(key_part)
    elif key_part.startswith("F") and key_part[1:].isdigit():
        num = int(key_part[1:])
        if 1 <= num <= 12:
            vk = 0x70 + (num - 1)
    elif key_part == "SPACE":
        vk = 0x20

    if vk is None:
        return None
    return mods | MOD_NOREPEAT, vk


class WindowsHotkeyManager:
    """Zero-dependency Win32 global hotkey listener running on a dedicated message thread."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._thread_id: int = 0
        self._registered: dict[str, bool] = {}

    @property
    def status(self) -> dict[str, bool]:
        with self._lock:
            return dict(self._registered)

    def stop(self) -> None:
        with self._lock:
            th = self._thread
            tid = self._thread_id
            self._thread = None
            self._thread_id = 0
            self._registered = {}
        if platform.system() == "Windows" and tid:
            try:
                ctypes.windll.user32.PostThreadMessageW(tid, WM_QUIT, 0, 0)
            except Exception:
                pass
        if th is not None and th.is_alive() and th is not threading.current_thread():
            th.join(timeout=1.5)

    def apply(
        self,
        cfg: HotkeyConfig,
        callbacks: dict[str, Callable[[], None]],
    ) -> dict[str, bool]:
        """Re-register configured hotkeys cleanly; returns per-action registration status."""
        self.stop()
        if platform.system() != "Windows" or not cfg.enabled:
            return {}

        specs = {
            "toggle_window": cfg.toggle_window,
            "toggle_hud": cfg.toggle_hud,
            "toggle_shutdown": cfg.toggle_shutdown,
        }
        parsed_entries: list[tuple[int, str, int, int, Callable[[], None]]] = []
        hk_id = 1
        for name, spec in specs.items():
            cb = callbacks.get(name)
            parsed = parse_hotkey(spec)
            if cb is not None and parsed is not None:
                parsed_entries.append((hk_id, name, parsed[0], parsed[1], cb))
                hk_id += 1

        if not parsed_entries:
            return {}

        ready_evt = threading.Event()
        reg_result: dict[str, bool] = {}

        def _loop() -> None:
            user32 = ctypes.windll.user32
            kernel32 = ctypes.windll.kernel32
            tid = int(kernel32.GetCurrentThreadId())
            active_ids: dict[int, Callable[[], None]] = {}

            # Force message queue creation before exposing thread id
            msg = wintypes.MSG()
            user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)

            for hid, name, mods, vk, cb in parsed_entries:
                ok = bool(user32.RegisterHotKey(None, hid, mods, vk))
                reg_result[name] = ok
                if ok:
                    active_ids[hid] = cb
                else:
                    logger.info("Global hotkey %s (%s) unavailable (may conflict)", name, specs.get(name))

            with self._lock:
                self._thread_id = tid
                self._registered = dict(reg_result)
            ready_evt.set()

            if not active_ids:
                return

            try:
                while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                    if msg.message == WM_HOTKEY:
                        cb = active_ids.get(int(msg.wParam))
                        if cb is not None:
                            try:
                                threading.Thread(target=cb, daemon=True).start()
                            except Exception:
                                pass
            finally:
                for hid in active_ids:
                    try:
                        user32.UnregisterHotKey(None, hid)
                    except Exception:
                        pass

        th = threading.Thread(target=_loop, name="agentwatch-hotkeys", daemon=True)
        with self._lock:
            self._thread = th
        th.start()
        ready_evt.wait(timeout=2.0)
        return dict(reg_result)

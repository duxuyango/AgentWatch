from __future__ import annotations

import ctypes
import logging
import os
import platform
import subprocess
from typing import Any

from agentwatch.core.interfaces import BaseAction

logger = logging.getLogger(__name__)

# Win32 SetThreadExecutionState flags
ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
WIN_ERROR_NO_SHUTDOWN_IN_PROGRESS = 1116


def _win_subprocess_kwargs() -> dict[str, Any]:
    """Return Windows-only CREATE_NO_WINDOW kwargs safely (never pass creationflags on macOS/Linux)."""
    if platform.system() == "Windows" and hasattr(subprocess, "CREATE_NO_WINDOW"):
        return {"creationflags": subprocess.CREATE_NO_WINDOW}
    return {}


class WindowsPowerController:
    """Cross-platform safe wrapper around Windows & macOS Keep-Awake, Shutdown, Sleep/Hibernate, and Cancel.

    Uses in-app countdown deferral on both Windows and macOS so crashing or exiting AgentWatch
    never leaves an orphaned OS-level shutdown timer behind. Actual OS power commands are only
    executed at countdown expiry after final safety verification, and every subprocess exit code
    is checked strictly.
    """

    def __init__(self) -> None:
        self._keep_awake = False
        self._caffeinate_proc: subprocess.Popen[Any] | None = None
        self._deferred_shutdown_armed = False
        self._os_shutdown_scheduled = False
        self.last_error: str | None = None

    @property
    def keep_awake_active(self) -> bool:
        return self._keep_awake

    def _stop_caffeinate(self) -> None:
        proc = self._caffeinate_proc
        self._caffeinate_proc = None
        if proc is None:
            return
        try:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=2.0)
                except Exception:
                    proc.kill()
        except Exception as exc:
            logger.debug("Stopping caffeinate failed: %s", exc)

    def set_keep_awake(self, enable: bool) -> bool:
        if enable == self._keep_awake:
            return self._keep_awake
        sys_name = platform.system()
        if sys_name == "Windows":
            try:
                flags = (ES_CONTINUOUS | ES_SYSTEM_REQUIRED) if enable else ES_CONTINUOUS
                ctypes.windll.kernel32.SetThreadExecutionState(flags)
            except Exception as exc:
                logger.warning("SetThreadExecutionState failed: %s", exc)
        elif sys_name == "Darwin":
            if enable:
                self._stop_caffeinate()
                try:
                    # -i prevents idle sleep, -s prevents system sleep on AC, -w binds lifetime to our PID
                    self._caffeinate_proc = subprocess.Popen(
                        ["caffeinate", "-i", "-s", "-w", str(os.getpid())],
                        stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                except Exception as exc:
                    logger.warning("macOS caffeinate failed: %s", exc)
            else:
                self._stop_caffeinate()
        self._keep_awake = enable
        return self._keep_awake

    def schedule_shutdown(self, seconds: int = 60, dry_run: bool = False) -> bool:
        """Arm an in-app deferred shutdown countdown without leaving an orphaned OS timer."""
        sys_name = platform.system()
        self.last_error = None
        if dry_run:
            logger.info("[Dry-Run] Would arm %s in-app shutdown countdown (%ss)", sys_name, seconds)
            return True
        if sys_name in ("Windows", "Darwin"):
            self._deferred_shutdown_armed = True
            logger.info("Armed %s in-app shutdown countdown (%ss)", sys_name, seconds)
            return True
        self.last_error = f"不支持的平台: {sys_name}"
        return False

    def execute_shutdown_now(self, dry_run: bool = False) -> bool:
        """Execute final OS shutdown after in-app countdown expiry & final safety verification."""
        sys_name = platform.system()
        self.last_error = None
        self._deferred_shutdown_armed = False
        if dry_run:
            logger.info("[Dry-Run] Would execute %s shutdown now", sys_name)
            return True
        if sys_name == "Windows":
            try:
                res = subprocess.run(
                    [
                        "shutdown",
                        "/s",
                        "/t",
                        "5",
                        "/c",
                        "AgentWatch: 监控任务已结束或疑似停滞，电脑即将关机。",
                    ],
                    capture_output=True,
                    text=True,
                    check=False,
                    **_win_subprocess_kwargs(),
                )
                if res.returncode == 0:
                    self._os_shutdown_scheduled = True
                    return True
                err = (res.stderr or res.stdout or "").strip() or f"exit code {res.returncode}"
                self.last_error = err
                logger.error("Windows shutdown failed (rc=%s): %s", res.returncode, err)
                return False
            except Exception as exc:
                self.last_error = str(exc)
                logger.error("Failed to execute Windows shutdown: %s", exc)
                return False
        if sys_name == "Darwin":
            try:
                res = subprocess.run(
                    ["osascript", "-e", 'tell application "System Events" to shut down'],
                    check=False,
                    capture_output=True,
                    text=True,
                    timeout=15,
                )
                if res.returncode == 0:
                    return True
                err = (res.stderr or res.stdout or "").strip() or f"exit code {res.returncode}"
                self.last_error = err
                logger.error("macOS shutdown failed (rc=%s): %s", res.returncode, err)
                return False
            except Exception as exc:
                self.last_error = str(exc)
                logger.error("Failed to execute macOS shutdown: %s", exc)
                return False
        self.last_error = f"不支持的平台: {sys_name}"
        return False

    def cancel_shutdown(self, dry_run: bool = False) -> bool:
        sys_name = platform.system()
        self.last_error = None
        self._deferred_shutdown_armed = False
        if dry_run:
            logger.info("[Dry-Run] Cancelled simulated shutdown")
            self._os_shutdown_scheduled = False
            return True
        if sys_name == "Windows":
            try:
                res = subprocess.run(
                    ["shutdown", "/a"],
                    capture_output=True,
                    text=True,
                    check=False,
                    **_win_subprocess_kwargs(),
                )
                if res.returncode == 0:
                    self._os_shutdown_scheduled = False
                    return True
                if res.returncode == WIN_ERROR_NO_SHUTDOWN_IN_PROGRESS and not self._os_shutdown_scheduled:
                    return True
                err = (res.stderr or res.stdout or "").strip() or f"exit code {res.returncode}"
                self.last_error = err
                logger.warning("Failed to cancel Windows shutdown (rc=%s): %s", res.returncode, err)
                return False
            except Exception as exc:
                self.last_error = str(exc)
                logger.warning("Failed to cancel Windows shutdown: %s", exc)
                return False
        if sys_name == "Darwin":
            logger.info("Cancelled armed macOS shutdown countdown")
            return True
        self.last_error = f"不支持的平台: {sys_name}"
        return False

    def trigger_hibernate(self, dry_run: bool = False) -> bool:
        sys_name = platform.system()
        self.last_error = None
        if dry_run:
            logger.info("[Dry-Run] Would trigger %s sleep/hibernate", sys_name)
            return True
        if sys_name == "Windows":
            try:
                res = subprocess.run(
                    ["shutdown", "/h"],
                    capture_output=True,
                    text=True,
                    check=False,
                    **_win_subprocess_kwargs(),
                )
                if res.returncode == 0:
                    return True
                err = (res.stderr or res.stdout or "").strip() or f"exit code {res.returncode}"
                self.last_error = err
                logger.error("Windows hibernate failed (rc=%s): %s", res.returncode, err)
                return False
            except Exception as exc:
                self.last_error = str(exc)
                logger.error("Failed to hibernate on Windows: %s", exc)
                return False
        if sys_name == "Darwin":
            try:
                res = subprocess.run(
                    ["pmset", "sleepnow"],
                    check=False,
                    capture_output=True,
                    text=True,
                    timeout=10,
                )
                if res.returncode == 0:
                    return True
                err = (res.stderr or res.stdout or "").strip() or f"exit code {res.returncode}"
                self.last_error = err
                logger.error("macOS sleepnow failed (rc=%s): %s", res.returncode, err)
                return False
            except Exception as exc:
                self.last_error = str(exc)
                logger.error("Failed to trigger macOS sleepnow: %s", exc)
                return False
        self.last_error = f"不支持的平台: {sys_name}"
        return False

    def run_post_command(self, command: str, dry_run: bool = False, timeout: int = 30) -> tuple[bool, str]:
        cmd = (command or "").strip()
        if not cmd:
            return True, ""
        if dry_run:
            logger.info("[Dry-Run] Would run post-run hook command: %s", cmd)
            return True, "演练跳过"
        try:
            res = subprocess.run(
                cmd,
                shell=True,
                capture_output=True,
                text=True,
                timeout=timeout,
                **_win_subprocess_kwargs(),
            )
            if res.returncode == 0:
                logger.info("Post-run command succeeded (rc=0)")
                return True, "已执行"
            logger.warning("Post-run command exited with rc=%s", res.returncode)
            return False, f"退出码 {res.returncode}"
        except subprocess.TimeoutExpired:
            logger.warning("Post-run command timed out after %ss", timeout)
            return False, "执行超时"
        except Exception as exc:
            logger.warning("Post-run command failed: %s", exc)
            return False, f"失败: {exc}"


# Cross-platform alias
SystemPowerController = WindowsPowerController


class WindowsShutdownAction(BaseAction):
    id = "windows_shutdown"
    display_name = "自动关机"

    def __init__(self, controller: WindowsPowerController) -> None:
        self.controller = controller

    async def execute(self, context: dict[str, Any]) -> bool:
        seconds = int(context.get("countdown_seconds", 60))
        dry_run = bool(context.get("dry_run", False))
        return self.controller.schedule_shutdown(seconds=seconds, dry_run=dry_run)


class WindowsHibernateAction(BaseAction):
    id = "windows_hibernate"
    display_name = "自动休眠 / 睡眠"

    def __init__(self, controller: WindowsPowerController) -> None:
        self.controller = controller

    async def execute(self, context: dict[str, Any]) -> bool:
        dry_run = bool(context.get("dry_run", False))
        return self.controller.trigger_hibernate(dry_run=dry_run)

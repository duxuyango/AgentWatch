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


def _win_subprocess_kwargs() -> dict[str, Any]:
    """Return Windows-only CREATE_NO_WINDOW kwargs safely (never pass creationflags on macOS/Linux)."""
    if platform.system() == "Windows" and hasattr(subprocess, "CREATE_NO_WINDOW"):
        return {"creationflags": subprocess.CREATE_NO_WINDOW}
    return {}


class WindowsPowerController:
    """Cross-platform safe wrapper around Windows & macOS Keep-Awake, Shutdown, Sleep/Hibernate, and Cancel."""

    def __init__(self) -> None:
        self._keep_awake = False
        self._caffeinate_proc: subprocess.Popen[Any] | None = None
        self._macos_shutdown_armed = False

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
        sys_name = platform.system()
        if dry_run:
            logger.info("[Dry-Run] Would schedule %s shutdown in %ss", sys_name, seconds)
            return True
        if sys_name == "Windows":
            try:
                subprocess.run(
                    [
                        "shutdown",
                        "/s",
                        "/t",
                        str(max(10, int(seconds))),
                        "/c",
                        f"AgentWatch: 监控任务已结束或疑似停滞，电脑将在 {seconds} 秒后关机。",
                    ],
                    check=False,
                    **_win_subprocess_kwargs(),
                )
                return True
            except Exception as exc:
                logger.error("Failed to schedule Windows shutdown: %s", exc)
                return False
        if sys_name == "Darwin":
            # On macOS, countdown is managed inside ShutdownGuard so cancellation never needs sudo;
            # execute_shutdown_now() triggers graceful System Events shutdown when countdown reaches 0.
            self._macos_shutdown_armed = True
            logger.info("Armed macOS graceful shutdown countdown (%ss)", seconds)
            return True
        return False

    def execute_shutdown_now(self, dry_run: bool = False) -> bool:
        """Execute immediate graceful shutdown on platforms where countdown is managed in-app (macOS)."""
        sys_name = platform.system()
        if sys_name != "Darwin":
            return True
        self._macos_shutdown_armed = False
        if dry_run:
            logger.info("[Dry-Run] Would execute macOS graceful shutdown via System Events")
            return True
        try:
            subprocess.run(
                ["osascript", "-e", 'tell application "System Events" to shut down'],
                check=False,
                capture_output=True,
                text=True,
                timeout=15,
            )
            return True
        except Exception as exc:
            logger.error("Failed to execute macOS shutdown: %s", exc)
            return False

    def cancel_shutdown(self, dry_run: bool = False) -> bool:
        sys_name = platform.system()
        if dry_run:
            logger.info("[Dry-Run] Cancelled simulated shutdown")
            self._macos_shutdown_armed = False
            return True
        if sys_name == "Windows":
            try:
                subprocess.run(
                    ["shutdown", "/a"],
                    check=False,
                    **_win_subprocess_kwargs(),
                )
                return True
            except Exception as exc:
                logger.warning("Failed to cancel Windows shutdown: %s", exc)
                return False
        if sys_name == "Darwin":
            self._macos_shutdown_armed = False
            logger.info("Cancelled armed macOS shutdown countdown")
            return True
        return False

    def trigger_hibernate(self, dry_run: bool = False) -> bool:
        sys_name = platform.system()
        if dry_run:
            logger.info("[Dry-Run] Would trigger %s sleep/hibernate", sys_name)
            return True
        if sys_name == "Windows":
            try:
                subprocess.run(
                    ["shutdown", "/h"],
                    check=False,
                    **_win_subprocess_kwargs(),
                )
                return True
            except Exception as exc:
                logger.error("Failed to hibernate on Windows: %s", exc)
                return False
        if sys_name == "Darwin":
            try:
                subprocess.run(
                    ["pmset", "sleepnow"],
                    check=False,
                    capture_output=True,
                    text=True,
                    timeout=10,
                )
                return True
            except Exception as exc:
                logger.error("Failed to trigger macOS sleepnow: %s", exc)
                return False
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

from __future__ import annotations

import ctypes
import logging
import platform
import subprocess
from typing import Any

from agentwatch.core.interfaces import BaseAction

logger = logging.getLogger(__name__)

# Win32 SetThreadExecutionState flags
ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001


class WindowsPowerController:
    """Safe wrapper around Windows Keep-Awake, Shutdown, Hibernate, and Cancel."""

    def __init__(self) -> None:
        self._keep_awake = False

    @property
    def keep_awake_active(self) -> bool:
        return self._keep_awake

    def set_keep_awake(self, enable: bool) -> bool:
        if enable == self._keep_awake:
            return self._keep_awake
        if platform.system() == "Windows":
            try:
                flags = (ES_CONTINUOUS | ES_SYSTEM_REQUIRED) if enable else ES_CONTINUOUS
                ctypes.windll.kernel32.SetThreadExecutionState(flags)
            except Exception as exc:
                logger.warning("SetThreadExecutionState failed: %s", exc)
        self._keep_awake = enable
        return self._keep_awake

    def schedule_shutdown(self, seconds: int = 60, dry_run: bool = False) -> bool:
        if dry_run:
            logger.info("[Dry-Run] Would schedule Windows shutdown in %ss", seconds)
            return True
        if platform.system() != "Windows":
            return False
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
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            return True
        except Exception as exc:
            logger.error("Failed to schedule shutdown: %s", exc)
            return False

    def cancel_shutdown(self, dry_run: bool = False) -> bool:
        if dry_run:
            logger.info("[Dry-Run] Cancelled simulated shutdown")
            return True
        if platform.system() != "Windows":
            return False
        try:
            subprocess.run(
                ["shutdown", "/a"],
                check=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            return True
        except Exception as exc:
            logger.warning("Failed to cancel shutdown: %s", exc)
            return False

    def trigger_hibernate(self, dry_run: bool = False) -> bool:
        if dry_run:
            logger.info("[Dry-Run] Would trigger Windows hibernate")
            return True
        if platform.system() != "Windows":
            return False
        try:
            subprocess.run(
                ["shutdown", "/h"],
                check=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            return True
        except Exception as exc:
            logger.error("Failed to hibernate: %s", exc)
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
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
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


class WindowsShutdownAction(BaseAction):
    id = "windows_shutdown"
    display_name = "Windows 自动关机"

    def __init__(self, controller: WindowsPowerController) -> None:
        self.controller = controller

    async def execute(self, context: dict[str, Any]) -> bool:
        seconds = int(context.get("countdown_seconds", 60))
        dry_run = bool(context.get("dry_run", False))
        return self.controller.schedule_shutdown(seconds=seconds, dry_run=dry_run)


class WindowsHibernateAction(BaseAction):
    id = "windows_hibernate"
    display_name = "Windows 自动休眠"

    def __init__(self, controller: WindowsPowerController) -> None:
        self.controller = controller

    async def execute(self, context: dict[str, Any]) -> bool:
        dry_run = bool(context.get("dry_run", False))
        return self.controller.trigger_hibernate(dry_run=dry_run)

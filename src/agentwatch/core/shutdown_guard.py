from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timedelta
from typing import Callable, Protocol

from .models import (
    ActivitySnapshot,
    ProviderStatus,
    ShutdownConfig,
    ShutdownSnapshot,
    ShutdownState,
)

logger = logging.getLogger(__name__)


def _compute_next_deadline_epoch(deadline_time: str, wall_now: float) -> float | None:
    try:
        parts = str(deadline_time or "").strip().split(":")
        if len(parts) != 2:
            return None
        hh, mm = int(parts[0]), int(parts[1])
        if not (0 <= hh <= 23 and 0 <= mm <= 59):
            return None
        dt = datetime.fromtimestamp(wall_now)
        target = dt.replace(hour=hh, minute=mm, second=0, microsecond=0)
        if target.timestamp() <= wall_now:
            target = target + timedelta(days=1)
        return target.timestamp()
    except Exception:
        return None


class PowerControllerProtocol(Protocol):
    @property
    def keep_awake_active(self) -> bool: ...
    def set_keep_awake(self, enable: bool) -> bool: ...
    def schedule_shutdown(self, seconds: int = 60, dry_run: bool = False) -> bool: ...
    def cancel_shutdown(self, dry_run: bool = False) -> bool: ...
    def trigger_hibernate(self, dry_run: bool = False) -> bool: ...


class ShutdownGuard:
    """Opt-in auto-shutdown, stall-guard, deadline-cap, and post-run hook state machine.

    When disabled (default), acts purely as a no-op (MONITOR_ONLY) — never touches
    power management or sleep settings. When enabled, guards running tasks with
    Keep-Awake, Fail-Safe error blocking, idle debouncing, stall detection
    (triggering a 200s cancellable shutdown popup), optional overnight deadline cap,
    and optional post-run hook command.
    """

    def __init__(self, power: PowerControllerProtocol, config: ShutdownConfig | None = None) -> None:
        self._power = power
        self._cfg = (config or ShutdownConfig()).model_copy(deep=True)
        self._cfg.enabled = False  # Always start in pure monitor mode
        self._state = ShutdownState.MONITOR_ONLY
        self._debounce_started_at: float | None = None
        self._countdown_started_at: float | None = None
        self._active_countdown_seconds: int = self._cfg.countdown_seconds
        self._effective_action_mode: str = self._cfg.action_mode
        self._trigger_reason: str | None = None
        self._stalled_providers: list[str] = []
        self._blocked_reason: str | None = None
        self._deadline_target_epoch: float | None = None
        self._armed_at_wall: float | None = None
        self._busy_reasons: list[str] = []
        self._post_run_status: str | None = None
        self._on_stall_countdown: Callable[[ShutdownSnapshot], None] | None = None
        self._on_guard_event: Callable[[str, str, str, str], None] | None = None
        self._lock = threading.RLock()

    def set_stall_alert_callback(self, cb: Callable[[ShutdownSnapshot], None] | None) -> None:
        with self._lock:
            self._on_stall_countdown = cb

    def set_event_callback(self, cb: Callable[[str, str, str, str], None] | None) -> None:
        with self._lock:
            self._on_guard_event = cb

    def _emit_events(self, events: list[tuple[str, str, str, str]]) -> None:
        cb = self._on_guard_event
        if cb is None or not events:
            return
        for event_type, title, detail, level in events:
            try:
                cb(event_type, title, detail, level)
            except Exception as exc:
                logger.warning("Guard event callback failed: %s", exc)

    def _refresh_deadline_unlocked(self, wall_now: float | None = None) -> None:
        if self._cfg.enabled and self._cfg.deadline_enabled:
            self._deadline_target_epoch = _compute_next_deadline_epoch(
                self._cfg.deadline_time,
                wall_now if wall_now is not None else time.time(),
            )
        else:
            self._deadline_target_epoch = None

    def _dispatch_post_run_hook_unlocked(self) -> None:
        cmd = (self._cfg.post_run_command or "").strip()
        if not cmd:
            self._post_run_status = None
            return
        runner = getattr(self._power, "run_post_command", None)
        if runner is None:
            return
        dry = self._cfg.dry_run
        if dry or getattr(self._power, "sync_post_hook", False):
            ok, status = runner(cmd, dry_run=dry)
            self._post_run_status = status
            cb = self._on_guard_event
            if cb is not None:
                try:
                    cb("post_run_hook", "收尾命令已执行", f"{cmd} → {status}", "info" if ok else "warning")
                except Exception:
                    pass
            return
        self._post_run_status = "执行中..."

        def _bg() -> None:
            try:
                ok, st = runner(cmd, dry_run=False)
                with self._lock:
                    self._post_run_status = st
                    cb = self._on_guard_event
                if cb is not None:
                    try:
                        cb("post_run_hook", "收尾命令已执行", f"{cmd} → {st}", "info" if ok else "warning")
                    except Exception:
                        pass
            except Exception as exc:
                with self._lock:
                    self._post_run_status = f"失败: {exc}"
                    cb = self._on_guard_event
                if cb is not None:
                    try:
                        cb("post_run_hook", "收尾命令异常", f"{cmd} → {exc}", "warning")
                    except Exception:
                        pass

        threading.Thread(target=_bg, name="agentwatch-post-hook", daemon=True).start()

    def configure(self, config: ShutdownConfig, wall_now: float | None = None) -> ShutdownSnapshot:
        pending_events: list[tuple[str, str, str, str]] = []
        with self._lock:
            was_enabled = self._cfg.enabled
            old_deadline = (self._cfg.deadline_enabled, self._cfg.deadline_time)
            old_pin = (self._cfg.pinned_session_id or "").strip()
            old_ignored = sorted({s.strip() for s in (self._cfg.ignored_sessions or []) if s and s.strip()})
            self._cfg = config.model_copy(deep=True)
            new_pin = (self._cfg.pinned_session_id or "").strip()
            new_ignored = sorted({s.strip() for s in (self._cfg.ignored_sessions or []) if s and s.strip()})
            self._cfg.pinned_session_id = new_pin
            self._cfg.ignored_sessions = new_ignored

            if not self._cfg.enabled:
                if self._state == ShutdownState.COUNTDOWN:
                    self._power.cancel_shutdown(dry_run=self._cfg.dry_run)
                self._power.set_keep_awake(False)
                self._state = ShutdownState.MONITOR_ONLY
                self._debounce_started_at = None
                self._countdown_started_at = None
                self._trigger_reason = None
                self._blocked_reason = None
                self._deadline_target_epoch = None
                self._armed_at_wall = None
                self._busy_reasons = []
                self._post_run_status = None
                if was_enabled:
                    pending_events.append(("disarmed", "已关闭自动关机护航", "已切回纯监控模式并解除系统防休眠", "info"))
            elif not was_enabled and self._cfg.enabled:
                self._state = ShutdownState.ARMED
                self._debounce_started_at = None
                self._countdown_started_at = None
                self._trigger_reason = None
                self._blocked_reason = None
                self._armed_at_wall = wall_now if wall_now is not None else time.time()
                self._post_run_status = None
                self._refresh_deadline_unlocked(wall_now=wall_now)
                scope = f"单会话盯防 {new_pin[:8]}" if new_pin else f"监控 {len(self._cfg.watched_providers)} 个工具"
                if new_ignored and not new_pin:
                    scope += f"（排除 {len(new_ignored)} 个会话）"
                pending_events.append((
                    "armed",
                    "已开启自动关机护航",
                    f"{scope} · 空闲 {self._cfg.idle_debounce_minutes}m · 模式 {self._cfg.action_mode}",
                    "info",
                ))
            elif old_deadline != (self._cfg.deadline_enabled, self._cfg.deadline_time):
                self._refresh_deadline_unlocked(wall_now=wall_now)

            if old_pin != new_pin or old_ignored != new_ignored:
                if new_pin:
                    detail = f"仅盯防会话 {new_pin[:12]}"
                elif new_ignored:
                    detail = f"已排除 {len(new_ignored)} 个会话不阻塞关机"
                else:
                    detail = "已清除单会话盯防/排除规则，恢复监控全部会话"
                pending_events.append(("session_rule", "已更新单会话护航规则", detail, "info"))

            snap = self.snapshot(wall_now=wall_now)
        self._emit_events(pending_events)
        return snap

    def set_enabled(self, enabled: bool, wall_now: float | None = None) -> ShutdownSnapshot:
        with self._lock:
            cfg = self._cfg.model_copy(deep=True)
            cfg.enabled = enabled
        return self.configure(cfg, wall_now=wall_now)

    def cancel_countdown(self) -> ShutdownSnapshot:
        pending_events: list[tuple[str, str, str, str]] = []
        with self._lock:
            prev_reason = self._trigger_reason
            was_countdown = self._state == ShutdownState.COUNTDOWN
            cancel_ok = True
            if was_countdown:
                cancel_ok = self._power.cancel_shutdown(dry_run=self._cfg.dry_run) is not False
            self._power.set_keep_awake(False)
            self._cfg.enabled = False
            self._state = ShutdownState.MONITOR_ONLY
            self._debounce_started_at = None
            self._countdown_started_at = None
            self._trigger_reason = None
            self._blocked_reason = (
                None
                if cancel_ok
                else f"取消系统关机命令失败（{getattr(self._power, 'last_error', '') or '请手动执行 shutdown /a 检查'}）"
            )
            self._deadline_target_epoch = None
            self._armed_at_wall = None
            self._busy_reasons = []
            self._post_run_status = None
            if was_countdown:
                reason_map = {"stall": "卡死预警", "deadline": "兜底时间", "idle": "任务空闲"}
                if cancel_ok:
                    pending_events.append((
                        "countdown_cancelled",
                        "已手动取消关机倒计时",
                        f"原触发原因：{reason_map.get(prev_reason or '', '自动关机')}，已切回纯监控模式",
                        "info",
                    ))
                else:
                    pending_events.append((
                        "cancel_failed",
                        "取消系统关机命令返回失败",
                        self._blocked_reason or "请立即在终端检查并手动执行 shutdown /a",
                        "danger",
                    ))
            snap = self.snapshot()
        self._emit_events(pending_events)
        return snap

    def snooze_stall(self) -> ShutdownSnapshot:
        """Abort an active stall countdown while staying ARMED for another stall window."""
        pending_events: list[tuple[str, str, str, str]] = []
        with self._lock:
            prev_stalled = list(self._stalled_providers)
            if self._state == ShutdownState.COUNTDOWN:
                self._power.cancel_shutdown(dry_run=self._cfg.dry_run)
            if self._cfg.enabled:
                self._state = ShutdownState.ARMED
                self._power.set_keep_awake(True)
            else:
                self._state = ShutdownState.MONITOR_ONLY
                self._power.set_keep_awake(False)
            self._debounce_started_at = None
            self._countdown_started_at = None
            self._trigger_reason = None
            self._stalled_providers = []
            self._blocked_reason = None
            self._post_run_status = None
            names = "、".join(prev_stalled) or "当前任务"
            pending_events.append((
                "stall_snoozed",
                "已延后卡死检测",
                f"继续等待 {names}，重新计时 {self._cfg.stall_threshold_minutes} 分钟",
                "info",
            ))
            snap = self.snapshot()
        self._emit_events(pending_events)
        return snap

    def evaluate(
        self,
        activities: dict[str, ActivitySnapshot],
        now: float | None = None,
        wall_now: float | None = None,
        system_busy_reasons: list[str] | None = None,
    ) -> ShutdownSnapshot:
        ts = now if now is not None else time.monotonic()
        wall_ts = wall_now if wall_now is not None else time.time()
        alert_cb: Callable[[ShutdownSnapshot], None] | None = None
        alert_snap: ShutdownSnapshot | None = None
        pending_events: list[tuple[str, str, str, str]] = []
        sys_busy = [r for r in (system_busy_reasons or []) if r]

        with self._lock:
            prev_state = self._state
            self._busy_reasons = list(sys_busy)
            watched = self._cfg.watched_providers or list(activities.keys())
            pinned_id = (self._cfg.pinned_session_id or "").strip()
            ignored_set = {s.strip() for s in (self._cfg.ignored_sessions or []) if s and s.strip()}

            healthy_running_names: list[str] = []
            stalled_names: list[str] = []
            error_names: list[str] = []
            stale_names: list[str] = []
            stale_limit_sec = 300.0

            if pinned_id:
                for pid in watched:
                    snap = activities.get(pid)
                    if snap is None:
                        continue
                    if snap.status == ProviderStatus.ERROR:
                        error_names.append(snap.display_name or pid)
                    elif snap.updated_at > 0 and (wall_ts - snap.updated_at) > stale_limit_sec:
                        stale_names.append(snap.display_name or pid)
                for pid, snap in activities.items():
                    if snap.status not in (ProviderStatus.RUNNING, ProviderStatus.WAITING):
                        continue
                    matched = [t for t in snap.active_tasks if t.session_id == pinned_id]
                    if not matched:
                        continue
                    t0 = matched[0]
                    label = f"{snap.display_name or pid} ({t0.title or t0.project_name or pinned_id[:8]})"
                    if snap.status == ProviderStatus.WAITING:
                        healthy_running_names.append(f"{label} · {snap.waiting_reason or '等待用户确认'}")
                    elif snap.is_stalled and self._cfg.stall_enabled:
                        stalled_names.append(label)
                    else:
                        healthy_running_names.append(label)
            else:
                for pid in watched:
                    snap = activities.get(pid)
                    if snap is None:
                        continue
                    if snap.status == ProviderStatus.ERROR:
                        error_names.append(snap.display_name or pid)
                        continue
                    if snap.updated_at > 0 and (wall_ts - snap.updated_at) > stale_limit_sec:
                        stale_names.append(snap.display_name or pid)
                    if snap.status == ProviderStatus.WAITING:
                        if ignored_set and snap.active_tasks:
                            effective_tasks = [t for t in snap.active_tasks if t.session_id not in ignored_set]
                            if not effective_tasks:
                                continue
                        w_label = f"{snap.display_name or pid} ({snap.waiting_reason or '等待用户确认'})"
                        healthy_running_names.append(w_label)
                        if w_label not in self._busy_reasons:
                            self._busy_reasons.append(w_label)
                    elif snap.status == ProviderStatus.RUNNING:
                        if ignored_set and snap.active_tasks:
                            effective_tasks = [t for t in snap.active_tasks if t.session_id not in ignored_set]
                            if not effective_tasks:
                                continue
                        if snap.is_stalled and self._cfg.stall_enabled:
                            stalled_names.append(snap.display_name or pid)
                        else:
                            healthy_running_names.append(snap.display_name or pid)

            self._stalled_providers = list(stalled_names)
            effective_healthy = list(healthy_running_names) + list(sys_busy)

            if not self._cfg.enabled:
                self._power.set_keep_awake(False)
                self._state = ShutdownState.MONITOR_ONLY
                self._debounce_started_at = None
                self._countdown_started_at = None
                self._trigger_reason = None
                self._blocked_reason = None
                return self.snapshot(ts, wall_now=wall_ts)

            # Active countdown handling
            if self._state == ShutdownState.COUNTDOWN:
                # Fail-Safe during active countdown: abort immediately if any watched probe errors
                # or all watched telemetry snapshots went stale (except explicit deadline override).
                fail_safe_block = (
                    self._cfg.fail_safe
                    and self._trigger_reason != "deadline"
                    and (bool(error_names) or bool(stale_names))
                )
                # Deadline countdown is never auto-aborted by running tasks (only manual cancel)
                should_abort = False
                if self._trigger_reason == "stall":
                    should_abort = bool(effective_healthy)
                elif self._trigger_reason == "idle":
                    should_abort = bool(effective_healthy or stalled_names)

                if fail_safe_block:
                    cancel_ok = self._power.cancel_shutdown(dry_run=self._cfg.dry_run) is not False
                    self._power.set_keep_awake(True)
                    self._state = ShutdownState.BLOCKED
                    self._debounce_started_at = None
                    self._countdown_started_at = None
                    self._trigger_reason = None
                    self._post_run_status = None
                    if error_names:
                        reason = f"倒计时期间监测异常，已中止关机: {', '.join(error_names)}"
                    else:
                        reason = f"监控数据超时未更新，已暂停关机: {', '.join(stale_names)}"
                    if not cancel_ok:
                        reason += "（警告：取消系统关机命令失败，请手动执行 shutdown /a）"
                    self._blocked_reason = reason
                    pending_events.append((
                        "blocked",
                        "倒计时期间异常，已中止自动关机",
                        reason,
                        "danger" if not cancel_ok else "warning",
                    ))
                    snap_out = self.snapshot(ts, wall_now=wall_ts)
                elif should_abort:
                    prev_reason = self._trigger_reason
                    cancel_ok = self._power.cancel_shutdown(dry_run=self._cfg.dry_run) is not False
                    self._power.set_keep_awake(True)
                    self._state = ShutdownState.ARMED
                    self._debounce_started_at = None
                    self._countdown_started_at = None
                    self._trigger_reason = None
                    self._blocked_reason = (
                        None if cancel_ok else "警告：取消系统关机命令失败，请手动执行 shutdown /a"
                    )
                    self._post_run_status = None
                    if not cancel_ok:
                        pending_events.append((
                            "cancel_failed",
                            "中止倒计时但系统取消关机失败",
                            self._blocked_reason or "请手动检查系统关机状态",
                            "danger",
                        ))
                    elif prev_reason == "stall":
                        pending_events.append((
                            "stall_recovered",
                            "任务恢复产出，已取消卡死关机",
                            f"恢复运行：{', '.join(effective_healthy)}",
                            "info",
                        ))
                    else:
                        pending_events.append((
                            "countdown_aborted",
                            "检测到任务或后台进程活跃，已中止倒计时",
                            f"当前活跃：{', '.join(effective_healthy or stalled_names)}",
                            "info",
                        ))
                    snap_out = self.snapshot(ts, wall_now=wall_ts)
                else:
                    elapsed = ts - (self._countdown_started_at or ts)
                    if elapsed >= self._active_countdown_seconds:
                        exec_ok = True
                        if self._effective_action_mode == "hibernate":
                            exec_ok = self._power.trigger_hibernate(dry_run=self._cfg.dry_run) is not False
                        elif self._effective_action_mode == "shutdown":
                            exec_now = getattr(self._power, "execute_shutdown_now", None)
                            if callable(exec_now):
                                exec_ok = exec_now(dry_run=self._cfg.dry_run) is not False
                        if exec_ok:
                            self._state = ShutdownState.EXECUTED
                            act_lbl = {"shutdown": "自动关机", "hibernate": "自动休眠", "notify": "桌面提醒"}.get(
                                self._effective_action_mode, "自动关机"
                            )
                            pending_events.append((
                                "action_executed",
                                f"已触发{act_lbl}",
                                f"原因：{self._trigger_reason or 'idle'}{'（演练模式）' if self._cfg.dry_run else ''}",
                                "danger",
                            ))
                        else:
                            err_detail = getattr(self._power, "last_error", None) or "系统电源命令返回非零退出码"
                            self._state = ShutdownState.BLOCKED
                            self._countdown_started_at = None
                            self._blocked_reason = f"电源动作执行失败: {err_detail}"
                            pending_events.append((
                                "action_failed",
                                "自动关机/休眠执行失败",
                                self._blocked_reason,
                                "danger",
                            ))
                    snap_out = self.snapshot(ts, wall_now=wall_ts)
            elif self._state == ShutdownState.EXECUTED:
                snap_out = self.snapshot(ts, wall_now=wall_ts)
            elif (
                self._cfg.deadline_enabled
                and self._deadline_target_epoch is not None
                and wall_ts >= self._deadline_target_epoch
            ):
                # Overnight Deadline Safety Cap (takes precedence even if a task is still looping)
                self._power.set_keep_awake(False)
                self._state = ShutdownState.COUNTDOWN
                self._trigger_reason = "deadline"
                self._effective_action_mode = self._cfg.deadline_action_mode
                self._active_countdown_seconds = self._cfg.countdown_seconds
                self._countdown_started_at = ts
                self._debounce_started_at = None
                self._dispatch_post_run_hook_unlocked()
                if self._effective_action_mode == "shutdown":
                    self._power.schedule_shutdown(
                        seconds=self._active_countdown_seconds,
                        dry_run=self._cfg.dry_run,
                    )
                pending_events.append((
                    "deadline_triggered",
                    f"已到达最晚兜底时间 {self._cfg.deadline_time}",
                    f"进入 {self._active_countdown_seconds}s 倒计时（模式：{self._effective_action_mode}）",
                    "warning",
                ))
                snap_out = self.snapshot(ts, wall_now=wall_ts)
                alert_snap = snap_out
                alert_cb = self._on_stall_countdown
            elif (error_names or stale_names) and self._cfg.fail_safe:
                # Fail-Safe: block shutdown when any watched provider probe errored or went stale
                self._state = ShutdownState.BLOCKED
                self._debounce_started_at = None
                self._trigger_reason = None
                if error_names:
                    self._blocked_reason = f"监测异常已暂停关机: {', '.join(error_names)}"
                else:
                    self._blocked_reason = f"监控数据超时未更新，已暂停关机: {', '.join(stale_names)}"
                self._power.set_keep_awake(True)
                if prev_state != ShutdownState.BLOCKED:
                    pending_events.append(("blocked", "探针异常或超时，已暂停自动关机", self._blocked_reason, "warning"))
                snap_out = self.snapshot(ts, wall_now=wall_ts)
            else:
                self._blocked_reason = None

                # Any healthy watched provider or watched background process/CPU active -> ARMED + Keep-Awake ON
                if effective_healthy:
                    self._state = ShutdownState.ARMED
                    self._debounce_started_at = None
                    self._trigger_reason = None
                    self._power.set_keep_awake(True)
                    snap_out = self.snapshot(ts, wall_now=wall_ts)
                elif stalled_names and self._cfg.stall_enabled:
                    # Stall Guard trigger: no healthy task running and >=1 watched task is stalled -> 200s popup shutdown!
                    self._power.set_keep_awake(False)
                    self._state = ShutdownState.COUNTDOWN
                    self._trigger_reason = "stall"
                    self._effective_action_mode = self._cfg.action_mode
                    self._active_countdown_seconds = self._cfg.stall_countdown_seconds
                    self._countdown_started_at = ts
                    self._debounce_started_at = None
                    self._dispatch_post_run_hook_unlocked()
                    if self._effective_action_mode == "shutdown":
                        self._power.schedule_shutdown(
                            seconds=self._active_countdown_seconds,
                            dry_run=self._cfg.dry_run,
                        )
                    pending_events.append((
                        "stall_detected",
                        "检测到任务疑似卡死",
                        f"{'、'.join(stalled_names)} 无新产出，已进入 {self._active_countdown_seconds}s 弹窗倒计时",
                        "warning",
                    ))
                    snap_out = self.snapshot(ts, wall_now=wall_ts)
                    alert_snap = snap_out
                    alert_cb = self._on_stall_countdown
                else:
                    # All watched providers idle/offline -> start or advance idle debounce
                    if self._debounce_started_at is None:
                        self._debounce_started_at = ts
                    self._state = ShutdownState.DEBOUNCING
                    self._power.set_keep_awake(True)

                    debounce_target = self._cfg.idle_debounce_minutes * 60
                    elapsed = ts - self._debounce_started_at
                    if elapsed >= debounce_target:
                        self._power.set_keep_awake(False)
                        self._state = ShutdownState.COUNTDOWN
                        self._trigger_reason = "idle"
                        self._effective_action_mode = self._cfg.action_mode
                        self._active_countdown_seconds = self._cfg.countdown_seconds
                        self._countdown_started_at = ts
                        self._dispatch_post_run_hook_unlocked()
                        if self._effective_action_mode == "shutdown":
                            self._power.schedule_shutdown(
                                seconds=self._active_countdown_seconds,
                                dry_run=self._cfg.dry_run,
                            )
                        pending_events.append((
                            "countdown_started",
                            "全部任务已结束，进入关机倒计时",
                            f"持续空闲 {self._cfg.idle_debounce_minutes} 分钟，{self._active_countdown_seconds}s 后执行",
                            "warning",
                        ))
                    snap_out = self.snapshot(ts, wall_now=wall_ts)

        self._emit_events(pending_events)
        if alert_cb is not None and alert_snap is not None:
            try:
                alert_cb(alert_snap)
            except Exception as exc:
                logger.warning("Alert callback failed: %s", exc)
        return snap_out

    def snapshot(self, now: float | None = None, wall_now: float | None = None) -> ShutdownSnapshot:
        ts = now if now is not None else time.monotonic()
        wall_ts = wall_now if wall_now is not None else time.time()
        with self._lock:
            debounce_target = self._cfg.idle_debounce_minutes * 60
            deb_elapsed = 0
            deb_remaining = 0
            cd_remaining = 0
            cd_total = (
                self._active_countdown_seconds
                if self._state == ShutdownState.COUNTDOWN
                else self._cfg.countdown_seconds
            )
            eff_action = (
                self._effective_action_mode
                if self._state in (ShutdownState.COUNTDOWN, ShutdownState.EXECUTED)
                else self._cfg.action_mode
            )
            dl_rem: int | None = None
            if self._cfg.enabled and self._cfg.deadline_enabled and self._deadline_target_epoch is not None:
                dl_rem = max(0, int(self._deadline_target_epoch - wall_ts))

            if self._state == ShutdownState.DEBOUNCING and self._debounce_started_at is not None:
                deb_elapsed = max(0, int(ts - self._debounce_started_at))
                deb_remaining = max(0, debounce_target - deb_elapsed)
            elif self._state == ShutdownState.COUNTDOWN and self._countdown_started_at is not None:
                cd_remaining = max(0, self._active_countdown_seconds - int(ts - self._countdown_started_at))

            action_label = {"shutdown": "自动关机", "hibernate": "自动休眠", "notify": "桌面提醒"}.get(
                eff_action, "自动关机"
            )
            if self._state == ShutdownState.MONITOR_ONLY:
                if self._stalled_providers and self._cfg.stall_enabled:
                    msg = f"纯监控模式 · 检测到疑似卡死: {', '.join(self._stalled_providers)}"
                else:
                    msg = "纯监控模式"
            elif self._state == ShutdownState.ARMED:
                scope_lbl = (
                    f"单会话盯防 {self._cfg.pinned_session_id[:8]}"
                    if self._cfg.pinned_session_id
                    else f"已守护 {len(self._cfg.watched_providers)} 个工具"
                )
                parts = [
                    scope_lbl,
                    f"空闲 {self._cfg.idle_debounce_minutes}m 后{action_label}",
                ]
                if self._cfg.ignored_sessions and not self._cfg.pinned_session_id:
                    parts.append(f"已排除 {len(self._cfg.ignored_sessions)} 个会话")
                if self._cfg.stall_enabled:
                    parts.append(f"卡死 {self._cfg.stall_threshold_minutes}m 弹窗 {self._cfg.stall_countdown_seconds}s")
                if self._cfg.deadline_enabled:
                    parts.append(f"最晚 {self._cfg.deadline_time} 兜底")
                if self._busy_reasons:
                    parts.append(f"暂缓关机（{self._busy_reasons[0]}）")
                parts.append("已防休眠")
                msg = " · ".join(parts)
            elif self._state == ShutdownState.DEBOUNCING:
                mins, secs = divmod(deb_remaining, 60)
                prefix = "盯防会话已结束" if self._cfg.pinned_session_id else "全部平台已空闲"
                msg = f"{prefix} · {mins:02d}:{secs:02d} 后进入{action_label}倒计时"
            elif self._state == ShutdownState.BLOCKED:
                msg = self._blocked_reason or "探针异常，已暂停自动关机"
            elif self._state == ShutdownState.COUNTDOWN:
                suffix = "（演练模式）" if self._cfg.dry_run else ""
                if self._trigger_reason == "stall":
                    names = "、".join(self._stalled_providers) or "监控任务"
                    msg = f"检测到 {names} 疑似卡死，将于 {cd_remaining} 秒后执行{action_label}{suffix}"
                elif self._trigger_reason == "deadline":
                    msg = f"已到达兜底时间 {self._cfg.deadline_time}，将于 {cd_remaining} 秒后执行{action_label}{suffix}"
                else:
                    msg = f"全部任务已结束，将于 {cd_remaining} 秒后执行{action_label}{suffix}"
            else:
                msg = f"已触发{action_label}"

            return ShutdownSnapshot(
                enabled=self._cfg.enabled,
                state=self._state,
                watched_providers=list(self._cfg.watched_providers),
                idle_debounce_minutes=self._cfg.idle_debounce_minutes,
                countdown_seconds=cd_total,
                action_mode=eff_action,
                dry_run=self._cfg.dry_run,
                keep_awake_active=self._power.keep_awake_active,
                debounce_elapsed_seconds=deb_elapsed,
                debounce_remaining_seconds=deb_remaining,
                countdown_remaining_seconds=cd_remaining,
                blocked_reason=self._blocked_reason,
                message=msg,
                stall_enabled=self._cfg.stall_enabled,
                stall_threshold_minutes=self._cfg.stall_threshold_minutes,
                stall_countdown_seconds=self._cfg.stall_countdown_seconds,
                trigger_reason=self._trigger_reason,
                stalled_providers=list(self._stalled_providers),
                deadline_enabled=self._cfg.deadline_enabled,
                deadline_time=self._cfg.deadline_time,
                deadline_action_mode=self._cfg.deadline_action_mode,
                deadline_remaining_seconds=dl_rem,
                post_run_command=self._cfg.post_run_command,
                post_run_status=self._post_run_status,
                ignored_sessions=list(self._cfg.ignored_sessions),
                pinned_session_id=self._cfg.pinned_session_id,
                watch_processes=list(self._cfg.watch_processes),
                cpu_guard_enabled=self._cfg.cpu_guard_enabled,
                cpu_guard_threshold=self._cfg.cpu_guard_threshold,
                busy_reasons=list(self._busy_reasons),
                armed_at_wall=self._armed_at_wall,
                send_run_report=self._cfg.send_run_report,
            )

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from typing import Any

from .config import ConfigManager
from .event_bus import EventBus
from .ledger import MetricsLedger
from .models import ActivitySnapshot, ProviderStatus, QuotaSnapshot, ShutdownSnapshot, ShutdownState
from .notifier import NotificationDispatcher
from .registry import PluginRegistry
from .shutdown_guard import ShutdownGuard
from .status_radar import ServiceStatusRadar
from .system_guard import SystemGuardMonitor

logger = logging.getLogger(__name__)


class MonitorScheduler:
    """Dual-frequency async scheduler (default 15s activity+telemetry, 100s quota)."""

    def __init__(
        self,
        config_manager: ConfigManager,
        registry: PluginRegistry,
        ledger: MetricsLedger,
        guard: ShutdownGuard,
        event_bus: EventBus,
        notifier: NotificationDispatcher | None = None,
        status_radar: ServiceStatusRadar | None = None,
    ) -> None:
        self.config_manager = config_manager
        self.registry = registry
        self.ledger = ledger
        self.guard = guard
        self.event_bus = event_bus
        self.notifier = notifier
        self.status_radar = status_radar or ServiceStatusRadar()

        self.activities: dict[str, ActivitySnapshot] = {}
        self.quotas: dict[str, QuotaSnapshot] = {}
        self.last_activity_poll: float = 0.0
        self.last_quota_poll: float = 0.0
        self.last_history_scan: float = 0.0
        self.system_guard = SystemGuardMonitor()
        self.last_system_guard: dict[str, Any] = {
            "busy": False,
            "reasons": [],
            "matched_processes": [],
            "cpu_percent": 0.0,
        }
        self._stall_trackers: dict[str, dict[str, Any]] = {}
        self._prev_guard_state: ShutdownState = ShutdownState.MONITOR_ONLY
        self._prev_guard_trigger: str | None = None

        self._tasks: list[asyncio.Task[Any]] = []
        self._stop_event = asyncio.Event()

    async def _maybe_notify_guard_transition(self, guard_snap: ShutdownSnapshot, now: float | None = None) -> None:
        prev_state = self._prev_guard_state
        prev_trigger = self._prev_guard_trigger
        self._prev_guard_state = guard_snap.state
        self._prev_guard_trigger = guard_snap.trigger_reason

        entered_countdown = guard_snap.state == ShutdownState.COUNTDOWN and (
            prev_state != ShutdownState.COUNTDOWN or prev_trigger != guard_snap.trigger_reason
        )
        if not entered_countdown:
            return

        ts_now = now if now is not None else time.time()
        reason = guard_snap.trigger_reason or "idle"
        report: dict[str, Any] | None = None
        try:
            report = self.ledger.generate_run_report(
                started_at=guard_snap.armed_at_wall,
                ended_at=ts_now,
                trigger_reason=reason,
                action_mode=guard_snap.action_mode,
                quotas=self.quotas,
                activities=self.activities,
                provider_meta=self.provider_meta_map(),
                persist=True,
            )
            await self.event_bus.publish("report_created", report)
        except Exception as exc:
            logger.warning("Run report generation failed: %s", exc)

        if self.notifier is None:
            return

        ncfg = self.config_manager.config.notifications
        if reason == "stall":
            event_name = "stall_detected"
            names = "、".join(guard_snap.stalled_providers) or "监控任务"
            title = "AgentWatch · 卡死关机预警"
            msg = f"检测到 {names} 疑似卡死，已进入 {guard_snap.countdown_remaining_seconds}s 倒计时。"
            dedupe = f"stall:{','.join(sorted(guard_snap.stalled_providers))}"
        elif reason == "deadline":
            event_name = "shutdown_countdown"
            title = "AgentWatch · 兜底时间倒计时"
            msg = f"已到达兜底时间 {guard_snap.deadline_time}，将于 {guard_snap.countdown_remaining_seconds}s 后执行电源动作。"
            dedupe = f"deadline:{guard_snap.deadline_time}"
        else:
            event_name = "shutdown_countdown"
            title = "AgentWatch · 全部任务已完成"
            msg = f"受监控工具已全部空闲，将于 {guard_snap.countdown_remaining_seconds}s 后执行自动关机/休眠。"
            dedupe = "shutdown_countdown:idle"

        if report and self.config_manager.config.shutdown.send_run_report and report.get("summary_text"):
            msg = f"{msg}\n\n【本轮护航战报】\n{report['summary_text']}"

        ok, summary = await self.notifier.notify(
            ncfg,
            event=event_name,
            title=title,
            message=msg,
            level="danger" if reason == "stall" else "warning",
            dedupe_key=dedupe,
            now=ts_now,
        )
        if ok:
            self.ledger.record_guard_event("notification_sent", title, summary, level="info", now=ts_now)

    async def _maybe_notify_budget(self, budget: dict[str, Any], now: float) -> None:
        if self.notifier is None or not budget.get("has_alert"):
            return
        ncfg = self.config_manager.config.notifications
        for scope_key, label in (("daily", "每日预算"), ("monthly", "每月预算")):
            cap = budget.get(scope_key) or {}
            status = cap.get("status")
            if status not in ("warning", "exceeded"):
                continue
            title = f"AgentWatch · {label}{'已超线' if status == 'exceeded' else '预警'}"
            msg = (
                f"{label}已消耗 ${float(cap.get('spent_usd', 0.0)):.2f} / "
                f"${float(cap.get('limit_usd', 0.0)):.2f}（{float(cap.get('percent', 0.0)):.0f}%）。"
                f"{cap.get('eta_text') or ''}"
            )
            ok, summary = await self.notifier.notify(
                ncfg,
                event="budget_alert",
                title=title,
                message=msg,
                level="danger" if status == "exceeded" else "warning",
                dedupe_key=f"budget:{scope_key}:{status}",
                now=now,
            )
            if ok:
                self.ledger.record_guard_event("notification_sent", title, summary, level="warning", now=now)

    async def _maybe_notify_waiting(self, pid: str, snap: ActivitySnapshot, now: float) -> None:
        if self.notifier is None or snap.status != ProviderStatus.WAITING:
            return
        ncfg = self.config_manager.config.notifications
        pname = snap.display_name or pid
        reason = snap.waiting_reason or "等待用户确认或输入"
        sid = snap.active_tasks[0].session_id if snap.active_tasks else pid
        proj = snap.active_tasks[0].project_name if snap.active_tasks else ""
        title = f"AgentWatch · {pname} 等待操作"
        msg = f"{pname}" + (f" ({proj})" if proj else "") + f" 当前处于「{reason}」状态，需要你确认后才会继续执行。"
        ok, summary = await self.notifier.notify(
            ncfg,
            event="waiting_input",
            title=title,
            message=msg,
            level="warning",
            dedupe_key=f"waiting:{pid}:{sid}",
            now=now,
        )
        if ok:
            self.ledger.record_guard_event("notification_sent", title, summary, level="info", now=now)

    async def _maybe_notify_quota(self, pid: str, q: QuotaSnapshot, now: float) -> None:
        if self.notifier is None:
            return
        ncfg = self.config_manager.config.notifications
        meta = self.provider_meta_map().get(pid, {"name": pid})
        pname = meta["name"]
        for b in q.buckets:
            if not (b.is_warning or b.will_exhaust_before_reset):
                continue
            rem = f"剩余 {b.remaining_percent:.0f}%" if b.remaining_percent is not None else (b.balance_text or "偏低")
            extra = b.burn_forecast or b.forecast_text or ""
            title = f"AgentWatch · {pname} 额度预警"
            msg = f"{pname} {b.label} 当前{rem}" + (f"（{extra}）" if extra else "")
            ok, summary = await self.notifier.notify(
                ncfg,
                event="quota_warning",
                title=title,
                message=msg,
                level="warning",
                dedupe_key=f"quota:{pid}:{b.id}",
                now=now,
            )
            if ok:
                self.ledger.record_guard_event("notification_sent", title, summary, level="warning", now=now)

    async def _maybe_notify_waiting(self, pid: str, snap: ActivitySnapshot, now: float) -> None:
        if self.notifier is None or snap.status != ProviderStatus.WAITING:
            return
        ncfg = self.config_manager.config.notifications
        pname = snap.display_name or pid
        reason = snap.waiting_reason or "等待用户确认或输入"
        sid = snap.active_tasks[0].session_id if snap.active_tasks else pid
        proj = snap.active_tasks[0].project_name if snap.active_tasks else ""
        title = f"AgentWatch · {pname} 等待操作"
        msg = f"{pname}" + (f" ({proj})" if proj else "") + f" 当前处于「{reason}」状态，需要你确认后才会继续执行。"
        ok, summary = await self.notifier.notify(
            ncfg,
            event="waiting_input",
            title=title,
            message=msg,
            level="warning",
            dedupe_key=f"waiting:{pid}:{sid}",
            now=now,
        )
        if ok:
            self.ledger.record_guard_event("notification_sent", title, summary, level="info", now=now)

    def update_stall_state(
        self,
        pid: str,
        snap: ActivitySnapshot,
        cur_tokens: int,
        now: float,
    ) -> ActivitySnapshot:
        """Detect tasks stuck in RUNNING with zero new tokens / activity past threshold."""
        sd_cfg = self.config_manager.config.shutdown
        threshold_sec = max(60, sd_cfg.stall_threshold_minutes * 60)

        if snap.status != ProviderStatus.RUNNING:
            self._stall_trackers.pop(pid, None)
            snap.is_stalled = False
            snap.stalled_seconds = 0
            snap.stall_reason = None
            return snap

        tr = self._stall_trackers.get(pid)
        if tr is None:
            self._stall_trackers[pid] = {
                "last_progress_at": now,
                "last_tokens": cur_tokens,
                "last_active_at": snap.last_active_at,
            }
            snap.is_stalled = False
            snap.stalled_seconds = 0
            snap.stall_reason = None
            return snap

        made_progress = (cur_tokens > tr["last_tokens"]) or (snap.last_active_at > tr["last_active_at"] + 1.0)
        if made_progress:
            tr["last_progress_at"] = now
            tr["last_tokens"] = max(tr["last_tokens"], cur_tokens)
            tr["last_active_at"] = max(tr["last_active_at"], snap.last_active_at)
            snap.is_stalled = False
            snap.stalled_seconds = 0
            snap.stall_reason = None
            return snap

        no_prog = max(0.0, now - float(tr["last_progress_at"]))
        snap.stalled_seconds = int(no_prog)
        if sd_cfg.stall_enabled and no_prog >= threshold_sec:
            snap.is_stalled = True
            mins = max(1, int(no_prog // 60))
            snap.stall_reason = f"持续运行 {mins} 分钟无新 Token 产出"
        else:
            snap.is_stalled = False
            snap.stall_reason = None
        return snap

    def reset_stall_timers(self, now: float | None = None) -> None:
        """Reset stall grace timers (called when user snoozes or cancels a stall countdown)."""
        ts = now if now is not None else time.time()
        for pid, tr in self._stall_trackers.items():
            tr["last_progress_at"] = ts
            act = self.activities.get(pid)
            if act is not None:
                tr["last_active_at"] = max(tr["last_active_at"], act.last_active_at)
                act.is_stalled = False
                act.stalled_seconds = 0
                act.stall_reason = None

    def provider_meta_map(self) -> dict[str, dict[str, str]]:
        return {
            p.id: {"name": p.display_name, "color": p.color}
            for p in self.registry.list_providers()
        }

    def active_providers(self):
        enabled = set(self.config_manager.config.enabled_providers)
        return [p for p in self.registry.list_providers() if p.id in enabled]

    async def poll_activity_once(self, force_full_scan: bool = False) -> dict[str, ActivitySnapshot]:
        providers = self.active_providers()
        enabled_ids = {p.id for p in providers}
        now = time.time()
        hist_interval = max(30, int(self.config_manager.config.history_scan_seconds))
        do_full_scan = force_full_scan or self.last_history_scan <= 0.0 or (now - self.last_history_scan) >= hist_interval
        if do_full_scan:
            self.last_history_scan = now

        # Drop stale snapshots for disabled providers
        for pid in list(self.activities.keys()):
            if pid not in enabled_ids:
                self.activities.pop(pid, None)

        async def _run_one(p):
            try:
                snap = await asyncio.wait_for(p.probe_activity(), timeout=15.0)
                snap.updated_at = now
            except Exception as exc:
                logger.warning("Activity probe failed for %s: %r", p.id, exc)
                snap = ActivitySnapshot(
                    provider_id=p.id,
                    display_name=p.display_name,
                    color=p.color,
                    status=ProviderStatus.ERROR,
                    error=repr(exc),
                    updated_at=now,
                )
            try:
                if hasattr(p, "collect_usage_with_cursors"):
                    db_cursors = self.ledger.get_file_cursors(p.id)
                    events, updated_cursors = await asyncio.wait_for(
                        p.collect_usage_with_cursors(cursors=db_cursors, active_only=not do_full_scan),
                        timeout=60.0,
                    )
                    if events or updated_cursors:
                        self.ledger.ingest_events_with_cursors(events, updated_cursors)
                else:
                    events = await asyncio.wait_for(p.collect_usage_events(), timeout=60.0)
                    if events:
                        self.ledger.ingest_events(events)
            except Exception as exc:
                logger.warning("Usage collection failed for %s: %r", p.id, exc)
            return p.id, snap

        results = await asyncio.gather(*(_run_one(p) for p in providers))
        token_totals = self.ledger.get_all_provider_tokens()
        ctx_map = self.ledger.get_latest_context_and_cache_alerts(list(enabled_ids), now=now)
        tps_map: dict[str, float] = {}
        total_tps = 0.0
        for pid, snap in results:
            cinfo = ctx_map.get(pid)
            if cinfo:
                snap.context_tokens = int(cinfo["context_tokens"])
                snap.context_limit = int(cinfo["context_limit"])
                snap.context_percent = cinfo["context_percent"]
                snap.cache_drop_warning = cinfo["cache_drop_warning"]
                for t in list(snap.active_tasks) + list(snap.recent_tasks):
                    if t.session_id == cinfo["session_id"]:
                        t.context_tokens = int(cinfo["context_tokens"])
                        t.context_limit = int(cinfo["context_limit"])
                        t.context_percent = cinfo["context_percent"]
            self.update_stall_state(pid, snap, token_totals.get(pid, 0), now)
            self.activities[pid] = snap
            if snap.status == ProviderStatus.WAITING:
                await self._maybe_notify_waiting(pid, snap, now=now)
            tps_map[pid] = snap.live_tps
            total_tps += snap.live_tps

        self.last_activity_poll = now
        self.ledger.record_tps_point(total_tps, tps_map)
        sd_cfg = self.config_manager.config.shutdown
        if sd_cfg.watch_processes or sd_cfg.cpu_guard_enabled:
            self.last_system_guard = await asyncio.to_thread(
                self.system_guard.probe,
                sd_cfg.watch_processes,
                sd_cfg.cpu_guard_enabled,
                sd_cfg.cpu_guard_threshold,
            )
        else:
            self.last_system_guard = {"busy": False, "reasons": [], "matched_processes": [], "cpu_percent": 0.0}
        guard_snap = self.guard.evaluate(
            self.activities,
            system_busy_reasons=self.last_system_guard.get("reasons") or [],
        )
        await self._maybe_notify_guard_transition(guard_snap, now=now)
        budget = self.ledger.get_budget_status(self.config_manager.config.budget, now=now)
        await self._maybe_notify_budget(budget, now=now)
        speed = self.ledger.get_speed_telemetry(
            self.activities,
            provider_meta=self.provider_meta_map(),
            now=now,
        )

        await self.event_bus.publish(
            "activity_updated",
            {
                "timestamp": now,
                "total_tps": round(total_tps, 1),
                "activities": {k: v.model_dump() for k, v in self.activities.items()},
                "sparklines_60m": self.ledger.get_sparklines_60m(),
                "tps_history": self.ledger.get_tps_history(),
                "speed": speed,
                "budget": budget,
                "shutdown": guard_snap.model_dump(),
                "system_guard": self.last_system_guard,
                "guard_events": self.ledger.get_guard_events(limit=25),
            },
        )
        self.write_state_snapshot(now=now, speed=speed)
        return self.activities

    async def poll_status_radar_once(self) -> dict[str, dict[str, Any]]:
        if not self.config_manager.config.status_radar_enabled:
            return self.status_radar.statuses
        statuses = await self.status_radar.poll_all()
        await self.event_bus.publish(
            "status_updated",
            {
                "service_statuses": statuses,
                "provider_service_status": self.status_radar.provider_status_map(),
                "degraded_services": self.status_radar.degraded_list(),
            },
        )
        return statuses

    def write_state_snapshot(self, now: float | None = None, speed: dict[str, Any] | None = None) -> None:
        """Atomically persist compact data/state.json for CLI statuslines & external widgets."""
        try:
            ts = now if now is not None else time.time()
            cfg = self.config_manager.config
            meta = self.provider_meta_map()
            ov = self.ledger.get_overview(range_key="today", provider_meta=meta)
            kpi = ov.get("kpi", {})
            sp = speed or self.ledger.get_speed_telemetry(self.activities, provider_meta=meta, now=ts)
            short_codes = {
                "antigravity": "AGY", "codex": "CDX", "dsh": "DSH",
                "claude_code": "CLD", "copilot": "CPL", "cursor": "CUR", "gemini_cli": "GEM",
            }
            tools_out = []
            running_cnt = 0
            waiting_cnt = 0
            for pid in cfg.enabled_providers:
                a = self.activities.get(pid)
                q = self.quotas.get(pid)
                p = self.registry.get_provider(pid)
                if a and a.status == ProviderStatus.RUNNING:
                    running_cnt += 1
                elif a and a.status == ProviderStatus.WAITING:
                    waiting_cnt += 1
                q_list = []
                if q:
                    for b in q.buckets[:2]:
                        short_win = ""
                        if b.window_minutes:
                            short_win = f"{round(b.window_minutes / 1440)}d" if b.window_minutes >= 1440 else f"{round(b.window_minutes / 60)}h"
                        q_list.append({
                            "id": b.id, "label": b.label, "short": short_win or b.label[:3],
                            "remaining_percent": b.remaining_percent, "balance_text": b.balance_text,
                            "elapsed_percent": b.elapsed_percent, "pace_status": b.pace_status,
                            "is_stale": b.is_stale, "stale_reason": b.stale_reason,
                        })
                tools_out.append({
                    "id": pid,
                    "short_code": short_codes.get(pid, pid[:3].upper()),
                    "display_name": p.display_name if p else pid,
                    "status": a.status.value if a else "idle",
                    "waiting_reason": a.waiting_reason if a else None,
                    "is_stalled": bool(a.is_stalled) if a else False,
                    "live_tps": round(a.live_tps, 1) if a else 0.0,
                    "ttft_ms": int(a.ttft_ms) if a else 0,
                    "subagent_count": int(a.subagent_count) if a else 0,
                    "context_tokens": int(a.context_tokens) if a else 0,
                    "context_percent": a.context_percent if a else None,
                    "quotas": q_list,
                })

            payload = {
                "updated_at": ts,
                "engine_running": True,
                "running_count": running_cnt,
                "waiting_count": waiting_cnt,
                "total_tps": round(sum(a.live_tps for a in self.activities.values()), 1),
                "speed": sp,
                "today_tokens": int(kpi.get("total_tokens", 0)),
                "today_cost": float(kpi.get("total_cost", 0.0)),
                "cache_hit_rate": float(kpi.get("cache_hit_rate", 0.0)),
                "accent_theme": cfg.accent_theme,
                "tools": tools_out,
                "shutdown": self.guard.snapshot().model_dump(),
                "degraded_services": self.status_radar.degraded_list(),
                "service_statuses": self.status_radar.statuses,
            }
            state_file = self.config_manager.data_dir / "state.json"
            tmp_file = self.config_manager.data_dir / "state.json.tmp"
            tmp_file.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp_file, state_file)
        except Exception as exc:
            logger.debug("state.json write skipped: %s", exc)

    async def poll_quota_once(self) -> dict[str, QuotaSnapshot]:
        providers = self.active_providers()
        enabled_ids = {p.id for p in providers}
        cfg = self.config_manager.config
        now = time.time()

        for pid in list(self.quotas.keys()):
            if pid not in enabled_ids:
                self.quotas.pop(pid, None)

        async def _run_one(p):
            try:
                q = await asyncio.wait_for(p.probe_quota(cfg), timeout=15.0)
                q.updated_at = now
                if not q.available_sources:
                    q.available_sources = p.available_quota_sources()
            except Exception as exc:
                logger.warning("Quota probe failed for %s: %s", p.id, exc)
                q = QuotaSnapshot(
                    provider_id=p.id,
                    source_id="error",
                    source_label="查询异常",
                    available_sources=p.available_quota_sources(),
                    error=str(exc),
                    updated_at=now,
                )
            return p.id, q

        results = await asyncio.gather(*(_run_one(p) for p in providers))
        for pid, q in results:
            self.ledger.record_quota_snapshot(q, now=now)
            self.ledger.enrich_quota_forecast(
                q,
                low_quota_alert_percent=cfg.low_quota_alert_percent,
                now=now,
            )
            self.quotas[pid] = q
            await self._maybe_notify_quota(pid, q, now=now)
        self.last_quota_poll = now

        await self.event_bus.publish(
            "quota_updated",
            {
                "timestamp": now,
                "quotas": {k: v.model_dump() for k, v in self.quotas.items()},
            },
        )
        self.write_state_snapshot(now=now)
        return self.quotas

    async def start(self) -> None:
        self._stop_event.clear()
        self._tasks = [
            asyncio.create_task(self._initial_warmup(), name="agentwatch-warmup"),
            asyncio.create_task(self._activity_loop(), name="agentwatch-activity-loop"),
            asyncio.create_task(self._quota_loop(), name="agentwatch-quota-loop"),
            asyncio.create_task(self._status_radar_loop(), name="agentwatch-status-radar"),
            asyncio.create_task(self._guard_tick_loop(), name="agentwatch-guard-tick"),
        ]

    async def _initial_warmup(self) -> None:
        # Yield briefly so the desktop WebView2 window opens immediately without GIL contention.
        await asyncio.sleep(2.0)
        await asyncio.gather(
            self.poll_activity_once(),
            self.poll_quota_once(),
            self.poll_status_radar_once(),
            return_exceptions=True,
        )

    async def _status_radar_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=300.0)
                break
            except asyncio.TimeoutError:
                await self.poll_status_radar_once()

    async def stop(self) -> None:
        self._stop_event.set()
        for t in self._tasks:
            t.cancel()
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks.clear()

    async def _activity_loop(self) -> None:
        while not self._stop_event.is_set():
            interval = max(3, self.config_manager.config.activity_poll_seconds)
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=interval)
                break
            except asyncio.TimeoutError:
                await self.poll_activity_once()

    async def _quota_loop(self) -> None:
        while not self._stop_event.is_set():
            interval = max(15, self.config_manager.config.quota_poll_seconds)
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=interval)
                break
            except asyncio.TimeoutError:
                await self.poll_quota_once()

    async def _guard_tick_loop(self) -> None:
        """1-second ticker only active when auto-shutdown switch is ON (smooth countdown UI)."""
        while not self._stop_event.is_set():
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=1.0)
                break
            except asyncio.TimeoutError:
                if self.guard.snapshot().enabled:
                    snap = self.guard.evaluate(
                        self.activities,
                        system_busy_reasons=self.last_system_guard.get("reasons") or [],
                    )
                    await self._maybe_notify_guard_transition(snap)
                    await self.event_bus.publish("shutdown_tick", snap.model_dump())

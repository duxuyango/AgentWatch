from __future__ import annotations

import asyncio
import json
import logging
import os
import platform
import subprocess
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Callable

from fastapi import Body, FastAPI, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from pydantic import BaseModel

from agentwatch.actions.windows_power import (
    WindowsHibernateAction,
    WindowsPowerController,
    WindowsShutdownAction,
)
from agentwatch.actions.windows_shortcuts import create_windows_shortcut, get_shortcut_status
from agentwatch.actions.windows_startup import get_startup_enabled, set_startup_enabled
from agentwatch.core.backup import export_backup_zip, restore_backup_zip
from agentwatch.core.branding import ACCENT_THEMES, get_accent_theme
from agentwatch.core.config import ConfigManager, get_project_root, get_resource_root
from agentwatch.core.diagnostics import export_diagnostics_zip
from agentwatch.core.discovery import LocalToolDetector
from agentwatch.core.event_bus import EventBus
from agentwatch.core.ledger import MetricsLedger
from agentwatch.core.models import DetectedToolInfo, NotificationConfig
from agentwatch.core.notifier import NotificationDispatcher
from agentwatch.core.pricing import PricingEngine
from agentwatch.core.registry import PluginRegistry
from agentwatch.core.scheduler import MonitorScheduler
from agentwatch.core.secrets import get_secret_storage_backend
from agentwatch.core.shutdown_guard import ShutdownGuard
from agentwatch.core.status_radar import ServiceStatusRadar
from agentwatch.providers import AntigravityProvider, CodexProvider, DshProvider

logger = logging.getLogger(__name__)


def _resolve_static_dir() -> Path:
    local = Path(__file__).resolve().parent / "static"
    if (local / "index.html").exists():
        return local
    bundled = get_resource_root() / "agentwatch" / "server" / "static"
    if (bundled / "index.html").exists():
        return bundled
    return local


STATIC_DIR = _resolve_static_dir()


class ProjectAliasesRequest(BaseModel):
    aliases: dict[str, str] = {}


class ShutdownToggleRequest(BaseModel):
    enabled: bool


class EnabledProvidersRequest(BaseModel):
    enabled_providers: list[str]


class SessionRuleRequest(BaseModel):
    action: str  # pin | unpin | ignore | unignore | clear
    session_id: str = ""


class OpenPathRequest(BaseModel):
    target: str  # plugins | data | pricing


class GenerateReportRequest(BaseModel):
    hours: int = 24
    push: bool = False


class ShortcutRequest(BaseModel):
    location: str = "desktop"  # desktop | start_menu


class AgentWatchRuntime:
    """Wires all extensible core components together."""

    def __init__(
        self,
        config_manager: ConfigManager | None = None,
        power_controller: WindowsPowerController | None = None,
        window_callbacks: dict[str, Callable[[], None]] | None = None,
        detector: LocalToolDetector | None = None,
    ) -> None:
        self.config_manager = config_manager or ConfigManager()
        self.pricing = PricingEngine()
        self.ledger = MetricsLedger(pricing=self.pricing)
        self.event_bus = EventBus()
        self.power = power_controller or WindowsPowerController()
        self.guard = ShutdownGuard(self.power, self.config_manager.config.shutdown)
        self.guard.set_event_callback(self.ledger.record_guard_event)
        self.notifier = NotificationDispatcher()
        self.status_radar = ServiceStatusRadar()
        self.registry = PluginRegistry()
        self.detector = detector or LocalToolDetector()
        self.window_callbacks = window_callbacks or {}

        # Register built-in full providers & actions
        self.registry.register_provider(AntigravityProvider())
        self.registry.register_provider(CodexProvider())
        self.registry.register_provider(DshProvider())
        self.registry.register_action(WindowsShutdownAction(self.power))
        self.registry.register_action(WindowsHibernateAction(self.power))

        # Auto-discover any external user plugins dropped into D:\AgentWatch\plugins\
        self.registry.discover_external(self.config_manager.config)

        # Initial local tool catalog scan (registers any detected generic tools on demand)
        self.tool_catalog: list[DetectedToolInfo] = self.detector.scan(
            self.registry,
            self.config_manager.config.enabled_providers,
        )

        self.scheduler = MonitorScheduler(
            config_manager=self.config_manager,
            registry=self.registry,
            ledger=self.ledger,
            guard=self.guard,
            event_bus=self.event_bus,
            notifier=self.notifier,
            status_radar=self.status_radar,
        )

    def discover_local_tools(self) -> list[DetectedToolInfo]:
        self.registry.discover_external(self.config_manager.config)
        self.tool_catalog = self.detector.scan(
            self.registry,
            self.config_manager.config.enabled_providers,
        )
        return self.tool_catalog

    def build_bootstrap(
        self,
        range_key: str = "today",
        trend_window: str = "30d",
        trend_group: str = "tool",
    ) -> dict[str, Any]:
        meta = self.scheduler.provider_meta_map()
        enabled_ids = list(self.config_manager.config.enabled_providers)
        enabled_set = set(enabled_ids)

        # Preserve user-chosen display order for enabled providers
        ordered_providers = []
        for pid in enabled_ids:
            p = self.registry.get_provider(pid)
            if p is not None:
                ordered_providers.append(
                    {"id": p.id, "display_name": p.display_name, "color": p.color}
                )

        total_tps = round(
            sum(a.live_tps for pid, a in self.scheduler.activities.items() if pid in enabled_set),
            1,
        )
        return {
            "total_tps": total_tps,
            "providers": ordered_providers,
            "tool_catalog": [t.model_dump() for t in self.tool_catalog],
            "activities": {
                k: v.model_dump() for k, v in self.scheduler.activities.items() if k in enabled_set
            },
            "quotas": {
                k: v.model_dump() for k, v in self.scheduler.quotas.items() if k in enabled_set
            },
            "overview": self.ledger.get_overview(range_key=range_key, provider_meta=meta),
            "trends": self.ledger.get_trends(window=trend_window, group_by=trend_group, provider_meta=meta),
            "heatmap": self.ledger.get_year_heatmap(),
            "sparklines_60m": self.ledger.get_sparklines_60m(),
            "sessions": self.ledger.get_recent_sessions(limit=30, provider_meta=meta),
            "budget": self.ledger.get_budget_status(self.config_manager.config.budget),
            "speed": self.ledger.get_speed_telemetry(
                {k: v for k, v in self.scheduler.activities.items() if k in enabled_set},
                provider_meta=meta,
            ),
            "tps_history": self.ledger.get_tps_history(),
            "shutdown": self.guard.snapshot().model_dump(),
            "system_guard": self.scheduler.last_system_guard,
            "guard_events": self.ledger.get_guard_events(limit=25),
            "latest_report": self.ledger.get_latest_run_report(),
            "insights": self.ledger.get_efficiency_insights(days=7, provider_meta=meta),
            "projects": self.ledger.get_project_analytics(
                range_key="30d",
                aliases=self.config_manager.config.project_aliases,
                provider_meta=meta,
            ),
            "shortcut_status": get_shortcut_status(),
            "accent_themes": list(ACCENT_THEMES.values()),
            "service_statuses": self.status_radar.statuses,
            "provider_service_status": self.status_radar.provider_status_map(),
            "degraded_services": self.status_radar.degraded_list(),
            "config": self.config_manager.config.model_dump(),
            "platform": platform.system().lower(),
            "secret_backend": get_secret_storage_backend(),
            "table_stats": self.ledger.get_table_stats(),
            "startup_registered": get_startup_enabled(),
            "loaded_external_plugins": self.registry.loaded_external_files,
            "last_activity_poll": self.scheduler.last_activity_poll,
            "last_quota_poll": self.scheduler.last_quota_poll,
        }


def create_app(runtime: AgentWatchRuntime | None = None, start_scheduler: bool = True) -> FastAPI:
    rt = runtime or AgentWatchRuntime()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if start_scheduler:
            await rt.scheduler.start()
        try:
            yield
        finally:
            if start_scheduler:
                await rt.scheduler.stop()
            rt.power.set_keep_awake(False)

    app = FastAPI(title="AgentWatch", version="1.2.0", lifespan=lifespan)
    app.state.runtime = rt

    @app.get("/")
    async def index():
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/hud")
    async def mini_hud():
        return FileResponse(STATIC_DIR / "hud.html")

    @app.get("/i18n.js")
    async def i18n_js():
        return FileResponse(STATIC_DIR / "i18n.js", media_type="application/javascript")

    @app.get("/css/{filename}")
    async def static_css(filename: str):
        safe_name = Path(filename).name
        target = STATIC_DIR / "css" / safe_name
        if not target.is_file():
            return JSONResponse({"error": "Not found"}, status_code=404)
        return FileResponse(target, media_type="text/css")

    @app.get("/js/{filename}")
    async def static_js(filename: str):
        safe_name = Path(filename).name
        target = STATIC_DIR / "js" / safe_name
        if not target.is_file():
            return JSONResponse({"error": "Not found"}, status_code=404)
        return FileResponse(target, media_type="application/javascript")

    @app.get("/api/v1/bootstrap")
    async def bootstrap(
        range_key: str = Query("today", alias="range"),
        trend_window: str = Query("30d"),
        trend_group: str = Query("tool"),
    ):
        return rt.build_bootstrap(
            range_key=range_key,
            trend_window=trend_window,
            trend_group=trend_group,
        )

    @app.get("/api/v1/providers/catalog")
    async def get_provider_catalog():
        return {
            "tool_catalog": [t.model_dump() for t in rt.tool_catalog],
            "enabled_providers": rt.config_manager.config.enabled_providers,
        }

    @app.post("/api/v1/providers/discover")
    async def discover_providers():
        prev_detected = {t.id for t in rt.tool_catalog if t.detected}
        catalog = await asyncio.to_thread(rt.discover_local_tools)
        now_detected = {t.id for t in catalog if t.detected}
        return {
            "tool_catalog": [t.model_dump() for t in catalog],
            "detected_count": len(now_detected),
            "newly_detected": sorted(now_detected - prev_detected),
            "enabled_providers": rt.config_manager.config.enabled_providers,
        }

    @app.put("/api/v1/providers/enabled")
    async def set_enabled_providers(
        body: EnabledProvidersRequest,
        range_key: str = Query("today", alias="range"),
        trend_window: str = Query("30d"),
        trend_group: str = Query("tool"),
    ):
        # Deduplicate while preserving order
        seen: set[str] = set()
        cleaned: list[str] = []
        for pid in body.enabled_providers:
            if pid not in seen:
                seen.add(pid)
                cleaned.append(pid)

        prev_enabled = set(rt.config_manager.config.enabled_providers)
        cur_watched = list(rt.config_manager.config.shutdown.watched_providers)
        # Keep watched_providers consistent: drop removed tools, auto-watch newly added tools
        new_watched = [p for p in cur_watched if p in seen]
        for pid in cleaned:
            if pid not in prev_enabled and pid not in new_watched:
                new_watched.append(pid)

        was_sd_enabled = rt.guard.snapshot().enabled
        new_cfg = rt.config_manager.update(
            {
                "enabled_providers": cleaned,
                "shutdown": {"watched_providers": new_watched},
            }
        )
        # Re-scan so newly enabled generic tools get registered immediately
        await asyncio.to_thread(rt.discover_local_tools)

        sd_cfg = new_cfg.shutdown.model_copy(deep=True)
        sd_cfg.enabled = was_sd_enabled
        rt.guard.configure(sd_cfg)

        await asyncio.gather(rt.scheduler.poll_activity_once(), rt.scheduler.poll_quota_once())
        return rt.build_bootstrap(
            range_key=range_key,
            trend_window=trend_window,
            trend_group=trend_group,
        )

    @app.get("/api/v1/overview")
    async def overview(range_key: str = Query("today", alias="range")):
        meta = rt.scheduler.provider_meta_map()
        out = rt.ledger.get_overview(range_key=range_key, provider_meta=meta)
        out["budget"] = rt.ledger.get_budget_status(rt.config_manager.config.budget)
        enabled_set = set(rt.config_manager.config.enabled_providers)
        out["speed"] = rt.ledger.get_speed_telemetry(
            {k: v for k, v in rt.scheduler.activities.items() if k in enabled_set},
            provider_meta=meta,
        )
        return out

    @app.get("/api/v1/trends")
    async def trends(
        window: str = Query("30d"),
        group_by: str = Query("tool"),
    ):
        return rt.ledger.get_trends(window=window, group_by=group_by, provider_meta=rt.scheduler.provider_meta_map())

    @app.get("/api/v1/heatmap")
    async def heatmap(year: int | None = Query(None)):
        return rt.ledger.get_year_heatmap(year=year)

    @app.get("/api/v1/projects")
    async def project_analytics(range_key: str = Query("30d", alias="range")):
        return rt.ledger.get_project_analytics(
            range_key=range_key,
            aliases=rt.config_manager.config.project_aliases,
            provider_meta=rt.scheduler.provider_meta_map(),
        )

    @app.put("/api/v1/projects/aliases")
    async def update_project_aliases(
        body: ProjectAliasesRequest,
        range_key: str = Query("30d", alias="range"),
    ):
        cleaned = {
            str(k).strip(): str(v).strip()
            for k, v in (body.aliases or {}).items()
            if str(k).strip() and str(v).strip() and str(k).strip() != str(v).strip()
        }
        rt.config_manager.update({"project_aliases": cleaned})
        return rt.ledger.get_project_analytics(
            range_key=range_key,
            aliases=cleaned,
            provider_meta=rt.scheduler.provider_meta_map(),
        )

    @app.get("/api/v1/diagnostics/export")
    async def diagnostics_export():
        data, filename = export_diagnostics_zip(
            config_manager=rt.config_manager,
            ledger=rt.ledger,
            activities=rt.scheduler.activities,
            quotas=rt.scheduler.quotas,
            app_version="1.2.0",
        )
        return Response(
            content=data,
            media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    @app.get("/api/v1/sessions")
    async def list_sessions(
        limit: int = Query(50, ge=1, le=200),
        provider_id: str | None = Query(None),
        q: str | None = Query(None),
    ):
        return {
            "sessions": rt.ledger.get_recent_sessions(
                limit=limit,
                provider_meta=rt.scheduler.provider_meta_map(),
                provider_id=provider_id,
                query=q,
            ),
            "activities": {k: v.model_dump() for k, v in rt.scheduler.activities.items()},
        }

    @app.get("/api/v1/sessions/{session_id}/detail")
    async def session_detail(session_id: str, provider_id: str | None = Query(None)):
        return rt.ledger.get_session_detail(
            session_id=session_id,
            provider_id=provider_id,
            provider_meta=rt.scheduler.provider_meta_map(),
        )

    @app.get("/api/v1/export")
    async def export_usage(
        window: str = Query("30d"),
        fmt: str = Query("csv", alias="format"),
    ):
        content, media_type, filename = rt.ledger.export_usage(
            window=window,
            fmt=fmt,
            provider_meta=rt.scheduler.provider_meta_map(),
        )
        return Response(
            content=content.encode("utf-8"),
            media_type=media_type,
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    @app.get("/api/v1/hud")
    async def hud_summary():
        enabled_ids = list(rt.config_manager.config.enabled_providers)
        # Always include core trio (Antigravity, Codex, DSH) if registered, preserving enabled order first
        display_ids = list(enabled_ids)
        for core_id in ("antigravity", "codex", "dsh"):
            if core_id not in display_ids and rt.registry.get_provider(core_id) is not None:
                display_ids.append(core_id)
        enabled_set = set(enabled_ids)
        acts = {k: v for k, v in rt.scheduler.activities.items() if k in display_ids}
        quotas = {k: v for k, v in rt.scheduler.quotas.items() if k in display_ids}
        running = [a for k, a in acts.items() if k in enabled_set and a.status.value == "running"]
        waiting = [a for k, a in acts.items() if k in enabled_set and a.status.value == "waiting"]
        stalled = [a for a in running if a.is_stalled]
        total_tps = round(sum(a.live_tps for k, a in acts.items() if k in enabled_set), 1)
        tps_hist = rt.ledger.get_tps_history()
        peak_tps = round(max([total_tps] + [float(p.get("total") or 0.0) for p in tps_hist]), 1)
        tps_spark = [float(p.get("total") or 0.0) for p in tps_hist[-16:]]
        spark60 = rt.ledger.get_sparklines_60m()
        ctx_map = rt.ledger.get_latest_context_and_cache_alerts(display_ids)
        prov_svc_status = rt.status_radar.provider_status_map()

        short_codes = {
            "antigravity": "AGY",
            "codex": "CDX",
            "dsh": "DSH",
            "claude_code": "CLD",
            "copilot": "CPL",
            "cursor": "CUR",
            "gemini_cli": "GEM",
        }

        min_quota_pct: float | None = None
        min_quota_label = ""
        min_quota_short = ""
        min_quota_warn = False
        tools_summary = []

        for pid in display_ids:
            prov = rt.registry.get_provider(pid)
            if prov is None:
                continue
            a = acts.get(pid)
            q = quotas.get(pid)
            q_list = []
            if q:
                for b in q.buckets:
                    short_win = ""
                    if b.window_minutes:
                        short_win = f"{round(b.window_minutes / 1440)}d" if b.window_minutes >= 1440 else f"{round(b.window_minutes / 60)}h"
                    q_list.append({
                        "id": b.id,
                        "label": b.label,
                        "short": short_win or b.label[:3],
                        "remaining_percent": b.remaining_percent,
                        "used_percent": b.used_percent,
                        "balance_text": b.balance_text,
                        "is_warning": False if b.is_stale else bool(b.is_warning or b.will_exhaust_before_reset),
                        "will_exhaust_before_reset": False if b.is_stale else bool(b.will_exhaust_before_reset),
                        "burn_forecast": b.burn_forecast or b.forecast_text,
                        "forecast_text": b.forecast_text,
                        "elapsed_percent": b.elapsed_percent,
                        "time_remaining_percent": b.time_remaining_percent,
                        "pace_delta_percent": b.pace_delta_percent,
                        "pace_status": b.pace_status,
                        "observed_at": b.observed_at or q.observed_at,
                        "is_stale": bool(b.is_stale),
                        "stale_reason": b.stale_reason,
                    })
                    if b.remaining_percent is not None and not b.is_stale:
                        if min_quota_pct is None or b.remaining_percent < min_quota_pct:
                            min_quota_pct = b.remaining_percent
                            min_quota_label = f"{prov.display_name} · {b.label}"
                            min_quota_short = short_win
                            min_quota_warn = bool(b.is_warning or b.will_exhaust_before_reset)

            lead = None
            if a:
                lead = (a.active_tasks[0] if a.active_tasks else (a.recent_tasks[0] if a.recent_tasks else None))
            cinfo = ctx_map.get(pid) or {}
            ctx_tok = (a.context_tokens if (a and a.context_tokens) else int(cinfo.get("context_tokens") or 0))
            ctx_lim = (a.context_limit if (a and a.context_limit) else int(cinfo.get("context_limit") or 0))
            ctx_pct = (a.context_percent if (a and a.context_percent is not None) else cinfo.get("context_percent"))
            cache_warn = (a.cache_drop_warning if (a and a.cache_drop_warning) else cinfo.get("cache_drop_warning"))
            tools_summary.append({
                "id": pid,
                "short_code": short_codes.get(pid, pid[:3].upper()),
                "display_name": prov.display_name,
                "color": prov.color,
                "enabled": pid in enabled_set,
                "status": a.status.value if a else "idle",
                "waiting_reason": a.waiting_reason if a else None,
                "is_stalled": bool(a.is_stalled) if a else False,
                "stall_reason": a.stall_reason if a else None,
                "live_tps": round(a.live_tps, 1) if a else 0.0,
                "ttft_ms": int(a.ttft_ms) if a else 0,
                "subagent_count": int(a.subagent_count) if a else 0,
                "upstream_status": prov_svc_status.get(pid),
                "model": lead.model if lead else "",
                "project": (lead.project_name or lead.title) if lead else "",
                "last_active_at": a.last_active_at if a else 0.0,
                "context_tokens": ctx_tok,
                "context_limit": ctx_lim,
                "context_percent": ctx_pct,
                "cache_drop_warning": cache_warn,
                "quota_source_label": q.source_label if q else "未配置",
                "quota_error": q.error if q else None,
                "quotas": q_list[:3],
                "sparkline_60m": spark60.get(pid, [])[-20:],
            })

        meta = rt.scheduler.provider_meta_map()
        ov = rt.ledger.get_overview(range_key="today", provider_meta=meta)
        kpi = ov.get("kpi", {})
        speed = rt.ledger.get_speed_telemetry(
            {k: v for k, v in acts.items() if k in enabled_set},
            provider_meta=meta,
        )
        sd = rt.guard.snapshot()
        budget = rt.ledger.get_budget_status(rt.config_manager.config.budget)

        return {
            "engine_running": True,
            "running_count": len(running),
            "waiting_count": len(waiting),
            "stalled_count": len(stalled),
            "total_tps": total_tps,
            "peak_tps": peak_tps,
            "tps_spark": tps_spark,
            "speed": speed,
            "today_tokens": int(kpi.get("total_tokens", 0)),
            "today_cost": float(kpi.get("total_cost", 0.0)),
            "cache_hit_rate": float(kpi.get("cache_hit_rate", 0.0)),
            "cache_savings": float(kpi.get("cache_savings", 0.0)),
            "message_count": int(kpi.get("message_count", 0)),
            "active_minutes": int(kpi.get("active_minutes", 0)),
            "token_breakdown": ov.get("token_breakdown", {}),
            "attribution": ov.get("attribution", {}),
            "min_quota_percent": min_quota_pct,
            "min_quota_label": min_quota_label,
            "min_quota_short": min_quota_short,
            "min_quota_warn": min_quota_warn,
            "budget": budget,
            "budget_alert": budget["has_alert"],
            "has_context_alert": any(
                (t.get("context_percent") is not None and float(t["context_percent"]) >= 85.0)
                or bool(t.get("cache_drop_warning"))
                for t in tools_summary
            ),
            "accent_theme": rt.config_manager.config.accent_theme,
            "language": rt.config_manager.config.language,
            "mini_hud_enabled": bool(rt.config_manager.config.mini_hud_enabled),
            "hud_auto_dock": bool(rt.config_manager.config.hud_auto_dock),
            "hud": rt.config_manager.config.hud.model_dump(),
            "service_statuses": rt.status_radar.statuses,
            "degraded_services": rt.status_radar.degraded_list(),
            "tools": tools_summary,
            "shutdown": sd.model_dump(),
        }

    @app.get("/api/v1/day/{day_str}")
    async def day_detail(day_str: str):
        try:
            return rt.ledger.get_day_detail(day_str=day_str, provider_meta=rt.scheduler.provider_meta_map())
        except ValueError:
            return JSONResponse({"error": "Invalid date format, expected YYYY-MM-DD"}, status_code=400)

    @app.get("/api/v1/providers/{provider_id}/detail")
    async def provider_detail(provider_id: str, range_key: str = Query("today", alias="range")):
        meta = rt.scheduler.provider_meta_map()
        detail = rt.ledger.get_provider_detail(provider_id=provider_id, range_key=range_key, provider_meta=meta)
        act = rt.scheduler.activities.get(provider_id)
        quota = rt.scheduler.quotas.get(provider_id)
        detail["activity"] = act.model_dump() if act else None
        detail["quota"] = quota.model_dump() if quota else None
        return detail

    @app.post("/api/v1/refresh")
    async def refresh_now(
        range_key: str = Query("today", alias="range"),
        trend_window: str = Query("30d"),
        trend_group: str = Query("tool"),
    ):
        await asyncio.to_thread(rt.discover_local_tools)
        await asyncio.gather(rt.scheduler.poll_activity_once(), rt.scheduler.poll_quota_once())
        return rt.build_bootstrap(
            range_key=range_key,
            trend_window=trend_window,
            trend_group=trend_group,
        )

    @app.post("/api/v1/shutdown/toggle")
    async def toggle_shutdown(body: ShutdownToggleRequest):
        snap = rt.guard.set_enabled(body.enabled)
        if body.enabled:
            snap = rt.guard.evaluate(rt.scheduler.activities)
        await rt.event_bus.publish("shutdown_tick", snap.model_dump())
        return snap.model_dump()

    @app.post("/api/v1/shutdown/cancel")
    async def cancel_shutdown():
        rt.scheduler.reset_stall_timers()
        snap = rt.guard.cancel_countdown()
        await rt.event_bus.publish("shutdown_tick", snap.model_dump())
        return snap.model_dump()

    @app.post("/api/v1/shutdown/snooze-stall")
    async def snooze_stall_shutdown():
        rt.scheduler.reset_stall_timers()
        snap = rt.guard.snooze_stall()
        await rt.event_bus.publish("shutdown_tick", snap.model_dump())
        return snap.model_dump()

    @app.post("/api/v1/shutdown/session-rule")
    async def update_shutdown_session_rule(body: SessionRuleRequest):
        action = (body.action or "").strip().lower()
        sid = (body.session_id or "").strip()
        cur_sd = rt.config_manager.config.shutdown
        pinned = (cur_sd.pinned_session_id or "").strip()
        ignored = list(cur_sd.ignored_sessions or [])

        if action == "pin" and sid:
            pinned = sid
            ignored = [x for x in ignored if x != sid]
        elif action == "unpin":
            if not sid or pinned == sid:
                pinned = ""
        elif action == "ignore" and sid:
            if sid not in ignored:
                ignored.append(sid)
            if pinned == sid:
                pinned = ""
        elif action == "unignore" and sid:
            ignored = [x for x in ignored if x != sid]
        elif action == "clear":
            pinned = ""
            ignored = []
        else:
            return JSONResponse({"ok": False, "error": "Invalid session rule action or session_id"}, status_code=400)

        was_enabled = rt.guard.snapshot().enabled
        new_cfg = rt.config_manager.update(
            {"shutdown": {"pinned_session_id": pinned, "ignored_sessions": ignored}}
        )
        sd_cfg = new_cfg.shutdown.model_copy(deep=True)
        sd_cfg.enabled = was_enabled
        snap = rt.guard.configure(sd_cfg)
        if snap.enabled:
            snap = rt.guard.evaluate(rt.scheduler.activities)
        await rt.event_bus.publish("shutdown_tick", snap.model_dump())
        return {
            "ok": True,
            "config": new_cfg.model_dump(),
            "shutdown": snap.model_dump(),
            "guard_events": rt.ledger.get_guard_events(limit=25),
        }

    @app.get("/api/v1/guard/events")
    async def list_guard_events(limit: int = Query(30, ge=1, le=200)):
        return {"events": rt.ledger.get_guard_events(limit=limit)}

    @app.post("/api/v1/notifications/test")
    async def test_notification(payload: dict[str, Any] | None = Body(default=None)):
        base = rt.config_manager.config.notifications.model_dump()
        if isinstance(payload, dict):
            base.update({k: v for k, v in payload.items() if k in base})
        try:
            test_cfg = NotificationConfig.model_validate(base)
        except Exception as exc:
            return JSONResponse({"ok": False, "message": f"通知配置格式无效: {exc}"}, status_code=400)

        ok, msg = await rt.notifier.test_send(test_cfg)
        rt.ledger.record_guard_event(
            "notification_test",
            "测试通知已发送" if ok else "测试通知失败",
            msg,
            level="info" if ok else "warning",
        )
        return {
            "ok": ok,
            "message": msg,
            "guard_events": rt.ledger.get_guard_events(limit=25),
        }

    @app.post("/api/v1/system/open-path")
    async def open_whitelisted_path(body: OpenPathRequest):
        target = (body.target or "").strip().lower()
        root = get_project_root()
        if target == "plugins":
            p = root / "plugins"
            p.mkdir(parents=True, exist_ok=True)
        elif target == "data":
            p = rt.config_manager.data_dir
            p.mkdir(parents=True, exist_ok=True)
        elif target == "pricing":
            p = root / "pricing.yaml"
            if not p.exists():
                p.write_text(
                    "# AgentWatch 自定义模型单价 (USD / 1M tokens) 与上下文窗口上限覆盖\n"
                    "# 示例:\n"
                    "# models:\n"
                    "#   my-model:\n"
                    "#     input: 2.0\n"
                    "#     output: 8.0\n"
                    "#     cache_read: 0.2\n"
                    "#     context_window: 200000\n"
                    "# context_windows:\n"
                    "#   gemini-4-neon: 1000000\n",
                    encoding="utf-8",
                )
        else:
            return JSONResponse({"ok": False, "error": "Unsupported target"}, status_code=400)

        try:
            sys_name = platform.system()
            if sys_name == "Windows" and hasattr(os, "startfile"):
                os.startfile(str(p))  # type: ignore[attr-defined]
            elif sys_name == "Darwin":
                subprocess.Popen(["open", str(p)])
            elif sys_name == "Linux":
                subprocess.Popen(["xdg-open", str(p)])
            return {"ok": True, "path": str(p)}
        except Exception as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=500)

    @app.get("/api/v1/reports")
    async def list_reports(limit: int = Query(10, ge=1, le=50)):
        return {"reports": rt.ledger.get_run_reports(limit=limit)}

    @app.post("/api/v1/reports/generate")
    async def generate_report(body: GenerateReportRequest | None = Body(default=None)):
        import time as _time

        req = body or GenerateReportRequest()
        now_ts = _time.time()
        hrs = max(1, min(168, int(req.hours or 24)))
        rep = rt.ledger.generate_run_report(
            started_at=now_ts - hrs * 3600.0,
            ended_at=now_ts,
            trigger_reason="manual",
            action_mode=rt.config_manager.config.shutdown.action_mode,
            quotas=rt.scheduler.quotas,
            activities=rt.scheduler.activities,
            provider_meta=rt.scheduler.provider_meta_map(),
            persist=True,
        )
        await rt.event_bus.publish("report_created", rep)

        pushed = False
        push_msg = ""
        if req.push:
            pushed, push_msg = await rt.notifier.notify(
                rt.config_manager.config.notifications,
                event="report",
                title="AgentWatch · 护航战报摘要",
                message=rep["summary_text"],
                level="info",
                dedupe_key="manual_report",
                force=True,
                now=now_ts,
            )
            rt.ledger.record_guard_event(
                "report_pushed",
                "战报已推送" if pushed else "战报推送失败",
                push_msg,
                level="info" if pushed else "warning",
                now=now_ts,
            )
        return {"ok": True, "report": rep, "pushed": pushed, "push_message": push_msg}

    @app.get("/api/v1/insights")
    async def efficiency_insights(days: int = Query(7, ge=1, le=90)):
        return rt.ledger.get_efficiency_insights(
            days=days,
            provider_meta=rt.scheduler.provider_meta_map(),
        )

    @app.get("/api/v1/backup/export")
    async def backup_export(sanitize: bool = Query(True)):
        data, filename = export_backup_zip(
            project_root=get_project_root(),
            config_manager=rt.config_manager,
            ledger=rt.ledger,
            sanitize_secrets=sanitize,
        )
        return Response(
            content=data,
            media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    @app.post("/api/v1/backup/restore")
    async def backup_restore(request: Request):
        raw = await request.body()
        try:
            res = restore_backup_zip(
                zip_bytes=raw,
                project_root=get_project_root(),
                config_manager=rt.config_manager,
                ledger=rt.ledger,
            )
        except Exception as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)

        sd_cfg = rt.config_manager.config.shutdown.model_copy(deep=True)
        sd_cfg.enabled = False
        rt.guard.configure(sd_cfg)
        for cb_key in ("theme_changed", "hotkeys_reload"):
            cb = rt.window_callbacks.get(cb_key)
            if cb:
                try:
                    cb()
                except Exception:
                    pass
        rt.ledger.record_guard_event("backup_restored", "已从备份恢复", res["message"], level="info")
        await rt.event_bus.publish(
            "config_updated",
            {
                "accent_theme": rt.config_manager.config.accent_theme,
                "language": rt.config_manager.config.language,
            },
        )
        return {**res, "bootstrap": rt.build_bootstrap()}

    @app.post("/api/v1/ledger/rebuild")
    async def rebuild_ledger():
        cleared = rt.ledger.clear_usage_events()
        for prov in rt.registry.list_providers():
            if hasattr(prov, "reset_cache"):
                prov.reset_cache()
            else:
                fc = getattr(prov, "_file_cache", None)
                if isinstance(fc, dict):
                    fc.clear()
        await rt.scheduler.poll_activity_once(force_full_scan=True)
        totals = rt.ledger.get_all_provider_tokens()
        rt.ledger.record_guard_event(
            "ledger_rebuilt",
            "已重建本地统计数据库",
            f"清理旧记录 {cleared} 条并重新解析本地会话日志",
            level="info",
        )
        return {
            "ok": True,
            "cleared_rows": cleared,
            "provider_tokens": totals,
            "message": f"已重建统计库（清理 {cleared} 条旧记录并完成全量重算）",
            "bootstrap": rt.build_bootstrap(),
        }

    @app.get("/api/v1/system/shortcut")
    async def shortcut_status():
        return get_shortcut_status()

    @app.post("/api/v1/system/shortcut")
    async def create_shortcut_endpoint(body: ShortcutRequest):
        theme = get_accent_theme(rt.config_manager.config.accent_theme)
        ok, msg = await asyncio.to_thread(create_windows_shortcut, body.location, theme["primary"])
        return {"ok": ok, "message": msg, "shortcut_status": get_shortcut_status()}

    @app.get("/api/v1/status-radar")
    async def get_status_radar(refresh: bool = Query(False)):
        if refresh or (rt.config_manager.config.status_radar_enabled and not rt.status_radar.statuses):
            await rt.scheduler.poll_status_radar_once()
        return {
            "enabled": rt.config_manager.config.status_radar_enabled,
            "service_statuses": rt.status_radar.statuses,
            "provider_service_status": rt.status_radar.provider_status_map(),
            "degraded_services": rt.status_radar.degraded_list(),
        }

    @app.put("/api/v1/config")
    async def update_config(patch: dict[str, Any]):
        if "language" in patch:
            patch = dict(patch)
            patch["language"] = "en" if str(patch["language"] or "").strip().lower().startswith("en") else "zh"
        was_enabled = rt.guard.snapshot().enabled
        new_cfg = rt.config_manager.update(patch)
        shutdown_cfg = new_cfg.shutdown.model_copy(deep=True)
        if "shutdown" not in patch or "enabled" not in (patch.get("shutdown") or {}):
            shutdown_cfg.enabled = was_enabled
        guard_snap = rt.guard.configure(shutdown_cfg)
        if guard_snap.enabled:
            guard_snap = rt.guard.evaluate(rt.scheduler.activities)

        if any(k in patch for k in ("dsh_quota", "antigravity_quota", "codex_quota")):
            await rt.scheduler.poll_quota_once()

        if "launch_at_startup" in patch or "start_minimized_to_tray" in patch:
            set_startup_enabled(
                new_cfg.launch_at_startup,
                minimized=new_cfg.start_minimized_to_tray,
            )

        if "mini_hud_enabled" in patch:
            cb = rt.window_callbacks.get("hud_show" if new_cfg.mini_hud_enabled else "hud_hide")
            if cb:
                try:
                    cb()
                except Exception:
                    pass

        if "accent_theme" in patch or "tray_icon_style" in patch:
            cb = rt.window_callbacks.get("theme_changed")
            if cb:
                try:
                    cb()
                except Exception:
                    pass

        if "hud_auto_dock" in patch:
            cb = rt.window_callbacks.get("hud_dock_sync")
            if cb:
                try:
                    cb()
                except Exception:
                    pass

        if "hud" in patch:
            cb = rt.window_callbacks.get("hud_style_sync")
            if cb:
                try:
                    cb()
                except Exception:
                    pass

        if any(k in patch for k in ("accent_theme", "tray_icon_style", "hud_auto_dock", "hud", "language")):
            await rt.event_bus.publish(
                "config_updated",
                {
                    "accent_theme": new_cfg.accent_theme,
                    "hud_auto_dock": new_cfg.hud_auto_dock,
                    "hud": new_cfg.hud.model_dump(),
                    "language": new_cfg.language,
                },
            )

        if "status_radar_enabled" in patch and new_cfg.status_radar_enabled:
            asyncio.create_task(rt.scheduler.poll_status_radar_once())

        if "hotkeys" in patch:
            cb = rt.window_callbacks.get("hotkeys_reload")
            if cb:
                try:
                    cb()
                except Exception:
                    pass

        return {
            "config": new_cfg.model_dump(),
            "shutdown": guard_snap.model_dump(),
            "budget": rt.ledger.get_budget_status(new_cfg.budget),
            "quotas": {k: v.model_dump() for k, v in rt.scheduler.quotas.items()},
        }

    @app.post("/api/v1/hooks/{provider_id}")
    async def provider_hook(provider_id: str, payload: dict[str, Any]):
        prov = rt.registry.get_provider(provider_id)
        if prov is None:
            return JSONResponse({"ok": False, "error": f"Unknown provider: {provider_id}"}, status_code=404)
        prov.handle_hook(payload)
        await rt.scheduler.poll_activity_once()
        return {"ok": True}

    @app.post("/api/v1/window/{action}")
    async def window_action(action: str):
        cb = rt.window_callbacks.get(action)
        if cb:
            try:
                cb()
                return {"ok": True}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}
        return {"ok": False, "note": "web-only mode"}

    @app.get("/api/v1/events")
    async def sse_events():
        q = rt.event_bus.add_sse_client()

        async def _stream():
            try:
                yield f"data: {json.dumps({'type': 'connected', 'data': {}}, ensure_ascii=False)}\n\n"
                while True:
                    try:
                        msg = await asyncio.wait_for(q.get(), timeout=20.0)
                        yield f"data: {json.dumps(msg, ensure_ascii=False)}\n\n"
                    except asyncio.TimeoutError:
                        yield ": keepalive\n\n"
            finally:
                rt.event_bus.remove_sse_client(q)

        return StreamingResponse(_stream(), media_type="text/event-stream")

    return app

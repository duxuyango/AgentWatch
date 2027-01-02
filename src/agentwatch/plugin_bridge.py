"""Lightweight read-only snapshot CLI for the Antigravity AgentWatch sidecar plugin.

Used as a fast fallback when the AgentWatch desktop engine isn't currently running,
so the Antigravity sidebar panel always shows live Antigravity, Codex, and DSH status,
quotas, real-time speed, and today's ledger metrics without requiring a running daemon.
"""

from __future__ import annotations

import asyncio
import json
import sys
import time
from typing import Any

from agentwatch.core.config import ConfigManager
from agentwatch.core.ledger import MetricsLedger
from agentwatch.core.models import QuotaSnapshot, ShutdownSnapshot
from agentwatch.core.pricing import PricingEngine
from agentwatch.providers import AntigravityProvider, CodexProvider, DshProvider


async def build_standalone_snapshot() -> dict[str, Any]:
    cfg_mgr = ConfigManager()
    cfg = cfg_mgr.config
    pricing = PricingEngine()
    ledger = MetricsLedger(pricing=pricing)

    providers = [AntigravityProvider(), CodexProvider(), DshProvider()]
    meta = {p.id: {"name": p.display_name, "color": p.color} for p in providers}
    short_codes = {"antigravity": "AGY", "codex": "CDX", "dsh": "DSH"}
    enabled_set = set(cfg.enabled_providers)
    now = time.time()
    recent_since = now - 86400.0

    async def _probe(p):
        async def _act():
            try:
                return await asyncio.wait_for(p.probe_activity(), timeout=5.0)
            except Exception:
                return None

        async def _usage():
            try:
                return await asyncio.wait_for(p.collect_usage_events(since_ts=recent_since), timeout=5.0)
            except Exception:
                return []

        async def _quota():
            try:
                q_obj = await asyncio.wait_for(p.probe_quota(cfg), timeout=5.0)
                return q_obj
            except Exception:
                return QuotaSnapshot(provider_id=p.id, source_id="none", source_label="未配置", updated_at=time.time())

        act, events, q = await asyncio.gather(_act(), _usage(), _quota())
        if events:
            ledger.ingest_events(events)
        ledger.enrich_quota_forecast(q, low_quota_alert_percent=cfg.low_quota_alert_percent)
        return p, act, q

    results = await asyncio.gather(*(_probe(p) for p in providers))

    acts_map = {}
    running_count = 0
    waiting_count = 0
    total_tps = 0.0
    min_quota_pct: float | None = None
    min_quota_label = ""
    min_quota_short = ""
    min_quota_warn = False
    spark60 = ledger.get_sparklines_60m()
    ctx_map = ledger.get_latest_context_and_cache_alerts([p.id for p in providers], now=now)
    tools_summary = []

    for p, act, q in results:
        if act is not None:
            acts_map[p.id] = act
            if act.status.value == "running":
                running_count += 1
            elif act.status.value == "waiting":
                waiting_count += 1
            total_tps += act.live_tps

        q_list = []
        for b in q.buckets:
            short_win = ""
            if b.window_minutes:
                short_win = f"{round(b.window_minutes / 1440)}d" if b.window_minutes >= 1440 else f"{round(b.window_minutes / 60)}h"
            q_list.append(
                {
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
                }
            )
            if b.remaining_percent is not None and not b.is_stale:
                if min_quota_pct is None or b.remaining_percent < min_quota_pct:
                    min_quota_pct = b.remaining_percent
                    min_quota_label = f"{p.display_name} · {b.label}"
                    min_quota_short = short_win
                    min_quota_warn = bool(b.is_warning or b.will_exhaust_before_reset)

        lead = None
        if act is not None:
            lead = act.active_tasks[0] if act.active_tasks else (act.recent_tasks[0] if act.recent_tasks else None)
        cinfo = ctx_map.get(p.id) or {}

        tools_summary.append(
            {
                "id": p.id,
                "short_code": short_codes.get(p.id, p.id[:3].upper()),
                "display_name": p.display_name,
                "color": p.color,
                "enabled": p.id in enabled_set,
                "status": act.status.value if act else "idle",
                "waiting_reason": act.waiting_reason if act else None,
                "is_stalled": False,
                "stall_reason": None,
                "live_tps": round(act.live_tps, 1) if act else 0.0,
                "ttft_ms": int(act.ttft_ms) if act else 0,
                "subagent_count": int(act.subagent_count) if act else 0,
                "model": lead.model if lead else "",
                "project": (lead.project_name or lead.title) if lead else "",
                "last_active_at": act.last_active_at if act else 0.0,
                "context_tokens": int(cinfo.get("context_tokens") or 0),
                "context_limit": int(cinfo.get("context_limit") or 0),
                "context_percent": cinfo.get("context_percent"),
                "cache_drop_warning": cinfo.get("cache_drop_warning"),
                "quota_source_label": q.source_label,
                "quota_error": q.error,
                "quotas": q_list[:3],
                "sparkline_60m": spark60.get(p.id, [])[-20:],
            }
        )

    ov = ledger.get_overview(range_key="today", provider_meta=meta)
    kpi = ov.get("kpi", {})
    speed = ledger.get_speed_telemetry(acts_map, provider_meta=meta)
    budget = ledger.get_budget_status(cfg.budget)
    sd = ShutdownSnapshot(
        enabled=False,
        watched_providers=list(cfg.shutdown.watched_providers),
        idle_debounce_minutes=cfg.shutdown.idle_debounce_minutes,
        countdown_seconds=cfg.shutdown.countdown_seconds,
        action_mode=cfg.shutdown.action_mode,
        dry_run=cfg.shutdown.dry_run,
        stall_enabled=cfg.shutdown.stall_enabled,
        stall_threshold_minutes=cfg.shutdown.stall_threshold_minutes,
        stall_countdown_seconds=cfg.shutdown.stall_countdown_seconds,
        message="桌面守护引擎未启动（仅实时只读监控）",
    )

    return {
        "engine_running": False,
        "running_count": running_count,
        "waiting_count": waiting_count,
        "stalled_count": 0,
        "total_tps": round(total_tps, 1),
        "peak_tps": float(speed.get("peak_tps", 0.0)),
        "tps_spark": speed.get("series", []),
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
        "accent_theme": cfg.accent_theme,
        "language": cfg.language,
        "mini_hud_enabled": bool(cfg.mini_hud_enabled),
        "tools": tools_summary,
        "shutdown": sd.model_dump(),
    }


def main() -> None:
    # Force UTF-8 stdout on Windows regardless of console code page
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    snap = asyncio.run(build_standalone_snapshot())
    sys.stdout.write(json.dumps(snap, ensure_ascii=False))


if __name__ == "__main__":
    main()

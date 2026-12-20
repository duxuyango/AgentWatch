import json
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agentwatch.cli import format_compact_statusline, format_pretty_status
from agentwatch.core.branding import render_tray_gauge_icon
from agentwatch.core.config import ConfigManager
from agentwatch.core.ledger import MetricsLedger
from agentwatch.core.models import ActivitySnapshot, ProviderStatus, QuotaBucket, QuotaSnapshot, UsageEvent
from agentwatch.core.status_radar import ServiceStatusRadar, parse_gcp_incidents, parse_statuspage_summary
from agentwatch.server.app import AgentWatchRuntime, create_app


def test_quota_time_pacing_marker_and_ttft_subagent_speed(tmp_path: Path):
    ledger = MetricsLedger(db_path=tmp_path / "m_v4.db")
    now_ts = datetime.now().timestamp()

    # 1. Quota bucket: 5h (300m) window, 20% elapsed (4h left -> 80% time remaining), but 45% already used -> "fast" (+25%)
    snap_fast = QuotaSnapshot(
        provider_id="codex",
        buckets=[
            QuotaBucket(
                id="primary",
                label="5 小时窗口",
                used_percent=45.0,
                remaining_percent=55.0,
                window_minutes=300,
                reset_at=now_ts + 240 * 60,  # 4h remaining = 80% time left, 20% elapsed
            ),
            QuotaBucket(
                id="secondary",
                label="7 天周额度",
                used_percent=20.0,
                remaining_percent=80.0,
                window_minutes=10080,
                reset_at=now_ts + 4032 * 60,  # 40% time left, 60% elapsed -> -40% delta -> "ahead"
            ),
        ],
    )
    ledger.enrich_quota_forecast(snap_fast, now=now_ts)
    b0, b1 = snap_fast.buckets
    assert b0.elapsed_percent == 20.0
    assert b0.time_remaining_percent == 80.0
    assert b0.pace_delta_percent == 25.0
    assert b0.pace_status == "fast"

    assert b1.elapsed_percent == 60.0
    assert b1.time_remaining_percent == 40.0
    assert b1.pace_status == "ahead"

    # 2. TTFT persisted in SQLite & surfaced in speed telemetry alongside active_subagents
    ledger.ingest_events([
        UsageEvent(
            event_id="ttft1",
            provider_id="antigravity",
            session_id="s-ttft",
            project_name="FastRun",
            model="gemini-4-neon",
            timestamp=now_ts - 30,
            input_tokens=5000,
            output_tokens=600,
            total_tokens=5600,
            duration_ms=10000,
            ttft_ms=1450,
            message_count=1,
        )
    ])
    acts = {
        "antigravity": ActivitySnapshot(
            provider_id="antigravity",
            display_name="Antigravity",
            status=ProviderStatus.RUNNING,
            live_tps=60.0,
            ttft_ms=1200,
            subagent_count=2,
        )
    }
    sp = ledger.get_speed_telemetry(acts, now=now_ts)
    assert sp["latest_ttft_ms"] == 1200
    assert sp["active_subagents"] == 2
    # Idle fallback pulls persisted ttft_ms from SQLite
    sp_idle = ledger.get_speed_telemetry({}, now=now_ts)
    assert sp_idle["latest_ttft_ms"] == 1450


@pytest.mark.asyncio
async def test_service_status_radar_parsing_and_mapping():
    ind, desc, inc = parse_statuspage_summary({
        "status": {"indicator": "major", "description": "Partial System Outage"},
        "incidents": [{"name": "Elevated API 500 errors", "status": "investigating"}],
    })
    assert ind == "major" and "Partial" in desc and inc == "Elevated API 500 errors"

    g_ind, g_desc, g_inc = parse_gcp_incidents([
        {"service_name": "Vertex AI", "severity": "high", "external_desc": "Gemini latency spike"},
        {"service_name": "BigQuery", "severity": "low", "end": "2026-01-01T00:00:00Z"},
    ])
    assert g_ind == "major" and "Vertex" in g_desc and "Gemini" in g_inc

    async def fake_get(url: str) -> Any:
        if "openai" in url:
            return {"status": {"indicator": "minor", "description": "Degraded Performance"}, "incidents": [{"name": "Slow Codex responses", "status": "monitoring"}]}
        if "cloud.google.com" in url:
            return []
        return {"status": {"indicator": "none", "description": "All Systems Operational"}, "incidents": []}

    radar = ServiceStatusRadar(http_getter=fake_get)
    statuses = await radar.poll_all(now=1700000000.0)
    assert statuses["openai"]["is_degraded"] is True
    assert statuses["google_ai"]["is_degraded"] is False
    pmap = radar.provider_status_map()
    assert pmap["codex"]["incident_title"] == "Slow Codex responses"
    assert len(radar.degraded_list()) == 1


def test_tray_gauge_icon_cli_formatter_and_state_json(tmp_path: Path):
    # Dynamic tray gauge icon renders valid 64x64 RGBA PNG
    img_ok = render_tray_gauge_icon(percent=82, accent_color="#5eead4", is_running=True)
    assert img_ok.size == (64, 64) and img_ok.mode == "RGBA"
    img_none = render_tray_gauge_icon(percent=None, accent_color="#60a5fa", is_warn=True)
    assert img_none.size == (64, 64)

    # CLI compact & pretty formatting
    sample_snap = {
        "running_count": 1,
        "total_tps": 42.5,
        "speed": {"display_tps": 42.5, "latest_ttft_ms": 1300, "active_subagents": 2},
        "today_tokens": 7_500_000,
        "today_cost": 4.95,
        "cache_hit_rate": 94.2,
        "tools": [
            {"id": "antigravity", "short_code": "AGY", "display_name": "Antigravity", "status": "running", "live_tps": 42.5, "context_tokens": 250000, "context_percent": 25.0, "quotas": []},
            {"id": "codex", "short_code": "CDX", "display_name": "Codex", "status": "idle", "live_tps": 0.0, "context_tokens": 0, "context_percent": None, "quotas": [{"short": "5h", "remaining_percent": 91.0}]},
        ],
        "shutdown": {"enabled": True, "state": "armed", "message": "已守护 2 个工具"},
        "degraded_services": [{"service_id": "openai"}],
    }
    compact = format_compact_statusline(sample_snap)
    assert "AGY:RUN 42t/s CTX25%" in compact
    assert "CDX:91%(5h)" in compact
    assert "Today:7.5M $4.95" in compact
    assert "SD:ARMED" in compact
    assert "OUTAGE:openai" in compact

    pretty = format_pretty_status(sample_snap)
    assert "TTFT: 1.3s" in pretty and "子代理: 2" in pretty

    # state.json atomic write + API status-radar & new config fields
    cfg_mgr = ConfigManager(config_path=tmp_path / "data" / "config.yaml")
    rt = AgentWatchRuntime(config_manager=cfg_mgr)
    rt.scheduler.write_state_snapshot()
    st_file = cfg_mgr.data_dir / "state.json"
    assert st_file.exists()
    st_data = json.loads(st_file.read_text(encoding="utf-8"))
    assert "today_tokens" in st_data and "tools" in st_data

    app = create_app(runtime=rt, start_scheduler=False)
    with TestClient(app) as client:
        r_cfg = client.put("/api/v1/config", json={
            "tray_icon_style": "gauge",
            "hud_auto_dock": True,
            "status_radar_enabled": False,
        })
        assert r_cfg.status_code == 200
        assert r_cfg.json()["config"]["tray_icon_style"] == "gauge"
        assert r_cfg.json()["config"]["hud_auto_dock"] is True
        assert client.get("/api/v1/hud").json()["hud_auto_dock"] is True
        r_rad = client.get("/api/v1/status-radar")
        assert r_rad.status_code == 200 and r_rad.json()["enabled"] is False

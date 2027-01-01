from datetime import datetime, timedelta
from pathlib import Path

from agentwatch.core.ledger import MetricsLedger
from agentwatch.core.models import UsageEvent
from agentwatch.core.pricing import PricingEngine, normalize_model_name


def test_model_normalization_and_pricing():
    assert normalize_model_name("gemini-4-neon-xhigh") == "gemini-4-neon"
    assert normalize_model_name("gemini-4-hydrogen-medium") == "gemini-4-hydrogen"
    assert normalize_model_name("gpt-6.2-sol") == "gpt-6.2-sol"

    pe = PricingEngine()
    cost = pe.estimate_cost("gemini-4-neon-xhigh", input_tokens=1_000_000, output_tokens=100_000, cache_read_tokens=1_000_000)
    assert cost == 2.50 + 1.50 + 0.25
    savings = pe.estimate_cache_savings("gemini-4-neon-xhigh", 1_000_000)
    assert savings == 2.25


def test_ledger_overview_attribution_and_trends(tmp_path: Path):
    ledger = MetricsLedger(db_path=tmp_path / "metrics.db")
    now = datetime.now().replace(hour=14, minute=0, second=0, microsecond=0)
    yesterday = now - timedelta(days=1)

    events = [
        UsageEvent(
            event_id="e1",
            provider_id="antigravity",
            session_id="s1",
            project_name="AgentWatch",
            model="gemini-4-neon-xhigh",
            timestamp=now.timestamp(),
            input_tokens=1_000_000,
            output_tokens=100_000,
            cache_read_tokens=3_500_000,
            total_tokens=4_600_000,
            message_count=3,
        ),
        UsageEvent(
            event_id="e2",
            provider_id="codex",
            session_id="s2",
            project_name="backend-api",
            model="gpt-6.2-sol",
            timestamp=now.timestamp() + 60,
            input_tokens=50_000,
            output_tokens=10_000,
            cache_read_tokens=371_500,
            total_tokens=431_500,
            message_count=2,
        ),
        UsageEvent(
            event_id="e3",
            provider_id="dsh",
            session_id="s3",
            project_name="DSH-Proj",
            model="deepseek-v4-flash",
            timestamp=yesterday.timestamp(),
            input_tokens=200_000,
            output_tokens=50_000,
            cache_read_tokens=750_000,
            total_tokens=1_000_000,
            message_count=5,
        ),
    ]
    # Ingest twice to verify idempotency
    ledger.ingest_events(events)
    ledger.ingest_events(events)

    ov_today = ledger.get_overview("today")
    assert ov_today["kpi"]["total_tokens"] == 5_031_500
    assert ov_today["kpi"]["message_count"] == 5
    assert ov_today["kpi"]["top_model"] == "gemini-4-neon"
    assert ov_today["kpi"]["streak_days"] == 2
    assert ov_today["attribution"]["by_tool"][0]["id"] == "antigravity"
    assert ov_today["attribution"]["by_tool"][0]["percent"] == 91.4

    trends = ledger.get_trends(window="7d", group_by="tool")
    assert len(trends["series"]) == 7
    assert trends["active_days_count"] == 2
    assert trends["daily_breakdown"][0]["primary_tool_id"] == "antigravity"
    assert trends["daily_breakdown"][0]["wow_percent"] == 403

    # Hero inline usage chart (hourly for today, daily for 7d)
    assert ov_today["usage_chart"]["granularity"] == "hour"
    assert len(ov_today["usage_chart"]["points"]) == 24
    assert ov_today["usage_chart"]["points"][14]["tokens"] == 5_031_500
    ov_7d = ledger.get_overview("7d")
    assert ov_7d["usage_chart"]["granularity"] == "day"
    assert len(ov_7d["usage_chart"]["points"]) == 7

    # Codex-style full-year heatmap + day detail + provider detail
    hm = ledger.get_year_heatmap(year=now.year)
    expected_year_tokens = 6_031_500 if yesterday.year == now.year else 5_031_500
    assert hm["total_tokens"] == expected_year_tokens
    if yesterday.year != now.year:
        assert ledger.get_year_heatmap(year=yesterday.year)["total_tokens"] == 1_000_000
    assert len(hm["months"]) >= 1
    assert any(c["date"] == now.strftime("%Y-%m-%d") and c["tokens"] == 5_031_500 for c in hm["cells"])

    day_d = ledger.get_day_detail(now.strftime("%Y-%m-%d"))
    assert day_d["total_tokens"] == 5_031_500
    assert len(day_d["by_tool"]) == 2
    assert len(day_d["hourly"]) == 24

    prov_d = ledger.get_provider_detail("antigravity", range_key="today")
    assert prov_d["kpi"]["total_tokens"] == 4_600_000
    assert prov_d["by_model"][0]["model"] == "gemini-4-neon"
    assert prov_d["recent_sessions"][0]["project"] == "AgentWatch"


def test_ledger_sparklines_60m_and_recent_sessions(tmp_path: Path):
    ledger = MetricsLedger(db_path=tmp_path / "metrics_spark.db")
    now_ts = datetime.now().timestamp()
    events = [
        UsageEvent(
            event_id="sp1",
            provider_id="antigravity",
            session_id="sess-a",
            project_name="AgentWatch",
            model="gemini-4-neon",
            timestamp=now_ts - 600,  # 10 min ago
            input_tokens=10_000,
            output_tokens=2_000,
            cache_read_tokens=8_000,
            total_tokens=20_000,
            message_count=2,
        ),
        UsageEvent(
            event_id="sp2",
            provider_id="antigravity",
            session_id="sess-a",
            project_name="AgentWatch",
            model="gemini-4-neon",
            timestamp=now_ts - 120,  # 2 min ago (2x peak)
            input_tokens=20_000,
            output_tokens=4_000,
            cache_read_tokens=16_000,
            total_tokens=40_000,
            message_count=3,
        ),
        UsageEvent(
            event_id="sp3",
            provider_id="codex",
            session_id="sess-b",
            project_name="Backend",
            model="gpt-6.2-sol",
            timestamp=now_ts - 30,  # newest
            input_tokens=5_000,
            output_tokens=1_000,
            cache_read_tokens=4_000,
            total_tokens=10_000,
            message_count=1,
        ),
    ]
    ledger.ingest_events(events)

    sparks = ledger.get_sparklines_60m()
    assert "antigravity" in sparks and "codex" in sparks
    assert len(sparks["antigravity"]) == 60
    assert len(sparks["codex"]) == 60
    assert max(sparks["antigravity"]) == 100
    assert 50 in sparks["antigravity"]
    assert max(sparks["codex"]) == 100

    sessions = ledger.get_recent_sessions(limit=10)
    assert len(sessions) == 2
    assert sessions[0]["session_id"] == "sess-b"
    assert sessions[0]["provider_id"] == "codex"
    assert sessions[1]["session_id"] == "sess-a"
    assert sessions[1]["tokens"] == 60_000
    assert sessions[1]["messages"] == 5


def test_quota_burn_rate_forecast_and_budget_caps(tmp_path: Path):
    from agentwatch.core.models import BudgetConfig, QuotaBucket, QuotaSnapshot

    ledger = MetricsLedger(db_path=tmp_path / "metrics_bud.db")
    now_ts = datetime.now().timestamp()

    # Ingest ~$17 USD of spend today (within last hour)
    ledger.ingest_events([
        UsageEvent(
            event_id="b1",
            provider_id="antigravity",
            session_id="sb1",
            project_name="BigRun",
            model="gemini-4-neon",
            timestamp=now_ts - 600,
            input_tokens=4_000_000,   # $10.00
            output_tokens=400_000,    # $6.00
            cache_read_tokens=4_000_000,  # $1.00
            total_tokens=8_400_000,
            message_count=4,
        )
    ])

    bud = ledger.get_budget_status(BudgetConfig(daily_usd=20.0, monthly_usd=100.0, warn_percent=80), now=now_ts)
    assert bud["daily"]["enabled"] is True
    assert bud["daily"]["spent_usd"] == 17.0
    assert bud["daily"]["status"] == "warning"  # 85% >= 80%
    assert bud["daily"]["eta_exceed_minutes"] is not None
    assert bud["monthly"]["status"] == "ok"
    assert bud["has_alert"] is True

    # Quota burn-rate forecasting: burned 20% over 10 minutes -> 2%/min -> remaining 40% exhausts in 20m < 120m reset!
    reset_ts = now_ts + 7200
    s_old = QuotaSnapshot(
        provider_id="codex",
        updated_at=now_ts - 600,
        buckets=[QuotaBucket(id="primary", label="5 小时窗口", used_percent=40.0, remaining_percent=60.0, reset_at=reset_ts, window_minutes=300)],
    )
    ledger.record_quota_snapshot(s_old, now=now_ts - 600)

    s_now = QuotaSnapshot(
        provider_id="codex",
        updated_at=now_ts,
        buckets=[QuotaBucket(id="primary", label="5 小时窗口", used_percent=60.0, remaining_percent=40.0, reset_at=reset_ts, window_minutes=300)],
    )
    ledger.record_quota_snapshot(s_now, now=now_ts)
    ledger.enrich_quota_forecast(s_now, low_quota_alert_percent=15, now=now_ts)
    b0 = s_now.buckets[0]
    assert b0.burn_rate_pct_per_hour == 120.0
    assert b0.eta_exhaust_minutes == 20
    assert b0.will_exhaust_before_reset is True
    assert b0.is_warning is True
    assert "早于重置" in (b0.burn_forecast or "")

    # Session filter, single-session detail, and CSV/JSON export
    filtered = ledger.get_recent_sessions(limit=20, provider_id="antigravity", query="bigrun")
    assert len(filtered) == 1
    assert filtered[0]["cache_hit_rate"] == 50.0

    detail = ledger.get_session_detail("sb1", provider_id="antigravity")
    assert detail["kpi"]["total_tokens"] == 8_400_000
    assert detail["kpi"]["total_cost"] == 17.0
    assert len(detail["turns"]) == 1

    csv_text, csv_mt, csv_fn = ledger.export_usage(window="30d", fmt="csv")
    assert csv_text.startswith("\ufeff") and "BigRun" in csv_text and csv_fn.endswith(".csv")
    assert "text/csv" in csv_mt

    json_text, json_mt, json_fn = ledger.export_usage(window="30d", fmt="json")
    assert '"BigRun"' in json_text and json_fn.endswith(".json") and "application/json" in json_mt

    # Speed telemetry card (tok/s, TPM, series, per-model breakdown)
    ledger.ingest_events([
        UsageEvent(
            event_id="sp_turn_1",
            provider_id="codex",
            session_id="sb2",
            project_name="SpeedTest",
            model="gpt-6.2-sol",
            timestamp=now_ts - 60,
            input_tokens=100_000,
            output_tokens=1_200,
            cache_read_tokens=400_000,
            total_tokens=501_200,
            duration_ms=40_000,
            message_count=1,
        )
    ])
    sp = ledger.get_speed_telemetry(activities={}, now=now_ts)
    assert sp["display_tps"] == 30.0
    assert sp["tpm"] > 0
    assert len(sp["series"]) >= 1
    assert sp["by_model"][0]["model"] == "gpt-6.2-sol"


def test_context_window_cache_drop_and_guard_events(tmp_path: Path):
    pricing_yaml = tmp_path / "pricing.yaml"
    pricing_yaml.write_text(
        "context_windows:\n  custom-model-xl: 500000\n",
        encoding="utf-8",
    )
    pe = PricingEngine(pricing_path=pricing_yaml)
    assert pe.get_context_limit("gemini-4-neon-xhigh") == 1_000_000
    assert pe.get_context_limit("gpt-6.2-sol") == 272_000
    assert pe.get_context_limit("deepseek-v4-flash") == 160_000
    assert pe.get_context_limit("custom-model-xl") == 500_000

    ledger = MetricsLedger(db_path=tmp_path / "metrics_ctx.db", pricing=pe)
    now_ts = datetime.now().timestamp()

    # 5 substantial turns with low cache hit rate (<40%) and high uncached input -> triggers cache_drop_warning
    bad_turns = [
        UsageEvent(
            event_id=f"cd_{i}",
            provider_id="antigravity",
            session_id="sess-drop",
            project_name="CacheDropProj",
            model="gemini-4-neon-xhigh",
            timestamp=now_ts - (5 - i) * 60,
            input_tokens=600_000 + i * 50_000,   # latest = 800K uncached
            output_tokens=2_000,
            cache_read_tokens=50_000,            # ~6% cache hit
            total_tokens=652_000 + i * 50_000,
            message_count=1,
        )
        for i in range(5)
    ]
    # Healthy cached session on codex -> no cache_drop_warning, ~50% context window
    good_turns = [
        UsageEvent(
            event_id=f"ok_{i}",
            provider_id="codex",
            session_id="sess-good",
            project_name="HealthyProj",
            model="gpt-6.2-sol",
            timestamp=now_ts - (5 - i) * 60,
            input_tokens=6_000,
            output_tokens=1_000,
            cache_read_tokens=130_000,  # ~95% cache hit, total prompt = 136K / 272K = 50%
            total_tokens=137_000,
            message_count=1,
        )
        for i in range(5)
    ]
    ledger.ingest_events(bad_turns + good_turns)

    ctx = ledger.get_latest_context_and_cache_alerts(["antigravity", "codex"], now=now_ts)
    assert ctx["antigravity"]["context_tokens"] == 850_000
    assert ctx["antigravity"]["context_limit"] == 1_000_000
    assert ctx["antigravity"]["context_percent"] == 85.0
    assert ctx["antigravity"]["cache_drop_warning"] is not None
    assert "缓存失效" in ctx["antigravity"]["cache_drop_warning"]

    assert ctx["codex"]["context_tokens"] == 136_000
    assert ctx["codex"]["context_limit"] == 272_000
    assert ctx["codex"]["context_percent"] == 50.0
    assert ctx["codex"]["cache_drop_warning"] is None

    # Guard event persistence & ordering
    ledger.record_guard_event("armed", "开启自动关机", "监控 2 个工具", level="info", now=now_ts - 10)
    ledger.record_guard_event("stall_detected", "检测到卡死", "Antigravity 无新产出", level="warning", now=now_ts)
    ge = ledger.get_guard_events(limit=10)
    assert len(ge) == 2
    assert ge[0]["event_type"] == "stall_detected"
    assert ge[0]["level"] == "warning"
    assert ge[1]["event_type"] == "armed"

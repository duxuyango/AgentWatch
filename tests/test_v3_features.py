import io
import zipfile
from datetime import datetime
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from agentwatch.actions.windows_hotkeys import MOD_ALT, MOD_CONTROL, MOD_NOREPEAT, MOD_SHIFT, parse_hotkey
from agentwatch.core.backup import export_backup_zip, restore_backup_zip
from agentwatch.core.branding import ensure_brand_ico, get_accent_theme
from agentwatch.core.config import ConfigManager
from agentwatch.core.ledger import MetricsLedger
from agentwatch.core.models import (
    ActivitySnapshot,
    ProviderStatus,
    QuotaBucket,
    QuotaSnapshot,
    ShutdownConfig,
    ShutdownState,
    UsageEvent,
)
from agentwatch.core.pricing import PricingEngine
from agentwatch.core.shutdown_guard import ShutdownGuard
from agentwatch.core.system_guard import SystemGuardMonitor
from agentwatch.server.app import AgentWatchRuntime, create_app


class _FakePower:
    def __init__(self) -> None:
        self.keep_awake = False
        self.shutdown_calls: list[tuple[int, bool]] = []
        self.cancel_calls = 0

    @property
    def keep_awake_active(self) -> bool:
        return self.keep_awake

    def set_keep_awake(self, enable: bool) -> bool:
        self.keep_awake = enable
        return enable

    def schedule_shutdown(self, seconds: int = 60, dry_run: bool = False) -> bool:
        self.shutdown_calls.append((seconds, dry_run))
        return True

    def cancel_shutdown(self, dry_run: bool = False) -> bool:
        self.cancel_calls += 1
        return True

    def trigger_hibernate(self, dry_run: bool = False) -> bool:
        return True


def test_system_guard_process_self_exclusion_and_cpu_smoothing():
    mon = SystemGuardMonitor(own_pid=9999)
    fake_procs = [
        {"pid": 9999, "name": "python.exe", "cmdline": "python.exe -m train"},
        {"pid": 1001, "name": "python.exe", "cmdline": "D:\\AgentWatch\\.venv\\Scripts\\python.exe -m agentwatch"},
        {"pid": 2002, "name": "python.exe", "cmdline": "python.exe train_lora.py --epochs 10"},
        {"pid": 3003, "name": "ollama.exe", "cmdline": "ollama serve"},
    ]

    # Matches train_lora.py and ollama.exe while ignoring own PID 9999 & AgentWatch PID 1001
    r1 = mon.probe(watch_processes=["train_lora.py"], process_list_override=fake_procs)
    assert r1["busy"] is True
    assert "python.exe" in r1["matched_processes"]

    # If only AgentWatch's own python is present, watching python.exe must NOT self-block!
    only_self = fake_procs[:2]
    r2 = mon.probe(watch_processes=["python.exe"], process_list_override=only_self)
    assert r2["busy"] is False

    # Rolling CPU guard requires >= 2 sustained samples >= threshold
    mon_cpu = SystemGuardMonitor(own_pid=9999)
    c1 = mon_cpu.probe(cpu_enabled=True, cpu_threshold=30, cpu_override=45.0, process_list_override=[])
    assert c1["busy"] is False  # Single spike does not immediately trigger
    c2 = mon_cpu.probe(cpu_enabled=True, cpu_threshold=30, cpu_override=41.0, process_list_override=[])
    assert c2["busy"] is True
    assert any("CPU" in reason for reason in c2["reasons"])

    # ShutdownGuard stays ARMED while watched background process is busy (even if AI agents are idle/stalled!)
    power = _FakePower()
    guard = ShutdownGuard(power, ShutdownConfig(idle_debounce_minutes=1, dry_run=True))
    guard.set_enabled(True)
    idle_acts = {
        "antigravity": ActivitySnapshot(provider_id="antigravity", display_name="Antigravity", status=ProviderStatus.IDLE)
    }
    s_busy = guard.evaluate(idle_acts, now=100.0, system_busy_reasons=["后台进程运行中: python.exe"])
    assert s_busy.state == ShutdownState.ARMED
    assert s_busy.busy_reasons == ["后台进程运行中: python.exe"]
    assert "暂缓关机" in s_busy.message

    # Once background process ends, transitions cleanly into DEBOUNCING -> COUNTDOWN
    assert guard.evaluate(idle_acts, now=200.0, system_busy_reasons=[]).state == ShutdownState.DEBOUNCING
    assert guard.evaluate(idle_acts, now=265.0, system_busy_reasons=[]).state == ShutdownState.COUNTDOWN


def test_run_reports_and_efficiency_insights(tmp_path: Path):
    pe = PricingEngine()
    ledger = MetricsLedger(db_path=tmp_path / "metrics.db", pricing=pe)
    now_ts = datetime.now().timestamp()

    # Prior-week baseline (lower cache hit ~50%) + current-week flagship & long-context sessions
    events = [
        UsageEvent(
            event_id="prev_1",
            provider_id="antigravity",
            session_id="old-s",
            project_name="Legacy",
            model="gemini-4-neon",
            timestamp=now_ts - 9 * 86400,
            input_tokens=500_000,
            output_tokens=20_000,
            cache_read_tokens=500_000,
            total_tokens=1_020_000,
            message_count=2,
        ),
        UsageEvent(
            event_id="cur_1",
            provider_id="antigravity",
            session_id="big-s",
            project_name="FlagshipProj",
            model="gemini-4-neon-xhigh",
            timestamp=now_ts - 1800,
            input_tokens=100_000,
            output_tokens=100_000,
            cache_read_tokens=700_000,  # 800K prompt / 1M limit = 80% (>= 70% heavy context!)
            total_tokens=900_000,
            message_count=4,
        ),
        UsageEvent(
            event_id="cur_2",
            provider_id="codex",
            session_id="med-s",
            project_name="HelperProj",
            model="gpt-6.2-sol",
            timestamp=now_ts - 600,
            input_tokens=20_000,
            output_tokens=15_000,
            cache_read_tokens=180_000,
            total_tokens=215_000,
            message_count=3,
        ),
    ]
    ledger.ingest_events(events)

    # 1. Run Summary Report generation & persistence
    quotas = {
        "codex": QuotaSnapshot(
            provider_id="codex",
            buckets=[QuotaBucket(id="primary", label="5h", remaining_percent=84.0, window_minutes=300)],
        )
    }
    rep = ledger.generate_run_report(
        started_at=now_ts - 3600,
        ended_at=now_ts,
        trigger_reason="idle",
        action_mode="shutdown",
        quotas=quotas,
        persist=True,
    )
    assert rep["total_tokens"] == 1_115_000
    assert rep["top_project"] == "FlagshipProj"
    assert "Codex 5h 剩 84%" in rep["summary_text"]
    assert ledger.get_latest_run_report()["id"] == rep["id"]

    # 2. Efficiency & cost insights
    ins = ledger.get_efficiency_insights(days=7, now=now_ts)
    assert len(ins["top_expensive_sessions"]) == 2
    assert ins["top_expensive_sessions"][0]["project"] == "FlagshipProj"
    assert ins["cache_health"]["rate"] > 80.0
    assert ins["cache_health"]["delta_pct"] is not None and ins["cache_health"]["delta_pct"] > 0
    assert ins["heavy_context_count"] >= 1
    assert ins["heavy_context_sessions"][0]["peak_context_percent"] == 80.0
    assert ins["model_switch"]["potential_savings_usd"] > 0


def test_backup_export_sanitization_and_restore(tmp_path: Path):
    proj_root = tmp_path / "proj"
    proj_root.mkdir()
    (proj_root / "pricing.yaml").write_text("context_windows:\n  my-model: 300000\n", encoding="utf-8")

    cfg_mgr = ConfigManager(config_path=proj_root / "data" / "config.yaml")
    cfg_mgr.update({
        "accent_theme": "glacier",
        "dsh_quota": {"api_key": "sk-top-secret-123"},
        "notifications": {"webhook_url": "https://api.day.app/my-secret-token", "telegram_chat_id": "999"},
    })
    ledger = MetricsLedger(db_path=proj_root / "data" / "metrics.db", pricing=PricingEngine(proj_root / "pricing.yaml"))
    ledger.ingest_events([
        UsageEvent(
            event_id="bk1",
            provider_id="codex",
            session_id="s-bk",
            project_name="BackupProj",
            model="gpt-6.2-sol",
            timestamp=datetime.now().timestamp(),
            input_tokens=1000,
            output_tokens=500,
            total_tokens=1500,
            message_count=1,
        )
    ])

    # Export sanitized zip -> secrets must NOT appear in archived config.yaml
    zip_bytes, fname = export_backup_zip(proj_root, cfg_mgr, ledger, sanitize_secrets=True)
    assert fname.endswith("-sanitized.zip")
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        archived_cfg = yaml.safe_load(zf.read("config.yaml").decode("utf-8"))
        assert archived_cfg["accent_theme"] == "glacier"
        assert archived_cfg["dsh_quota"]["api_key"] == ""
        assert archived_cfg["notifications"]["webhook_url"] == ""
        assert "metrics.db" in zf.namelist()
        assert "pricing.yaml" in zf.namelist()

    # Restore into a brand new clean directory
    dest_root = tmp_path / "restored"
    dest_root.mkdir()
    dest_cfg = ConfigManager(config_path=dest_root / "data" / "config.yaml")
    dest_ledger = MetricsLedger(db_path=dest_root / "data" / "metrics.db", pricing=PricingEngine(dest_root / "pricing.yaml"))
    res = restore_backup_zip(zip_bytes, dest_root, dest_cfg, dest_ledger)
    assert res["ok"] is True
    assert dest_cfg.config.accent_theme == "glacier"
    assert dest_cfg.config.shutdown.enabled is False
    assert dest_ledger.get_overview("all")["kpi"]["total_tokens"] == 1500

    # Reject path-traversal malicious zip
    bad_buf = io.BytesIO()
    with zipfile.ZipFile(bad_buf, "w") as zf:
        zf.writestr("../evil.txt", "nope")
    with pytest.raises(ValueError):
        restore_backup_zip(bad_buf.getvalue(), dest_root, dest_cfg, dest_ledger)


def test_branding_ico_hotkeys_and_v3_api_endpoints(tmp_path: Path):
    # Hotkey parser
    assert parse_hotkey("Ctrl+Shift+A") == (MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT, ord("A"))
    assert parse_hotkey("Alt+F9") == (MOD_ALT | MOD_NOREPEAT, 0x78)
    assert parse_hotkey("InvalidOnly") is None

    # Brand ICO generation
    ico = ensure_brand_ico(tmp_path / "agentwatch.ico", accent_color=get_accent_theme("amber")["primary"], force=True)
    assert ico.exists() and ico.stat().st_size > 1000

    # V3 API endpoints smoke test
    cfg_mgr = ConfigManager(config_path=tmp_path / "config.yaml")
    rt = AgentWatchRuntime(config_manager=cfg_mgr)
    toasts: list[tuple[str, str]] = []
    rt.notifier.set_toast_callback(lambda t, m: toasts.append((t, m)))
    app = create_app(runtime=rt, start_scheduler=False)

    with TestClient(app) as client:
        # Update accent theme + hotkeys
        r_cfg = client.put("/api/v1/config", json={
            "accent_theme": "glacier",
            "hotkeys": {"enabled": True, "toggle_window": "Ctrl+Shift+Z"},
        })
        assert r_cfg.status_code == 200
        assert r_cfg.json()["config"]["accent_theme"] == "glacier"
        assert client.get("/api/v1/hud").json()["accent_theme"] == "glacier"

        # Generate report + push
        r_rep = client.post("/api/v1/reports/generate", json={"hours": 24, "push": True})
        assert r_rep.status_code == 200
        assert r_rep.json()["ok"] is True
        assert r_rep.json()["pushed"] is True
        assert len(toasts) == 1
        assert len(client.get("/api/v1/reports").json()["reports"]) >= 1

        # Insights endpoint
        r_ins = client.get("/api/v1/insights?days=7")
        assert r_ins.status_code == 200
        assert "model_switch" in r_ins.json() and "cache_health" in r_ins.json()

        # Backup export endpoint
        r_exp = client.get("/api/v1/backup/export?sanitize=true")
        assert r_exp.status_code == 200
        assert r_exp.headers["content-type"].startswith("application/zip")
        assert len(r_exp.content) > 200

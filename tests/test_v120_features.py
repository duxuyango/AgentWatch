"""Comprehensive tests for AgentWatch v1.2.0 features."""
from __future__ import annotations

import io
import json
import platform
import time
import zipfile
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from agentwatch.core.config import ConfigManager
from agentwatch.core.ledger import MetricsLedger
from agentwatch.core.models import (
    ActivitySnapshot,
    ProviderStatus,
    ShutdownConfig,
    ShutdownState,
    TaskInfo,
    UsageEvent,
)
from agentwatch.core.secrets import DPAPI_PREFIX, decrypt_secret, encrypt_secret
from agentwatch.core.shutdown_guard import ShutdownGuard
from agentwatch.providers.codex import CodexProvider
from agentwatch.server.app import AgentWatchRuntime, create_app


@pytest.mark.asyncio
async def test_codex_incremental_cursor_partial_line_and_daily_summary(tmp_path: Path):
    base = tmp_path / ".codex"
    day_dir = base / "sessions" / "2027" / "01" / "02"
    day_dir.mkdir(parents=True)
    rollout = day_dir / "rollout-2027-01-02T10-00-00-11111111-2222-3333-4444-555555555555.jsonl"

    meta = json.dumps({"timestamp": "2027-01-02T10:00:00Z", "ordinal": 1, "type": "session_meta", "payload": {"id": "sess-inc", "cwd": r"D:\Work\AgentWatch"}})
    turn1 = json.dumps({
        "timestamp": "2027-01-02T10:00:05Z",
        "ordinal": 2,
        "type": "token_usage_record",
        "payload": {
            "response_id": "resp-1",
            "model": "gpt-6.2-sol",
            "usage": {"input_tokens": 1000, "cached_input_tokens": 800, "output_tokens": 200, "total_tokens": 1200},
        },
    })
    turn2_full = json.dumps({
        "timestamp": "2027-01-02T10:01:05Z",
        "ordinal": 3,
        "type": "token_usage_record",
        "payload": {
            "response_id": "resp-2",
            "model": "gpt-6.2-sol",
            "usage": {"input_tokens": 2000, "cached_input_tokens": 1500, "output_tokens": 300, "total_tokens": 2300},
        },
    })
    # Write meta + turn1 + ONLY the first half of turn2 (incomplete JSONL line!)
    half = len(turn2_full) // 2
    rollout.write_text(meta + "\n" + turn1 + "\n" + turn2_full[:half], encoding="utf-8")

    ledger = MetricsLedger(db_path=tmp_path / "metrics.db")
    prov = CodexProvider(base_dir=base)

    ev1, cur1 = await prov.collect_usage_with_cursors(cursors=ledger.get_file_cursors("codex"))
    ledger.ingest_events_with_cursors(ev1, cur1)

    # First poll should ingest turn1 (1200 tokens) and NOT advance offset past incomplete turn2
    assert ledger.get_all_provider_tokens()["codex"] == 1200
    saved_cursors = ledger.get_file_cursors("codex")
    assert len(saved_cursors) == 1
    first_offset = next(iter(saved_cursors.values())).offset
    assert first_offset < rollout.stat().st_size

    # Complete turn2 and re-collect with persisted DB cursors
    with open(rollout, "a", encoding="utf-8") as f:
        f.write(turn2_full[half:] + "\n")

    ev2, cur2 = await prov.collect_usage_with_cursors(cursors=ledger.get_file_cursors("codex"))
    ledger.ingest_events_with_cursors(ev2, cur2)

    assert len(ev2) == 1
    assert ev2[0].total_tokens == 2300
    assert ledger.get_all_provider_tokens()["codex"] == 3500
    assert ledger.get_table_stats()["daily_summary"] >= 1
    assert next(iter(ledger.get_file_cursors("codex").values())).offset == rollout.stat().st_size


@pytest.mark.asyncio
async def test_codex_waiting_status_blocks_idle_and_prevents_false_stall(tmp_path: Path):
    base = tmp_path / ".codex"
    day_dir = base / "sessions" / "2027" / "01" / "02"
    day_dir.mkdir(parents=True)
    rollout = day_dir / "rollout-2027-01-02T10-00-00-aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee.jsonl"

    lines = [
        {"timestamp": "2027-01-02T10:00:00Z", "ordinal": 1, "type": "session_meta", "payload": {"id": "sess-wait", "cwd": r"D:\Work\Demo"}},
        {"timestamp": "2027-01-02T10:00:01Z", "ordinal": 2, "type": "event_msg", "payload": {"type": "turn_started"}},
        {"timestamp": "2027-01-02T10:00:03Z", "ordinal": 3, "type": "event_msg", "payload": {"type": "exec_approval_request", "command": "rm -rf build"}},
    ]
    rollout.write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")

    prov = CodexProvider(base_dir=base)
    snap = await prov.probe_activity()
    assert snap.status == ProviderStatus.WAITING
    assert snap.waiting_reason == "等待批准命令"

    # ShutdownGuard must treat WAITING as active (stays ARMED, neither DEBOUNCING nor STALLED!)
    power = Mock()
    power.keep_awake_active = False
    power.cancel_shutdown.return_value = True
    guard = ShutdownGuard(
        power,
        ShutdownConfig(enabled=False, watched_providers=["codex"], idle_debounce_minutes=1, stall_enabled=True, dry_run=True),
    )
    guard.set_enabled(True)
    snap.is_stalled = True  # Even if flagged, WAITING must never trigger stall shutdown
    st = guard.evaluate({"codex": snap}, now=100.0, wall_now=time.time())
    assert st.state == ShutdownState.ARMED
    assert "等待批准命令" in st.message

    # Once approval is granted / command completes, WAITING clears
    with open(rollout, "a", encoding="utf-8") as f:
        f.write(json.dumps({"timestamp": "2027-01-02T10:00:10Z", "ordinal": 4, "type": "event_msg", "payload": {"type": "turn_complete"}}) + "\n")
    snap2 = await prov.probe_activity()
    assert snap2.status == ProviderStatus.IDLE
    assert snap2.waiting_reason is None


def test_project_analytics_merging_hud_pro_modular_static_and_diagnostics(tmp_path: Path):
    cfg_mgr = ConfigManager(config_path=tmp_path / "data" / "config.yaml")
    # Save sensitive credentials and verify DPAPI encryption on Windows
    cfg_mgr.update({
        "dsh_quota": {"mode": "deepseek_api", "api_key": "sk-super-secret-token-123456"},
        "notifications": {"webhook_url": "https://api.day.app/SecretPushKey999/"},
        "hud": {"mode": "multi", "click_through": True, "hide_on_fullscreen": True},
    })
    raw_yaml = (tmp_path / "data" / "config.yaml").read_text(encoding="utf-8")
    if platform.system() == "Windows":
        assert "sk-super-secret-token-123456" not in raw_yaml
        assert "SecretPushKey999" not in raw_yaml
        assert DPAPI_PREFIX in raw_yaml
        # Round-trip decrypt via reload
        reloaded = cfg_mgr.reload()
        assert reloaded.dsh_quota.api_key == "sk-super-secret-token-123456"
        assert reloaded.notifications.webhook_url == "https://api.day.app/SecretPushKey999/"
        # Direct encrypt/decrypt sanity
        enc = encrypt_secret("hello-world", "test.secret")
        assert enc.startswith(DPAPI_PREFIX)
        assert decrypt_secret(enc) == "hello-world"

    rt = AgentWatchRuntime(config_manager=cfg_mgr)
    rt.ledger = MetricsLedger(db_path=tmp_path / "data" / "metrics.db", pricing=rt.pricing)
    rt.scheduler.ledger = rt.ledger

    now_ts = datetime.now().timestamp()
    rt.ledger.ingest_events([
        UsageEvent(
            event_id="p1", provider_id="codex", session_id="s1", project_name="AgentWatch",
            model="gpt-6.2-sol", timestamp=now_ts - 600,
            input_tokens=100_000, output_tokens=20_000, cache_read_tokens=400_000, total_tokens=520_000, message_count=4,
        ),
        UsageEvent(
            event_id="p2", provider_id="antigravity", session_id="s2", project_name="AgentWatch-wt2",
            model="gemini-4-neon", timestamp=now_ts - 300,
            input_tokens=50_000, output_tokens=10_000, cache_read_tokens=200_000, total_tokens=260_000, message_count=2,
        ),
        UsageEvent(
            event_id="p3", provider_id="dsh", session_id="s3", project_name="SideProject",
            model="deepseek-v4-flash", timestamp=now_ts - 100,
            input_tokens=20_000, output_tokens=5_000, cache_read_tokens=50_000, total_tokens=75_000, message_count=1,
        ),
    ])

    app = create_app(runtime=rt, start_scheduler=False)
    client = TestClient(app)

    # 1. Modular static routes work and block path traversal
    for path in ("/css/dashboard.css", "/js/format.js", "/js/dashboard.js", "/js/charts.js", "/js/projects.js", "/js/settings.js"):
        r = client.get(path)
        assert r.status_code == 200, f"{path} failed"
    assert client.get("/js/../../pyproject.toml").status_code == 404

    # 2. HUD Pro config exposed cleanly
    hud_r = client.get("/api/v1/hud")
    assert hud_r.status_code == 200
    hud_data = hud_r.json()
    assert hud_data["hud"]["mode"] == "multi"
    assert hud_data["hud"]["click_through"] is True
    assert "waiting_count" in hud_data

    # 3. Project Analytics & Alias Merging
    pr = client.get("/api/v1/projects?range=30d").json()
    assert pr["summary"]["project_count"] == 3
    merged = client.put(
        "/api/v1/projects/aliases?range=30d",
        json={"aliases": {"AgentWatch-wt2": "AgentWatch"}},
    ).json()
    assert merged["summary"]["project_count"] == 2
    top_proj = merged["projects"][0]
    assert top_proj["project"] == "AgentWatch"
    assert top_proj["merged_count"] == 2
    assert top_proj["tokens"] == 780_000

    # 4. Sanitized Diagnostics Export ZIP scrubs all secrets & usernames
    diag_r = client.get("/api/v1/diagnostics/export")
    assert diag_r.status_code == 200
    assert "AgentWatch-diagnostics-" in diag_r.headers.get("content-disposition", "")
    with zipfile.ZipFile(io.BytesIO(diag_r.content), "r") as zf:
        names = set(zf.namelist())
        assert {"system.json", "config_sanitized.json", "telemetry_health.json", "guard_events.json", "recent_logs.txt"} <= names
        cfg_txt = zf.read("config_sanitized.json").decode("utf-8")
        assert "sk-super-secret-token-123456" not in cfg_txt
        assert "SecretPushKey999" not in cfg_txt
        assert "<REDACTED>" in cfg_txt
        sys_json = json.loads(zf.read("system.json").decode("utf-8"))
        assert sys_json["version"] == "1.2.0"
        assert sys_json["table_stats"]["usage_events"] == 3

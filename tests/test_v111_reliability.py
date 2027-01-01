import asyncio
import json
import platform
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from fastapi.testclient import TestClient

from agentwatch.actions import windows_power
from agentwatch.core.config import ConfigManager
from agentwatch.core.models import (
    ActivitySnapshot,
    ProviderStatus,
    ShutdownConfig,
    ShutdownState,
)
from agentwatch.core.shutdown_guard import ShutdownGuard
from agentwatch.providers.codex import CodexProvider
from agentwatch.server.app import AgentWatchRuntime, create_app


def test_windows_deferred_shutdown_and_exit_code_checks(monkeypatch):
    calls: list[list[str]] = []

    def fake_run(args, **kwargs):
        calls.append(list(args))
        if args[:2] == ["shutdown", "/s"]:
            return SimpleNamespace(returncode=5, stdout="", stderr="Access is denied.")
        if args[:2] == ["shutdown", "/h"]:
            return SimpleNamespace(returncode=1, stdout="", stderr="Hibernate disabled")
        if args[:2] == ["shutdown", "/a"]:
            return SimpleNamespace(returncode=1116, stdout="", stderr="No shutdown in progress")
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(windows_power.platform, "system", lambda: "Windows")
    monkeypatch.setattr(windows_power.subprocess, "run", fake_run)

    ctrl = windows_power.WindowsPowerController()

    # 1. schedule_shutdown uses safe in-app deferral (does NOT invoke OS shutdown /s early!)
    assert ctrl.schedule_shutdown(seconds=60, dry_run=False) is True
    assert calls == []

    # 2. cancel_shutdown when no OS timer was scheduled treats Windows rc=1116 cleanly as True
    assert ctrl.cancel_shutdown(dry_run=False) is True
    assert calls[-1][:2] == ["shutdown", "/a"]

    # 3. execute_shutdown_now checks returncode strictly and surfaces error on failure
    assert ctrl.execute_shutdown_now(dry_run=False) is False
    assert calls[-1][:2] == ["shutdown", "/s"]
    assert ctrl.last_error and "Access is denied" in ctrl.last_error

    # 4. trigger_hibernate checks returncode strictly
    assert ctrl.trigger_hibernate(dry_run=False) is False
    assert ctrl.last_error and "Hibernate disabled" in ctrl.last_error


def test_shutdown_guard_blocks_on_stale_telemetry_and_failed_power_exec():
    # A. Stale telemetry (>300s old) during countdown must abort and BLOCK
    power = Mock(keep_awake_active=False, last_error="Access denied")
    power.schedule_shutdown.return_value = True
    power.cancel_shutdown.return_value = True
    power.execute_shutdown_now.return_value = False

    guard = ShutdownGuard(
        power,
        ShutdownConfig(
            watched_providers=["codex"],
            dry_run=False,
            fail_safe=True,
            idle_debounce_minutes=1,
            countdown_seconds=60,
        ),
    )
    guard.set_enabled(True)

    wall0 = 1_700_000_000.0
    fresh_idle = {"codex": ActivitySnapshot(provider_id="codex", display_name="Codex", status=ProviderStatus.IDLE, updated_at=wall0)}
    guard.evaluate(fresh_idle, now=100.0, wall_now=wall0)
    assert guard.evaluate(fresh_idle, now=165.0, wall_now=wall0 + 65.0).state == ShutdownState.COUNTDOWN

    # Telemetry goes stale (>300s since updated_at) -> aborts countdown and enters BLOCKED!
    stale_snap = guard.evaluate(fresh_idle, now=170.0, wall_now=wall0 + 400.0)
    assert stale_snap.state == ShutdownState.BLOCKED
    assert "超时" in (stale_snap.blocked_reason or "")
    power.cancel_shutdown.assert_called_once()

    # B. When OS shutdown command returns False at expiry -> BLOCKED (never falsely EXECUTED)
    power2 = Mock(keep_awake_active=False, last_error="Access denied")
    power2.schedule_shutdown.return_value = True
    power2.execute_shutdown_now.return_value = False
    guard2 = ShutdownGuard(
        power2,
        ShutdownConfig(
            watched_providers=["codex"],
            dry_run=False,
            fail_safe=True,
            idle_debounce_minutes=1,
            countdown_seconds=30,
            action_mode="shutdown",
        ),
    )
    guard2.set_enabled(True)
    snap_idle = {"codex": ActivitySnapshot(provider_id="codex", display_name="Codex", status=ProviderStatus.IDLE)}
    guard2.evaluate(snap_idle, now=10.0)
    assert guard2.evaluate(snap_idle, now=75.0).state == ShutdownState.COUNTDOWN
    end_snap = guard2.evaluate(snap_idle, now=110.0)
    assert end_snap.state == ShutdownState.BLOCKED
    assert "执行失败" in (end_snap.blocked_reason or "")


def test_ledger_rebuild_api_clears_legacy_duplicates(tmp_path: Path):
    codex_dir = tmp_path / "codex_home"
    sdir = codex_dir / "sessions"
    sdir.mkdir(parents=True)
    rollout = sdir / "rollout-rebuild.jsonl"
    usage = {"input_tokens": 100, "output_tokens": 20, "total_tokens": 120}
    rollout.write_text(
        json.dumps({"type": "event_msg", "payload": {"type": "token_count", "info": {"total_token_usage": usage}}}) + "\n"
        + json.dumps({"type": "token_usage_record", "payload": {"response_id": "r-1", "usage": usage}}) + "\n",
        encoding="utf-8",
    )

    cfg_mgr = ConfigManager(config_path=tmp_path / "data" / "config.yaml")
    cfg_mgr.update({"enabled_providers": ["codex"]})
    rt = AgentWatchRuntime(config_manager=cfg_mgr)
    # Replace registered codex provider with our temp dir provider
    rt.registry._providers["codex"] = CodexProvider(base_dir=codex_dir)

    # Simulate legacy polluted DB with duplicate tc + tur rows (240 tokens)
    with rt.ledger._connect() as con:
        now = time.time()
        con.execute(
            """
            INSERT INTO usage_events (
                event_id, provider_id, session_id, project_name, model, model_norm,
                timestamp, day, hour, input_tokens, output_tokens, reasoning_tokens,
                cache_read_tokens, cache_write_tokens, total_tokens, cost_usd,
                cache_savings_usd, duration_ms, ttft_ms, message_count
            ) VALUES ('codex:legacy:tc:1', 'codex', 'rollout-rebuild', 'demo', 'gpt', 'gpt', ?, '2026-12-26', 12, 100, 20, 0, 0, 0, 120, 0.01, 0.0, 0, 0, 0)
            """,
            (now,),
        )

    app = create_app(runtime=rt, start_scheduler=False)
    with TestClient(app) as client:
        r = client.post("/api/v1/ledger/rebuild")
        assert r.status_code == 200
        body = r.json()
        assert body["ok"] is True
        assert body["cleared_rows"] >= 1
        assert body["provider_tokens"].get("codex") == 120

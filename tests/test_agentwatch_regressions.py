"""AgentWatch v1.0.0 regression cases. Copy to tests/ and run with pytest.

Synthetic data only. No live profiles, network requests or Windows power calls.
"""

import asyncio
import gc
import json
import time
from unittest.mock import Mock

import pytest

from agentwatch.actions import windows_power
from agentwatch.core.ledger import MetricsLedger
from agentwatch.core.models import (
    ActivitySnapshot, AppConfig, ProviderStatus, ShutdownConfig, ShutdownState,
)
from agentwatch.core.shutdown_guard import ShutdownGuard
from agentwatch.providers import codex


def line(kind, **payload):
    return json.dumps({"type": kind, "payload": payload}) + "\n"


@pytest.fixture
def rollout(tmp_path):
    folder = tmp_path / "sessions"
    folder.mkdir()
    return folder / "rollout-example.jsonl"


@pytest.mark.parametrize("padding", [0, 24_000, 100_000])
def test_codex_started_turn_is_running(tmp_path, rollout, monkeypatch, padding):
    monkeypatch.setattr(codex, "is_process_running", lambda *_: True)
    rollout.write_text(
        line("session_meta", id="s1", notes="x" * padding)
        + line("event_msg", type="task_started"),
        encoding="utf-8",
    )
    provider = codex.CodexProvider(base_dir=tmp_path)
    assert asyncio.run(provider.probe_activity()).status == ProviderStatus.RUNNING


def test_expired_quota_does_not_raise_low_balance_warning(tmp_path, rollout):
    # Keep the weekly bucket valid to guard against clearing the whole snapshot.
    now = int(time.time())
    limits = {
        "primary": {"window_minutes": 300, "used_percent": 99, "resets_at": now - 3600},
        "secondary": {"window_minutes": 10080, "used_percent": 35, "resets_at": now + 3600},
    }
    rollout.write_text(
        line("event_msg", type="token_count", rate_limits=limits), encoding="utf-8"
    )
    provider = codex.CodexProvider(base_dir=tmp_path)
    asyncio.run(provider.collect_usage_events())
    snap = asyncio.run(provider.probe_quota(AppConfig()))
    assert any(b.window_minutes == 10080 and b.remaining_percent == 65 for b in snap.buckets)
    assert not any(b.window_minutes == 300 and b.is_warning for b in snap.buckets)


def test_staged_and_fresh_import_agree(tmp_path, rollout):
    # Both records describe the same response. A poll may fall between them.
    usage = {"input_tokens": 100, "output_tokens": 20, "total_tokens": 120}
    summary = line("event_msg", type="token_count", info={"total_token_usage": usage})
    detail = line("token_usage_record", response_id="r1", usage=usage)
    provider = codex.CodexProvider(base_dir=tmp_path)
    staged = MetricsLedger(db_path=tmp_path / "staged.db")
    fresh = MetricsLedger(db_path=tmp_path / "fresh.db")
    try:
        rollout.write_text(summary, encoding="utf-8")
        staged.ingest_events(asyncio.run(provider.collect_usage_events()))
        with rollout.open("a", encoding="utf-8") as stream:
            stream.write(detail)
        staged.ingest_events(asyncio.run(provider.collect_usage_events()))
        other = codex.CodexProvider(base_dir=tmp_path)
        fresh.ingest_events(asyncio.run(other.collect_usage_events()))
        assert fresh.get_all_provider_tokens()["codex"] == 120
        assert staged.get_all_provider_tokens() == fresh.get_all_provider_tokens()
    finally:
        gc.collect()  # Release SQLite handles on Windows for temporary directory cleanup.


def test_probe_error_blocks_an_existing_idle_countdown():
    power = Mock(keep_awake_active=False)
    power.schedule_shutdown.return_value = True
    power.cancel_shutdown.return_value = True
    config = ShutdownConfig(
        watched_providers=["codex"], dry_run=True, fail_safe=True,
        idle_debounce_minutes=1, countdown_seconds=60,
    )
    guard = ShutdownGuard(power, config)
    guard.set_enabled(True)

    def tick(ts, status):
        snap = ActivitySnapshot(provider_id="codex", display_name="Codex", status=status)
        return guard.evaluate({"codex": snap}, now=ts)

    tick(100, ProviderStatus.IDLE)
    assert tick(161, ProviderStatus.IDLE).state == ShutdownState.COUNTDOWN
    scheduled = power.schedule_shutdown.called
    assert tick(165, ProviderStatus.ERROR).state == ShutdownState.BLOCKED
    if scheduled:
        power.cancel_shutdown.assert_called_once()
    assert tick(225, ProviderStatus.ERROR).state == ShutdownState.BLOCKED


def test_cancel_reports_windows_failure(monkeypatch):
    # Replace the module's subprocess dependency before calling the controller.
    fake = Mock(CREATE_NO_WINDOW=0)
    fake.run.return_value = Mock(returncode=1, stderr="simulated failure")
    monkeypatch.setattr(windows_power, "subprocess", fake)
    monkeypatch.setattr(windows_power, "platform", Mock(system=lambda: "Windows"))
    controller = windows_power.WindowsPowerController()
    assert controller.cancel_shutdown() is False

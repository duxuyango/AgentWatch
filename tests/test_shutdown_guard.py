from agentwatch.core.models import (
    ActivitySnapshot,
    ProviderStatus,
    ShutdownConfig,
    ShutdownState,
    TaskInfo,
)
from agentwatch.core.shutdown_guard import ShutdownGuard


class FakePower:
    sync_post_hook = True

    def __init__(self) -> None:
        self.keep_awake = False
        self.shutdown_calls: list[tuple[int, bool]] = []
        self.cancel_calls: int = 0
        self.hibernate_calls: int = 0
        self.post_commands: list[tuple[str, bool]] = []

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
        self.hibernate_calls += 1
        return True

    def run_post_command(self, command: str, dry_run: bool = False) -> tuple[bool, str]:
        self.post_commands.append((command, dry_run))
        return True, "演练跳过" if dry_run else "已执行"


def _acts(agy=ProviderStatus.IDLE, codex=ProviderStatus.IDLE, dsh=ProviderStatus.IDLE):
    return {
        "antigravity": ActivitySnapshot(provider_id="antigravity", display_name="Antigravity", status=agy),
        "codex": ActivitySnapshot(provider_id="codex", display_name="Codex", status=codex),
        "dsh": ActivitySnapshot(provider_id="dsh", display_name="DSH", status=dsh),
    }


def test_monitor_only_when_disabled():
    power = FakePower()
    guard = ShutdownGuard(power, ShutdownConfig(enabled=True, idle_debounce_minutes=1))
    # Must start in MONITOR_ONLY even if config passed enabled=True
    assert guard.snapshot().state == ShutdownState.MONITOR_ONLY
    snap = guard.evaluate(_acts(), now=100.0)
    assert snap.state == ShutdownState.MONITOR_ONLY
    assert power.keep_awake is False
    assert power.shutdown_calls == []


def test_debounce_reset_on_activity_and_countdown_abort():
    power = FakePower()
    guard = ShutdownGuard(
        power,
        ShutdownConfig(idle_debounce_minutes=2, countdown_seconds=60, dry_run=True),
    )
    guard.set_enabled(True)

    # Running -> ARMED + Keep-Awake
    s1 = guard.evaluate(_acts(agy=ProviderStatus.RUNNING), now=1000.0)
    assert s1.state == ShutdownState.ARMED
    assert power.keep_awake is True

    # All idle -> DEBOUNCING
    s2 = guard.evaluate(_acts(), now=1015.0)
    assert s2.state == ShutdownState.DEBOUNCING
    assert s2.debounce_remaining_seconds == 120

    # 60s later still debouncing
    s3 = guard.evaluate(_acts(), now=1075.0)
    assert s3.state == ShutdownState.DEBOUNCING
    assert s3.debounce_remaining_seconds == 60

    # Codex starts running -> debounce resets back to ARMED
    s4 = guard.evaluate(_acts(codex=ProviderStatus.RUNNING), now=1090.0)
    assert s4.state == ShutdownState.ARMED
    assert power.shutdown_calls == []

    # All idle again for full 120s -> COUNTDOWN + releases keep_awake
    guard.evaluate(_acts(), now=2000.0)
    s5 = guard.evaluate(_acts(), now=2120.0)
    assert s5.state == ShutdownState.COUNTDOWN
    assert power.keep_awake is False
    assert power.shutdown_calls == [(60, True)]

    # If a task resumes during countdown -> auto-abort shutdown!
    s6 = guard.evaluate(_acts(dsh=ProviderStatus.RUNNING), now=2140.0)
    assert s6.state == ShutdownState.ARMED
    assert power.cancel_calls == 1
    assert power.keep_awake is True


def test_fail_safe_blocks_on_probe_error():
    power = FakePower()
    guard = ShutdownGuard(power, ShutdownConfig(idle_debounce_minutes=1, fail_safe=True))
    guard.set_enabled(True)
    snap = guard.evaluate(_acts(codex=ProviderStatus.ERROR), now=500.0)
    assert snap.state == ShutdownState.BLOCKED
    assert "Codex" in (snap.blocked_reason or "")
    assert power.shutdown_calls == []


def test_manual_cancel_returns_to_monitor_only():
    power = FakePower()
    guard = ShutdownGuard(power, ShutdownConfig(idle_debounce_minutes=1, countdown_seconds=60))
    guard.set_enabled(True)
    guard.evaluate(_acts(), now=100.0)
    guard.evaluate(_acts(), now=165.0)
    assert guard.snapshot(now=170.0).state == ShutdownState.COUNTDOWN

    cancelled = guard.cancel_countdown()
    assert cancelled.state == ShutdownState.MONITOR_ONLY
    assert cancelled.enabled is False
    assert power.cancel_calls == 1


def test_stall_guard_200s_countdown_recovery_and_snooze():
    from datetime import datetime

    power = FakePower()
    alerts: list[str] = []
    guard = ShutdownGuard(
        power,
        ShutdownConfig(
            idle_debounce_minutes=5,
            stall_enabled=True,
            stall_threshold_minutes=10,
            stall_countdown_seconds=200,
            dry_run=True,
        ),
    )
    guard.set_stall_alert_callback(lambda s: alerts.append(s.trigger_reason or ""))

    stalled_acts = {
        "antigravity": ActivitySnapshot(
            provider_id="antigravity",
            display_name="Antigravity",
            status=ProviderStatus.RUNNING,
            is_stalled=True,
            stalled_seconds=620,
        ),
        "codex": ActivitySnapshot(provider_id="codex", display_name="Codex", status=ProviderStatus.IDLE),
    }

    # In pure monitor mode (enabled=False), stall is surfaced without scheduling shutdown
    s0 = guard.evaluate(stalled_acts, now=100.0)
    assert s0.state == ShutdownState.MONITOR_ONLY
    assert s0.stalled_providers == ["Antigravity"]
    assert power.shutdown_calls == []
    assert alerts == []

    # Armed -> stall immediately enters 200s COUNTDOWN and fires alert callback
    guard.set_enabled(True)
    s1 = guard.evaluate(stalled_acts, now=200.0)
    assert s1.state == ShutdownState.COUNTDOWN
    assert s1.trigger_reason == "stall"
    assert s1.countdown_seconds == 200
    assert s1.countdown_remaining_seconds == 200
    assert power.shutdown_calls == [(200, True)]
    assert alerts == ["stall"]

    # If the stalled tool resumes healthy progress during the 200s popup -> auto-abort!
    healthy_acts = {
        "antigravity": ActivitySnapshot(
            provider_id="antigravity",
            display_name="Antigravity",
            status=ProviderStatus.RUNNING,
            is_stalled=False,
        ),
        "codex": ActivitySnapshot(provider_id="codex", display_name="Codex", status=ProviderStatus.IDLE),
    }
    s2 = guard.evaluate(healthy_acts, now=250.0)
    assert s2.state == ShutdownState.ARMED
    assert power.cancel_calls == 1
    assert power.keep_awake is True

    # Stall again -> user clicks snooze_stall -> stays ARMED & cancels shutdown
    s3 = guard.evaluate(stalled_acts, now=300.0)
    assert s3.state == ShutdownState.COUNTDOWN
    s4 = guard.snooze_stall()
    assert s4.state == ShutdownState.ARMED
    assert s4.enabled is True
    assert power.cancel_calls == 2

    # Verify deadline cap + post-run hook (triggers even while healthy tool is still running!)
    base_wall = datetime(2026, 12, 13, 2, 0, 0).timestamp()
    guard2 = ShutdownGuard(
        power,
        ShutdownConfig(
            countdown_seconds=60,
            deadline_enabled=True,
            deadline_time="03:30",
            deadline_action_mode="hibernate",
            post_run_command="echo snapshot",
            dry_run=False,
        ),
    )
    guard2.set_enabled(True, wall_now=base_wall)
    # Before deadline: stays ARMED while running
    d1 = guard2.evaluate(healthy_acts, now=1000.0, wall_now=base_wall + 1800)
    assert d1.state == ShutdownState.ARMED
    assert d1.deadline_remaining_seconds == 3600

    # Cross 03:30 -> enters deadline countdown, runs post_run_command, does NOT abort while running
    d2 = guard2.evaluate(healthy_acts, now=2000.0, wall_now=base_wall + 5405)
    assert d2.state == ShutdownState.COUNTDOWN
    assert d2.trigger_reason == "deadline"
    assert d2.action_mode == "hibernate"
    assert d2.post_run_status == "已执行"
    assert power.post_commands == [("echo snapshot", False)]

    # Still running 30s later -> does NOT abort
    d3 = guard2.evaluate(healthy_acts, now=2030.0, wall_now=base_wall + 5435)
    assert d3.state == ShutdownState.COUNTDOWN

    # 60s elapsed -> executes hibernate!
    d4 = guard2.evaluate(healthy_acts, now=2065.0, wall_now=base_wall + 5470)
    assert d4.state == ShutdownState.EXECUTED
    assert power.hibernate_calls == 1


def test_session_pin_ignore_and_guard_events_callback():
    power = FakePower()
    events_log: list[tuple[str, str, str, str]] = []
    guard = ShutdownGuard(
        power,
        ShutdownConfig(
            idle_debounce_minutes=1,
            countdown_seconds=60,
            dry_run=True,
            ignored_sessions=["zombie-1"],
        ),
    )
    guard.set_event_callback(lambda et, title, detail, level: events_log.append((et, title, detail, level)))
    guard.set_enabled(True)

    # 1. Only ignored zombie session is running -> treated as idle -> enters DEBOUNCING!
    zombie_acts = {
        "antigravity": ActivitySnapshot(
            provider_id="antigravity",
            display_name="Antigravity",
            status=ProviderStatus.RUNNING,
            active_tasks=[TaskInfo(session_id="zombie-1", project_name="OldChat", status=ProviderStatus.RUNNING)],
        ),
        "codex": ActivitySnapshot(provider_id="codex", display_name="Codex", status=ProviderStatus.IDLE),
    }
    s1 = guard.evaluate(zombie_acts, now=100.0)
    assert s1.state == ShutdownState.DEBOUNCING
    assert s1.ignored_sessions == ["zombie-1"]

    # Adding a non-ignored active task keeps guard ARMED
    mixed_acts = {
        "antigravity": ActivitySnapshot(
            provider_id="antigravity",
            display_name="Antigravity",
            status=ProviderStatus.RUNNING,
            active_tasks=[
                TaskInfo(session_id="zombie-1", project_name="OldChat", status=ProviderStatus.RUNNING),
                TaskInfo(session_id="real-work", project_name="TrainModel", status=ProviderStatus.RUNNING),
            ],
        ),
    }
    s2 = guard.evaluate(mixed_acts, now=120.0)
    assert s2.state == ShutdownState.ARMED

    # 2. Pin mode: only watch session "target-sess"; other running tasks are ignored
    pin_cfg = ShutdownConfig(
        enabled=True,
        idle_debounce_minutes=1,
        countdown_seconds=60,
        dry_run=True,
        pinned_session_id="target-sess",
    )
    snap_cfg = guard.configure(pin_cfg)
    assert snap_cfg.pinned_session_id == "target-sess"
    assert "单会话盯防" in snap_cfg.message

    # Target running alongside another session -> ARMED
    pin_running = {
        "antigravity": ActivitySnapshot(
            provider_id="antigravity",
            display_name="Antigravity",
            status=ProviderStatus.RUNNING,
            active_tasks=[TaskInfo(session_id="target-sess", project_name="NightJob", status=ProviderStatus.RUNNING)],
        ),
        "codex": ActivitySnapshot(
            provider_id="codex",
            display_name="Codex",
            status=ProviderStatus.RUNNING,
            active_tasks=[TaskInfo(session_id="other-sess", project_name="SideChat", status=ProviderStatus.RUNNING)],
        ),
    }
    assert guard.evaluate(pin_running, now=200.0).state == ShutdownState.ARMED

    # Target finishes while codex other-sess still runs -> DEBOUNCING -> COUNTDOWN!
    pin_done = {
        "antigravity": ActivitySnapshot(provider_id="antigravity", display_name="Antigravity", status=ProviderStatus.IDLE),
        "codex": pin_running["codex"],
    }
    assert guard.evaluate(pin_done, now=300.0).state == ShutdownState.DEBOUNCING
    assert guard.evaluate(pin_done, now=365.0).state == ShutdownState.COUNTDOWN

    # Manual cancel logs event and returns to MONITOR_ONLY
    guard.cancel_countdown()
    recorded_types = [e[0] for e in events_log]
    assert "armed" in recorded_types
    assert "session_rule" in recorded_types
    assert "countdown_started" in recorded_types
    assert "countdown_cancelled" in recorded_types

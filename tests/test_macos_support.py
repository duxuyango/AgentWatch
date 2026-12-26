import platform
import plistlib
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from agentwatch.actions import windows_power, windows_shortcuts, windows_startup
from agentwatch.core.config import ConfigManager
from agentwatch.core.discovery import LocalToolDetector
from agentwatch.core.models import ActivitySnapshot, ProviderStatus, ShutdownConfig, ShutdownState
from agentwatch.core.registry import PluginRegistry
from agentwatch.core.shutdown_guard import ShutdownGuard
from agentwatch.desktop import app as desktop_app_mod
from agentwatch.providers import _utils as provider_utils
from agentwatch.server.app import AgentWatchRuntime, create_app


def test_macos_power_keep_awake_sleep_and_deferred_shutdown(monkeypatch):
    monkeypatch.setattr(platform, "system", lambda: "Darwin")

    popen_calls: list[list[str]] = []
    run_calls: list[tuple[list[str] | str, dict]] = []
    terminated = {"flag": False}

    class FakePopen:
        def __init__(self, args, **kwargs):
            popen_calls.append(list(args))
            assert "creationflags" not in kwargs

        def poll(self):
            return None if not terminated["flag"] else 0

        def terminate(self):
            terminated["flag"] = True

        def wait(self, timeout=None):
            return 0

        def kill(self):
            terminated["flag"] = True

    def fake_run(args, **kwargs):
        assert "creationflags" not in kwargs
        run_calls.append((args, kwargs))
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "Popen", FakePopen)
    monkeypatch.setattr(subprocess, "run", fake_run)

    power = windows_power.WindowsPowerController()

    # 1. Keep-awake spawns caffeinate -i -s -w <pid> and terminates cleanly on disable
    assert power.set_keep_awake(True) is True
    assert len(popen_calls) == 1
    assert popen_calls[0][:3] == ["caffeinate", "-i", "-s"]
    assert power.set_keep_awake(False) is False
    assert terminated["flag"] is True

    # 2. Sleep/Hibernate calls pmset sleepnow
    assert power.trigger_hibernate(dry_run=False) is True
    assert run_calls[-1][0] == ["pmset", "sleepnow"]

    # 3. ShutdownGuard on macOS arms countdown without calling osascript early;
    #    cancelling before expiry never invokes osascript; reaching EXECUTED invokes osascript!
    guard = ShutdownGuard(
        power,
        ShutdownConfig(idle_debounce_minutes=1, countdown_seconds=60, dry_run=False, action_mode="shutdown"),
    )
    guard.set_enabled(True)
    idle_acts = {
        "codex": ActivitySnapshot(provider_id="codex", display_name="Codex", status=ProviderStatus.IDLE),
    }

    guard.evaluate(idle_acts, now=100.0)
    s_cd = guard.evaluate(idle_acts, now=165.0)
    assert s_cd.state == ShutdownState.COUNTDOWN
    assert not any(isinstance(c[0], list) and c[0][0] == "osascript" for c in run_calls)

    # Cancel before expiry -> still no osascript call
    guard.cancel_countdown()
    assert not any(isinstance(c[0], list) and c[0][0] == "osascript" for c in run_calls)

    # Re-arm and let countdown finish -> triggers graceful System Events shutdown
    guard.set_enabled(True)
    guard.evaluate(idle_acts, now=300.0)
    guard.evaluate(idle_acts, now=365.0)
    s_exec = guard.evaluate(idle_acts, now=430.0)
    assert s_exec.state == ShutdownState.EXECUTED
    assert any(
        isinstance(c[0], list) and c[0][0] == "osascript" and "shut down" in " ".join(c[0])
        for c in run_calls
    )

    # 4. Post-run command executes without Windows creationflags
    ok, status = power.run_post_command("echo done", dry_run=False)
    assert ok is True and status == "已执行"


def test_macos_launchagent_startup_and_app_bundle_shortcuts(monkeypatch, tmp_path: Path):
    fake_home = tmp_path / "home"
    fake_root = tmp_path / "AgentWatch"
    (fake_root / ".venv" / "bin").mkdir(parents=True)
    fake_py = fake_root / ".venv" / "bin" / "python"
    fake_py.write_text("#!/bin/sh\n", encoding="utf-8")

    monkeypatch.setattr(platform, "system", lambda: "Darwin")
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: fake_home))
    monkeypatch.setattr(windows_startup, "get_project_root", lambda: fake_root)
    monkeypatch.setattr(windows_shortcuts, "get_project_root", lambda: fake_root)
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: SimpleNamespace(returncode=0, stdout="", stderr=""))

    # LaunchAgent auto-start
    assert windows_startup.get_startup_enabled() is False
    assert windows_startup.set_startup_enabled(True, minimized=True) is True
    assert windows_startup.get_startup_enabled() is True

    plist_path = fake_home / "Library" / "LaunchAgents" / "com.agentwatch.app.plist"
    assert plist_path.exists()
    plist_data = plistlib.loads(plist_path.read_bytes())
    assert plist_data["Label"] == "com.agentwatch.app"
    assert plist_data["RunAtLoad"] is True
    assert plist_data["ProgramArguments"] == [str(fake_py), "-m", "agentwatch", "--minimized"]

    assert windows_startup.set_startup_enabled(False) is True
    assert windows_startup.get_startup_enabled() is False
    assert not plist_path.exists()

    # macOS .app bundle creation (Desktop + ~/Applications)
    ok_d, msg_d = windows_shortcuts.create_windows_shortcut("desktop", accent_color="#60a5fa")
    assert ok_d is True and "AgentWatch.app" in msg_d
    ok_a, msg_a = windows_shortcuts.create_windows_shortcut("start_menu", accent_color="#60a5fa")
    assert ok_a is True and "AgentWatch.app" in msg_a

    status = windows_shortcuts.get_shortcut_status()
    assert status["desktop_exists"] is True
    assert status["start_menu_exists"] is True
    assert status["desktop_path"].endswith("AgentWatch.app")
    assert status["start_menu_path"].endswith("AgentWatch.app")

    desktop_app = fake_home / "Desktop" / "AgentWatch.app"
    info_plist = plistlib.loads((desktop_app / "Contents" / "Info.plist").read_bytes())
    assert info_plist["CFBundleExecutable"] == "AgentWatch"
    assert info_plist["CFBundleIconFile"] == "AppIcon"
    assert (desktop_app / "Contents" / "Resources" / "AppIcon.icns").exists()
    launcher_bytes = (desktop_app / "Contents" / "MacOS" / "AgentWatch").read_bytes()
    assert b"\r\n" not in launcher_bytes
    assert b"#!/bin/bash\n" in launcher_bytes


def test_macos_discovery_paths_and_api_open_path(monkeypatch, tmp_path: Path):
    fake_home = tmp_path / "mac_home"
    (fake_home / "Library" / "Application Support" / "Cursor").mkdir(parents=True)
    (fake_home / "Library" / "Application Support" / "Antigravity").mkdir(parents=True)
    (fake_home / ".codex").mkdir(parents=True)
    (fake_home / ".dsh").mkdir(parents=True)

    monkeypatch.setattr("agentwatch.core.discovery.shutil.which", lambda _: None)
    monkeypatch.setattr("agentwatch.core.discovery.is_process_running", lambda _: False)

    reg = PluginRegistry()
    det = LocalToolDetector(home=fake_home, appdata=tmp_path / "unused_appdata")
    found = {t.id: t for t in det.scan(reg, enabled_ids=["antigravity", "codex"])}

    assert found["cursor"].detected is True
    assert found["antigravity"].detected is True
    assert found["codex"].detected is True
    assert found["dsh"].detected is True
    assert found["copilot"].detected is False

    # API reports platform="darwin" and uses `open` on macOS
    monkeypatch.setattr(platform, "system", lambda: "Darwin")
    opened: list[list[str]] = []
    monkeypatch.setattr(
        "agentwatch.server.app.subprocess.Popen",
        lambda args, **kw: opened.append(list(args)),
    )

    cfg_mgr = ConfigManager(config_path=tmp_path / "data" / "config.yaml")
    rt = AgentWatchRuntime(config_manager=cfg_mgr)
    app = create_app(runtime=rt, start_scheduler=False)
    with TestClient(app) as client:
        r_boot = client.get("/api/v1/bootstrap")
        assert r_boot.status_code == 200
        assert r_boot.json()["platform"] == "darwin"

        r_open = client.post("/api/v1/system/open-path", json={"target": "data"})
        assert r_open.status_code == 200
        assert r_open.json()["ok"] is True
        assert opened and opened[0][0] == "open"


@pytest.mark.asyncio
async def test_macos_quota_command_and_notification_helper(monkeypatch):
    monkeypatch.setattr(platform, "system", lambda: "Darwin")

    def fake_run(cmd, **kwargs):
        assert "creationflags" not in kwargs
        return SimpleNamespace(returncode=0, stdout='{"remaining": 88}', stderr="")

    monkeypatch.setattr(provider_utils.subprocess, "run", fake_run)
    res = await provider_utils.run_quota_json_command("echo ok")
    assert res == {"remaining": 88}

    notif_calls: list[list[str]] = []
    monkeypatch.setattr(
        desktop_app_mod.subprocess,
        "Popen",
        lambda args, **kw: notif_calls.append(list(args)),
    )
    desktop_app_mod._send_macos_notification('AgentWatch "Test"', 'Line1\nLine2')
    assert len(notif_calls) == 1
    assert notif_calls[0][0] == "osascript"
    assert 'display notification' in notif_calls[0][2]


def test_macos_shell_scripts_use_lf_line_endings():
    root = Path(__file__).resolve().parent.parent
    for name in ("setup.sh", "start.sh", "start_dev.sh", "aw.sh", "install-antigravity-plugin.sh"):
        p = root / name
        assert p.exists(), f"Missing macOS launcher script: {name}"
        raw = p.read_bytes()
        assert raw.startswith(b"#!/usr/bin/env bash\n"), f"{name} must start with LF bash shebang"
        assert b"\r\n" not in raw, f"{name} must not contain CRLF line endings"

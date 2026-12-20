from pathlib import Path

from fastapi.testclient import TestClient

from agentwatch.core.config import ConfigManager
from agentwatch.core.discovery import LocalToolDetector
from agentwatch.core.registry import PluginRegistry
from agentwatch.server.app import AgentWatchRuntime, create_app


def test_local_tool_detector_finds_existing_dirs(tmp_path: Path):
    (tmp_path / ".codex").mkdir()
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".copilot").mkdir()

    reg = PluginRegistry(external_dir=tmp_path / "plugins")
    detector = LocalToolDetector(home=tmp_path, appdata=tmp_path / "appdata")
    catalog = detector.scan(reg, enabled_ids=["codex"])

    by_id = {t.id: t for t in catalog}
    assert by_id["codex"].detected is True
    assert by_id["codex"].enabled is True
    assert by_id["claude_code"].detected is True
    assert by_id["claude_code"].enabled is False
    assert by_id["copilot"].detected is True
    assert by_id["opencode"].detected is False
    # Detected non-builtin tools are auto-registered with generic providers
    assert reg.get_provider("claude_code") is not None
    assert reg.get_provider("copilot") is not None


def test_custom_enabled_providers_api_and_shutdown_sync(tmp_path: Path):
    (tmp_path / ".codex").mkdir()
    (tmp_path / ".dsh").mkdir()
    (tmp_path / ".copilot").mkdir()

    cfg = ConfigManager(config_path=tmp_path / "config.yaml")
    detector = LocalToolDetector(home=tmp_path, appdata=tmp_path / "appdata")
    rt = AgentWatchRuntime(config_manager=cfg, detector=detector)
    app = create_app(rt, start_scheduler=False)
    client = TestClient(app)

    # Default should NOT dump every tool on screen
    r0 = client.get("/api/v1/bootstrap")
    assert r0.status_code == 200
    assert [p["id"] for p in r0.json()["providers"]] == ["antigravity", "codex"]

    # Trigger discover button
    r_disc = client.post("/api/v1/providers/discover")
    assert r_disc.status_code == 200
    disc = r_disc.json()
    assert disc["detected_count"] >= 3
    ids = {t["id"] for t in disc["tool_catalog"] if t["detected"]}
    assert {"codex", "dsh", "copilot"}.issubset(ids)

    # Customize: show only codex and copilot
    r_put = client.put("/api/v1/providers/enabled", json={"enabled_providers": ["codex", "copilot"]})
    assert r_put.status_code == 200
    boot = r_put.json()
    assert [p["id"] for p in boot["providers"]] == ["codex", "copilot"]
    assert set(boot["activities"].keys()) == {"codex", "copilot"}
    assert "antigravity" not in boot["shutdown"]["watched_providers"]
    assert "copilot" in boot["shutdown"]["watched_providers"]

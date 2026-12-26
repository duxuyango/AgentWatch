import shutil
import subprocess
from pathlib import Path

from fastapi.testclient import TestClient

from agentwatch.cli import format_pretty_status
from agentwatch.core.config import ConfigManager
from agentwatch.server.app import AgentWatchRuntime, create_app


def test_language_config_api_hud_and_i18n_script(tmp_path: Path):
    cfg_mgr = ConfigManager(config_path=tmp_path / "data" / "config.yaml")
    assert cfg_mgr.config.language == "zh"

    rt = AgentWatchRuntime(config_manager=cfg_mgr)
    app = create_app(runtime=rt, start_scheduler=False)

    with TestClient(app) as client:
        # 1. /i18n.js is served cleanly
        r_js = client.get("/i18n.js")
        assert r_js.status_code == 200
        assert "AWI18N" in r_js.text

        # 2. Default language is zh in bootstrap & hud
        r_boot = client.get("/api/v1/bootstrap")
        assert r_boot.status_code == 200
        assert r_boot.json()["config"]["language"] == "zh"

        r_hud = client.get("/api/v1/hud")
        assert r_hud.status_code == 200
        assert r_hud.json()["language"] == "zh"

        # 3. Switching to English persists to config.yaml and reflects in HUD
        r_put = client.put("/api/v1/config", json={"language": "en-US"})
        assert r_put.status_code == 200
        assert r_put.json()["config"]["language"] == "en"
        assert client.get("/api/v1/hud").json()["language"] == "en"

        # 4. Reloading ConfigManager reads persisted "en"
        reloaded = ConfigManager(config_path=tmp_path / "data" / "config.yaml")
        assert reloaded.config.language == "en"

        # 5. Switching back to zh works cleanly
        r_zh = client.put("/api/v1/config", json={"language": "zh"})
        assert r_zh.status_code == 200
        assert r_zh.json()["config"]["language"] == "zh"


def test_cli_english_pretty_status():
    snap = {
        "language": "en",
        "running_count": 2,
        "total_tps": 55.4,
        "speed": {"display_tps": 55.4, "latest_ttft_ms": 1200, "active_subagents": 3},
        "today_tokens": 12_500_000,
        "today_cost": 6.42,
        "cache_hit_rate": 93.8,
        "tools": [
            {"id": "antigravity", "display_name": "Antigravity", "status": "running", "live_tps": 55.4, "context_tokens": 100000, "context_percent": 10.0, "quotas": []},
        ],
        "shutdown": {"enabled": True, "state": "armed"},
    }
    en_out = format_pretty_status(snap, lang="en")
    assert "Running: 2" in en_out
    assert "Speed: 55.4 tok/s" in en_out
    assert "Subagents: 3" in en_out
    assert "Today: 12.5M tokens" in en_out
    assert "Cache Hit: 93.8%" in en_out
    assert "Auto-Shutdown: Armed (Keep-Awake)" in en_out

    zh_out = format_pretty_status(snap, lang="zh")
    assert "运行中: 2" in zh_out
    assert "今日用量:" in zh_out


def test_i18n_js_translations_via_node():
    node = shutil.which("node")
    if not node:
        return
    i18n_path = Path(__file__).resolve().parent.parent / "src" / "agentwatch" / "server" / "static" / "i18n.js"
    assert i18n_path.exists()
    script = (
        f"const i = require({str(i18n_path)!r});\n"
        "const samples = [\n"
        "  '总览', '偏好设置', '跑完自动关机：关（纯监控）', '3 个工具 · 1 个运行中',\n"
        "  '已放 2 个 · 本机检测到 4 个', '5 小时窗口', '7 天周额度', '2d 17h 后重置',\n"
        "  '按当前速率预计 2h 15m 后耗尽（早于重置）', '按当前速率可撑 9h 30m · 重置前充足',\n"
        "  '近 4 轮缓存命中仅 22%，疑似缓存失效', '已守护 2 个工具 · 空闲 5m 后自动关机 · 已防休眠',\n"
        "  '检测到 Codex 疑似卡死，将于 200 秒后执行自动关机（演练模式）',\n"
        "  '随 macOS 开机自启（LaunchAgent，免管理员）', '随 Windows 开机自启（无需管理员）',\n"
        "  'TOKEN 用量 · 今日', '缓存命中 · 省 $13.76', '快捷命令面板 (⌘K)', '秒后关机'\n"
        "];\n"
        "for (const s of samples) {\n"
        "  const out = i.translateEn(s);\n"
        "  if (/[\\u4e00-\\u9fff]/.test(out)) throw new Error('Untranslated CJK: ' + s + ' -> ' + out);\n"
        "}\n"
        "i.applyLang('en');\n"
        "if (i.fmtTokVerbose(7149293) !== '7.1M tokens') throw new Error('Bad fmtTokVerbose');\n"
        "console.log('I18N_OK');\n"
    )
    res = subprocess.run([node, "-e", script], capture_output=True, text=True, timeout=10)
    assert res.returncode == 0, res.stderr or res.stdout
    assert "I18N_OK" in res.stdout

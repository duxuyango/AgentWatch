from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agentwatch.core.config import ConfigManager
from agentwatch.core.models import NotificationConfig
from agentwatch.core.notifier import NotificationDispatcher, build_webhook_request
from agentwatch.server.app import AgentWatchRuntime, create_app


def test_webhook_payload_builders_all_channels():
    # Bark
    url, body, err = build_webhook_request(
        NotificationConfig(channel="bark", webhook_url="https://api.day.app/secret_device_key/"),
        event="stall_detected",
        title="卡死预警",
        message="200s 后关机",
        level="warning",
    )
    assert err is None
    assert url == "https://api.day.app/secret_device_key"
    assert body["title"] == "卡死预警" and body["body"] == "200s 后关机" and body["level"] == "timeSensitive"

    # Feishu
    url, body, err = build_webhook_request(
        NotificationConfig(channel="feishu", webhook_url="https://open.feishu.cn/open-apis/bot/v2/hook/abc"),
        event="shutdown_countdown",
        title="倒计时",
        message="即将关机",
    )
    assert err is None and body["msg_type"] == "text" and "倒计时" in body["content"]["text"]

    # DingTalk (uses msgtype without underscore)
    url, body, err = build_webhook_request(
        NotificationConfig(channel="dingtalk", webhook_url="https://oapi.dingtalk.com/robot/send?access_token=xyz"),
        event="quota_warning",
        title="额度预警",
        message="剩余 10%",
    )
    assert err is None and body["msgtype"] == "markdown" and body["markdown"]["title"] == "额度预警"

    # WeCom
    url, body, err = build_webhook_request(
        NotificationConfig(channel="wecom", webhook_url="https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=k1"),
        event="budget_alert",
        title="预算提醒",
        message="已达 85%",
    )
    assert err is None and body["msgtype"] == "markdown" and "预算提醒" in body["markdown"]["content"]

    # ServerChan (full URL + bare Turbo SendKey + bare ServerChan v3 sctp key)
    url, body, err = build_webhook_request(
        NotificationConfig(channel="serverchan", webhook_url="https://sctapi.ftqq.com/SCT123.send"),
        event="test",
        title="测试",
        message="正文",
    )
    assert err is None and url == "https://sctapi.ftqq.com/SCT123.send" and body == {"title": "测试", "desp": "正文"}

    url_k, _, err_k = build_webhook_request(
        NotificationConfig(channel="serverchan", webhook_url="SCT987654Txyz"),
        event="test",
        title="测试",
        message="正文",
    )
    assert err_k is None and url_k == "https://sctapi.ftqq.com/SCT987654Txyz.send"

    url_v3, _, err_v3 = build_webhook_request(
        NotificationConfig(channel="serverchan", webhook_url="sctp4218tAbCdEf"),
        event="test",
        title="测试",
        message="正文",
    )
    assert err_v3 is None and url_v3 == "https://4218.push.ft07.com/send/sctp4218tAbCdEf.send"

    # Key-only shorthand for Bark, Feishu, DingTalk, WeCom
    u_bark, _, e_bark = build_webhook_request(NotificationConfig(channel="bark", webhook_url="MyBarkKey88"), "test", "T", "M")
    assert e_bark is None and u_bark == "https://api.day.app/MyBarkKey88"
    u_fs, _, e_fs = build_webhook_request(NotificationConfig(channel="feishu", webhook_url="fs-hook-uuid-1"), "test", "T", "M")
    assert e_fs is None and u_fs == "https://open.feishu.cn/open-apis/bot/v2/hook/fs-hook-uuid-1"
    u_dt, _, e_dt = build_webhook_request(NotificationConfig(channel="dingtalk", webhook_url="dt_token_abc"), "test", "T", "M")
    assert e_dt is None and u_dt == "https://oapi.dingtalk.com/robot/send?access_token=dt_token_abc"
    u_wc, _, e_wc = build_webhook_request(NotificationConfig(channel="wecom", webhook_url="wc_key_999"), "test", "T", "M")
    assert e_wc is None and u_wc == "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=wc_key_999"

    # Telegram: missing chat_id validation + token shorthand
    _, _, err_missing = build_webhook_request(
        NotificationConfig(channel="telegram", webhook_url="123456:ABCDEF", telegram_chat_id=""),
        event="test",
        title="T",
        message="M",
    )
    assert err_missing is not None
    url, body, err = build_webhook_request(
        NotificationConfig(channel="telegram", webhook_url="123456:ABCDEF", telegram_chat_id="998877"),
        event="test",
        title="T",
        message="M",
    )
    assert err is None
    assert url == "https://api.telegram.org/bot123456:ABCDEF/sendMessage"
    assert body["chat_id"] == "998877" and "T" in body["text"]

    # Generic
    url, body, err = build_webhook_request(
        NotificationConfig(channel="generic", webhook_url="https://example.com/hook"),
        event="quota_warning",
        title="Q",
        message="Body",
        now=1700000000.0,
    )
    assert err is None and body["source"] == "AgentWatch" and body["event"] == "quota_warning" and body["timestamp"] == 1700000000


@pytest.mark.asyncio
async def test_notifier_toast_webhook_and_cooldown():
    toasts: list[tuple[str, str]] = []
    posts: list[tuple[str, dict[str, Any]]] = []

    async def fake_post(url: str, payload: dict[str, Any]) -> tuple[int, str]:
        posts.append((url, payload))
        return 200, "ok"

    disp = NotificationDispatcher(
        toast_callback=lambda t, m: toasts.append((t, m)),
        http_sender=fake_post,
    )
    cfg = NotificationConfig(
        enabled=True,
        windows_toast=True,
        channel="bark",
        webhook_url="https://api.day.app/SUPER_SECRET_KEY",
        events=["quota_warning"],
        cooldown_minutes=10,
    )

    # First delivery succeeds via both toast + Bark, and never leaks secret key in summary
    ok1, msg1 = await disp.notify(cfg, "quota_warning", "额度预警", "剩 10%", dedupe_key="quota:codex:5h", now=1000.0)
    assert ok1 is True
    assert ("Windows 桌面通知" in msg1 or "macOS 桌面通知" in msg1 or "系统桌面通知" in msg1) and "Bark" in msg1
    assert "SUPER_SECRET_KEY" not in msg1
    assert len(toasts) == 1 and len(posts) == 1

    # Within 10-minute cooldown -> deduplicated!
    ok2, msg2 = await disp.notify(cfg, "quota_warning", "额度预警", "剩 9%", dedupe_key="quota:codex:5h", now=1200.0)
    assert ok2 is False and "冷却" in msg2
    assert len(posts) == 1

    # After cooldown expires -> sends again
    ok3, _ = await disp.notify(cfg, "quota_warning", "额度预警", "剩 5%", dedupe_key="quota:codex:5h", now=1700.0)
    assert ok3 is True and len(posts) == 2

    # Unsubscribed event is skipped
    ok4, _ = await disp.notify(cfg, "budget_alert", "预算", "超限", now=1800.0)
    assert ok4 is False and len(posts) == 2

    # One-click test_send bypasses enabled=False and cooldown
    disabled_cfg = cfg.model_copy(update={"enabled": False})
    ok_test, msg_test = await disp.test_send(disabled_cfg, now=1805.0)
    assert ok_test is True and "Bark" in msg_test and len(posts) == 3


def test_api_session_rules_guard_events_and_notify_test(tmp_path: Path):
    cfg_mgr = ConfigManager(config_path=tmp_path / "config.yaml")
    rt = AgentWatchRuntime(config_manager=cfg_mgr)
    toasts: list[tuple[str, str]] = []
    rt.notifier.set_toast_callback(lambda t, m: toasts.append((t, m)))
    app = create_app(runtime=rt, start_scheduler=False)

    with TestClient(app) as client:
        # 1. Bootstrap includes guard_events
        r_boot = client.get("/api/v1/bootstrap")
        assert r_boot.status_code == 200
        boot = r_boot.json()
        assert "guard_events" in boot
        assert "notifications" in boot["config"]

        # 2. HUD includes context fields
        r_hud = client.get("/api/v1/hud")
        assert r_hud.status_code == 200
        hud = r_hud.json()
        assert "has_context_alert" in hud
        if hud["tools"]:
            assert "context_percent" in hud["tools"][0]
            assert "cache_drop_warning" in hud["tools"][0]

        # 3. Single-session pin/ignore/clear endpoints
        r_pin = client.post("/api/v1/shutdown/session-rule", json={"action": "pin", "session_id": "sess-xyz"})
        assert r_pin.status_code == 200
        assert r_pin.json()["shutdown"]["pinned_session_id"] == "sess-xyz"

        r_ign = client.post("/api/v1/shutdown/session-rule", json={"action": "ignore", "session_id": "sess-xyz"})
        assert r_ign.status_code == 200
        assert r_ign.json()["shutdown"]["pinned_session_id"] == ""
        assert "sess-xyz" in r_ign.json()["shutdown"]["ignored_sessions"]

        r_clr = client.post("/api/v1/shutdown/session-rule", json={"action": "clear"})
        assert r_clr.status_code == 200
        assert r_clr.json()["shutdown"]["ignored_sessions"] == []

        # 4. Guard events log captured session rule changes
        r_ev = client.get("/api/v1/guard/events?limit=10")
        assert r_ev.status_code == 200
        assert any(e["event_type"] == "session_rule" for e in r_ev.json()["events"])

        # 5. Notification test endpoint delivers Windows toast and logs event
        r_test = client.post("/api/v1/notifications/test", json={"windows_toast": True, "webhook_url": ""})
        assert r_test.status_code == 200
        assert r_test.json()["ok"] is True
        assert len(toasts) == 1
        assert any(e["event_type"] == "notification_test" for e in r_test.json()["guard_events"])

        # 6. Whitelisted open-path rejects invalid targets
        r_bad = client.post("/api/v1/system/open-path", json={"target": "../../windows"})
        assert r_bad.status_code == 400

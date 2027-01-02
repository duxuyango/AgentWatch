from __future__ import annotations

import logging
import platform
import re
import threading
import time
from typing import Any, Awaitable, Callable
from urllib.parse import urlparse

import httpx

from .models import NotificationConfig

logger = logging.getLogger(__name__)

CHANNEL_LABELS: dict[str, str] = {
    "generic": "通用 Webhook",
    "bark": "Bark",
    "feishu": "飞书",
    "dingtalk": "钉钉",
    "wecom": "企业微信",
    "serverchan": "Server酱",
    "telegram": "Telegram",
}

HttpSender = Callable[[str, dict[str, Any]], Awaitable[tuple[int, str]]]


def mask_webhook_host(url: str) -> str:
    """Return host-only representation without ever exposing tokens or query strings."""
    try:
        parsed = urlparse(url.strip())
        if parsed.hostname:
            return parsed.hostname
    except Exception:
        pass
    return "webhook"


def resolve_channel_webhook_url(channel: str, raw_input: str) -> tuple[str | None, str | None]:
    """Accept either a bare Key/Token or a full http(s):// URL and normalize to target endpoint."""
    raw = (raw_input or "").strip()
    if not raw:
        return None, "未填写 Key 或 Webhook 地址"

    ch = (channel or "generic").strip().lower()
    if raw.startswith(("http://", "https://")):
        return (raw.rstrip("/") if ch == "bark" else raw), None

    # Strip accidental whitespace or leading/trailing slashes
    key = raw.strip("/")
    if any(c.isspace() for c in key):
        return None, "Key 格式无效，不能包含空格"

    if ch == "serverchan":
        if key.lower().endswith(".send"):
            key = key[:-5]
        m_v3 = re.match(r"^sctp(\d+)t", key, re.IGNORECASE)
        if m_v3:
            return f"https://{m_v3.group(1)}.push.ft07.com/send/{key}.send", None
        return f"https://sctapi.ftqq.com/{key}.send", None

    if ch == "bark":
        return f"https://api.day.app/{key}", None

    if ch == "feishu":
        return f"https://open.feishu.cn/open-apis/bot/v2/hook/{key}", None

    if ch == "dingtalk":
        if key.startswith("access_token="):
            key = key[len("access_token=") :]
        return f"https://oapi.dingtalk.com/robot/send?access_token={key}", None

    if ch == "wecom":
        if key.startswith("key="):
            key = key[len("key=") :]
        return f"https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key={key}", None

    if ch == "telegram":
        token = key[3:] if key.startswith("bot") else key
        return f"https://api.telegram.org/bot{token}/sendMessage", None

    return None, "通用 Webhook 需填完整 http:// 或 https:// 地址"


def build_webhook_request(
    cfg: NotificationConfig,
    event: str,
    title: str,
    message: str,
    level: str = "info",
    now: float | None = None,
) -> tuple[str | None, dict[str, Any] | None, str | None]:
    """Build (target_url, json_payload, validation_error) for the configured channel."""
    channel = (cfg.channel or "generic").strip().lower()
    raw_url = (cfg.webhook_url or "").strip()
    ts = int(now if now is not None else time.time())

    if channel == "telegram":
        chat_id = (cfg.telegram_chat_id or "").strip()
        if not chat_id:
            return None, None, "请填写 Telegram Chat ID"

    url, err = resolve_channel_webhook_url(channel, raw_url)
    if err or not url:
        return None, None, err or "未填写 Key 或 Webhook 地址"

    if channel == "telegram":
        payload = {
            "chat_id": (cfg.telegram_chat_id or "").strip(),
            "text": f"{title}\n\n{message}",
        }
        return url, payload, None

    if channel == "bark":
        payload = {
            "title": title,
            "body": message,
            "group": "AgentWatch",
            "level": "timeSensitive" if level in ("warning", "danger") else "active",
        }
        return url, payload, None

    if channel == "feishu":
        payload = {
            "msg_type": "text",
            "content": {"text": f"{title}\n{message}"},
        }
        return url, payload, None

    if channel == "dingtalk":
        payload = {
            "msgtype": "markdown",
            "markdown": {
                "title": title,
                "text": f"### {title}\n\n{message}",
            },
        }
        return url, payload, None

    if channel == "wecom":
        payload = {
            "msgtype": "markdown",
            "markdown": {
                "content": f"**{title}**\n{message}",
            },
        }
        return url, payload, None

    if channel == "serverchan":
        payload = {
            "title": title,
            "desp": message,
        }
        return url, payload, None

    # Default: generic JSON webhook
    payload = {
        "source": "AgentWatch",
        "event": event,
        "level": level,
        "title": title,
        "message": message,
        "timestamp": ts,
    }
    return url, payload, None


async def _default_http_post(url: str, payload: dict[str, Any]) -> tuple[int, str]:
    async with httpx.AsyncClient(timeout=8.0, follow_redirects=True) as client:
        resp = await client.post(url, json=payload)
        return resp.status_code, (resp.text or "")[:200]


class NotificationDispatcher:
    """Opt-in desktop toast + mobile/IM webhook dispatcher with cooldown deduplication."""

    def __init__(
        self,
        toast_callback: Callable[[str, str], None] | None = None,
        http_sender: HttpSender | None = None,
    ) -> None:
        self._toast_callback = toast_callback
        self._http_sender: HttpSender = http_sender or _default_http_post
        self._last_sent: dict[str, float] = {}
        self._lock = threading.Lock()

    def set_toast_callback(self, cb: Callable[[str, str], None] | None) -> None:
        with self._lock:
            self._toast_callback = cb

    def _in_cooldown(self, key: str, cooldown_seconds: float, now: float) -> bool:
        with self._lock:
            last = self._last_sent.get(key)
            if last is None:
                return False
            return (now - last) < cooldown_seconds

    def _mark_sent(self, key: str, now: float) -> None:
        with self._lock:
            self._last_sent[key] = now

    async def notify(
        self,
        cfg: NotificationConfig,
        event: str,
        title: str,
        message: str,
        level: str = "info",
        dedupe_key: str | None = None,
        force: bool = False,
        now: float | None = None,
    ) -> tuple[bool, str]:
        """Dispatch an alert to Windows toast and/or configured mobile webhook.

        Returns (delivered_any, human_readable_summary). Never logs or returns secrets.
        """
        ts = now if now is not None else time.time()
        key = dedupe_key or event

        if not force:
            if not cfg.enabled:
                return False, "通知推送未开启"
            allowed = set(cfg.events or [])
            if event not in allowed:
                return False, f"事件 {event} 未启用推送"
            cooldown_sec = max(60.0, float(cfg.cooldown_minutes) * 60.0)
            if self._in_cooldown(key, cooldown_sec, ts):
                return False, "冷却期内已去重"

        delivered_parts: list[str] = []
        error_parts: list[str] = []

        # 1. Native desktop notification (Windows tray toast / macOS Notification Center)
        toast_cb = self._toast_callback
        if cfg.windows_toast and toast_cb is not None:
            try:
                toast_cb(title, message)
                sys_name = platform.system()
                if sys_name == "Darwin":
                    delivered_parts.append("macOS 桌面通知")
                elif sys_name == "Windows":
                    delivered_parts.append("Windows 桌面通知")
                else:
                    delivered_parts.append("系统桌面通知")
            except Exception as exc:
                logger.warning("Desktop toast failed: %s", exc)
                error_parts.append("桌面通知异常")

        # 2. Mobile / IM webhook push
        has_webhook = bool((cfg.webhook_url or "").strip())
        if has_webhook:
            channel = (cfg.channel or "generic").strip().lower()
            ch_label = CHANNEL_LABELS.get(channel, "Webhook")
            url, payload, err = build_webhook_request(
                cfg=cfg,
                event=event,
                title=title,
                message=message,
                level=level,
                now=ts,
            )
            if err or not url or payload is None:
                error_parts.append(f"{ch_label}: {err or '配置无效'}")
            else:
                try:
                    status_code, _body = await self._http_sender(url, payload)
                    if 200 <= status_code < 300:
                        delivered_parts.append(f"{ch_label} 推送")
                    else:
                        logger.warning(
                            "Webhook push failed (%s -> %s): HTTP %s",
                            channel,
                            mask_webhook_host(url),
                            status_code,
                        )
                        error_parts.append(f"{ch_label} 返回 HTTP {status_code}")
                except Exception as exc:
                    logger.warning(
                        "Webhook push error (%s -> %s): %s",
                        channel,
                        mask_webhook_host(url),
                        type(exc).__name__,
                    )
                    error_parts.append(f"{ch_label} 连接失败 ({type(exc).__name__})")

        if delivered_parts:
            if not force:
                self._mark_sent(key, ts)
            msg = "已发送 " + " + ".join(delivered_parts)
            if error_parts:
                msg += "（部分失败：" + "；".join(error_parts) + "）"
            return True, msg

        if error_parts:
            return False, "推送失败：" + "；".join(error_parts)
        return False, "未启用桌面通知且未填写 Webhook 地址"

    async def test_send(self, cfg: NotificationConfig, now: float | None = None) -> tuple[bool, str]:
        """Send a one-click connectivity test notification ignoring master switch & cooldown."""
        return await self.notify(
            cfg=cfg,
            event="test",
            title="AgentWatch · 测试通知",
            message="通知通道连接成功！后续将在关机倒计时、任务卡死 200s 或额度/预算预警时自动提醒。",
            level="info",
            dedupe_key="test",
            force=True,
            now=now,
        )

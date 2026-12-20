from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Awaitable, Callable

import httpx

logger = logging.getLogger(__name__)

HttpJsonGetter = Callable[[str], Awaitable[Any]]

INDICATOR_LABELS: dict[str, str] = {
    "none": "正常",
    "minor": "轻微降级",
    "major": "部分故障",
    "critical": "严重中断",
    "unknown": "未连通",
}

SERVICES: list[dict[str, Any]] = [
    {
        "service_id": "google_ai",
        "name": "Google AI / Antigravity",
        "provider_ids": ["antigravity", "gemini_cli"],
        "kind": "gcp",
        "url": "https://status.cloud.google.com/incidents.json",
        "page_url": "https://status.cloud.google.com",
    },
    {
        "service_id": "openai",
        "name": "OpenAI / Codex",
        "provider_ids": ["codex"],
        "kind": "statuspage",
        "url": "https://status.openai.com/api/v2/summary.json",
        "page_url": "https://status.openai.com",
    },
    {
        "service_id": "deepseek",
        "name": "DeepSeek / DSH",
        "provider_ids": ["dsh"],
        "kind": "statuspage",
        "url": "https://status.deepseek.com/api/v2/summary.json",
        "page_url": "https://status.deepseek.com",
    },
    {
        "service_id": "anthropic",
        "name": "Anthropic / Claude",
        "provider_ids": ["claude_code"],
        "kind": "statuspage",
        "url": "https://status.anthropic.com/api/v2/summary.json",
        "page_url": "https://status.anthropic.com",
    },
]


async def _default_json_get(url: str) -> Any:
    async with httpx.AsyncClient(timeout=6.0, follow_redirects=True) as client:
        resp = await client.get(url, headers={"Accept": "application/json", "User-Agent": "AgentWatch/1.0"})
        resp.raise_for_status()
        return resp.json()


def parse_statuspage_summary(data: Any) -> tuple[str, str, str]:
    """Parse Atlassian Statuspage /api/v2/summary.json into (indicator, description, incident_title)."""
    if not isinstance(data, dict):
        return "unknown", "响应格式异常", ""
    st = data.get("status") if isinstance(data.get("status"), dict) else {}
    ind = str(st.get("indicator") or "none").strip().lower()
    if ind not in INDICATOR_LABELS:
        ind = "minor"
    desc = str(st.get("description") or INDICATOR_LABELS.get(ind, "正常"))
    inc_title = ""
    incidents = data.get("incidents")
    if isinstance(incidents, list):
        for inc in incidents:
            if isinstance(inc, dict) and str(inc.get("status") or "").lower() != "resolved":
                inc_title = str(inc.get("name") or "")
                break
    return ind, desc, inc_title


def parse_gcp_incidents(data: Any) -> tuple[str, str, str]:
    """Parse Google Cloud public incidents.json filtering for active AI/Vertex/Gemini disruptions."""
    if not isinstance(data, list):
        return "unknown", "响应格式异常", ""
    ai_keywords = ("vertex", "gemini", "ai platform", "generative", "google ai", "ai studio")
    for inc in data[:40]:
        if not isinstance(inc, dict):
            continue
        if inc.get("end"):
            continue  # Already resolved
        svc = str(inc.get("service_name") or "").lower()
        desc = str(inc.get("external_desc") or "")
        hay = f"{svc} {desc.lower()}"
        if any(k in hay for k in ai_keywords):
            sev = str(inc.get("severity") or "").lower()
            ind = "major" if sev in ("high", "critical", "outage") else "minor"
            return ind, str(inc.get("service_name") or "Google AI 异常"), desc[:120]
    return "none", "All Systems Operational", ""


class ServiceStatusRadar:
    """Low-frequency public statuspage radar for upstream AI providers (strictly read-only)."""

    def __init__(self, http_getter: HttpJsonGetter | None = None) -> None:
        self._http_getter: HttpJsonGetter = http_getter or _default_json_get
        self.statuses: dict[str, dict[str, Any]] = {}
        self.last_polled_at: float = 0.0

    async def poll_all(self, now: float | None = None) -> dict[str, dict[str, Any]]:
        ts = now if now is not None else time.time()

        async def _check_one(svc: dict[str, Any]) -> tuple[str, dict[str, Any]]:
            sid = svc["service_id"]
            try:
                raw = await asyncio.wait_for(self._http_getter(svc["url"]), timeout=6.5)
                if svc["kind"] == "gcp":
                    ind, desc, inc_title = parse_gcp_incidents(raw)
                else:
                    ind, desc, inc_title = parse_statuspage_summary(raw)
            except Exception as exc:
                logger.debug("Status radar unreachable for %s: %s", sid, type(exc).__name__)
                ind, desc, inc_title = "unknown", "网络未连通或接口超时", ""

            return sid, {
                "service_id": sid,
                "name": svc["name"],
                "provider_ids": list(svc["provider_ids"]),
                "indicator": ind,
                "label": INDICATOR_LABELS.get(ind, "未知"),
                "is_degraded": ind in ("minor", "major", "critical"),
                "description": desc,
                "incident_title": inc_title,
                "page_url": svc["page_url"],
                "updated_at": ts,
            }

        results = await asyncio.gather(*(_check_one(s) for s in SERVICES))
        self.statuses = {sid: item for sid, item in results}
        self.last_polled_at = ts
        return self.statuses

    def provider_status_map(self) -> dict[str, dict[str, Any]]:
        """Map provider_id (antigravity/codex/dsh/claude_code/gemini_cli) -> upstream service status."""
        out: dict[str, dict[str, Any]] = {}
        for item in self.statuses.values():
            for pid in item.get("provider_ids") or []:
                out[pid] = item
        return out

    def degraded_list(self) -> list[dict[str, Any]]:
        return [s for s in self.statuses.values() if s.get("is_degraded")]

from __future__ import annotations

import asyncio
import json
import os
import time
from pathlib import Path
from typing import Any

try:
    from compression import zstd as _stdlib_zstd  # Python 3.14+
except ImportError:
    _stdlib_zstd = None

try:
    import zstandard as _zstandard  # Python 3.11-3.13 fallback
except ImportError:
    _zstandard = None


def _decompress_zstd(data: bytes) -> bytes:
    if _stdlib_zstd is not None:
        return _stdlib_zstd.decompress(data)
    if _zstandard is not None:
        return _zstandard.ZstdDecompressor().decompress(data)
    raise RuntimeError("zstd decompression requires Python 3.14+ or the 'zstandard' package")

import httpx

from agentwatch.core.interfaces import BaseProvider
from agentwatch.core.models import (
    ActivitySnapshot,
    AppConfig,
    ProviderStatus,
    QuotaBucket,
    QuotaSnapshot,
    QuotaSourceOption,
    TaskInfo,
    UsageEvent,
)
from ._utils import (
    extract_json_path,
    is_process_running,
    parse_iso_timestamp,
    project_name_from_path,
    run_quota_json_command,
)


class DshProvider(BaseProvider):
    """Read-only local provider for DeepSeek Harness (DSH) with user-selectable quota sources."""

    id = "dsh"
    display_name = "DSH"
    color = "#a78bfa"

    def __init__(self, base_dir: Path | None = None) -> None:
        home = Path(os.environ.get("USERPROFILE") or Path.home())
        self.base_dir = base_dir or (home / ".dsh")
        self.sessions_dir = self.base_dir / "sessions"
        self._file_cache: dict[str, tuple[float, int]] = {}
        self._summary_cache: dict[str, tuple[float, int, dict[str, Any]]] = {}
        self._hook_override: dict[str, Any] | None = None

    def _get_session_summary(self, zpath: Path) -> dict[str, Any]:
        st = zpath.stat()
        key = str(zpath)
        cached = self._summary_cache.get(key)
        if cached and cached[0] == st.st_mtime and cached[1] == st.st_size:
            return cached[2]
        parsed = self._parse_session_zstd(zpath, collect_events=False)
        self._summary_cache[key] = (st.st_mtime, st.st_size, parsed)
        return parsed

    def handle_hook(self, payload: dict[str, Any]) -> None:
        self._hook_override = {"payload": payload, "ts": time.time()}

    def _parse_session_zstd(self, zpath: Path, collect_events: bool = True) -> dict[str, Any]:
        info: dict[str, Any] = {
            "session_id": zpath.parent.name,
            "cwd": "",
            "project_name": "",
            "title": "",
            "model": "deepseek-v4-flash",
            "in_turn": False,
            "tps": 0.0,
            "mtime": 0.0,
            "events": [],
        }
        try:
            st = zpath.stat()
            info["mtime"] = st.st_mtime
            raw = _decompress_zstd(zpath.read_bytes()).decode("utf-8", errors="ignore")

            sid = zpath.parent.name
            cwd = ""
            proj_name = ""
            title = ""
            model = "deepseek-v4-flash"
            open_turns: set[int] = set()
            last_step_start_ms = 0
            last_tps = 0.0
            events: list[UsageEvent] = []

            for idx, line in enumerate(raw.splitlines()):
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except Exception:
                    continue
                etype = obj.get("type")
                seq = obj.get("seq", idx)
                t_ms = int(obj.get("time") or obj.get("createdAt") or 0)
                ts = (t_ms / 1000.0) if t_ms > 1e10 else (float(t_ms) if t_ms > 0 else st.st_mtime)
                data = obj.get("data") if isinstance(obj.get("data"), dict) else {}

                if etype == "session":
                    if obj.get("id"):
                        sid = str(obj["id"])
                    if obj.get("cwd"):
                        cwd = str(obj["cwd"])
                        proj_name = project_name_from_path(cwd)
                elif etype == "session/title":
                    if data.get("title"):
                        title = str(data["title"]).strip()
                elif etype == "request/context":
                    if data.get("model"):
                        model = str(data["model"])
                elif etype == "turn/start":
                    turn_id = int(data.get("turn", 0))
                    open_turns.add(turn_id)
                elif etype == "turn/end":
                    turn_id = int(data.get("turn", 0))
                    open_turns.discard(turn_id)
                elif etype == "step/start":
                    last_step_start_ms = t_ms
                elif etype == "user/message":
                    if collect_events:
                        events.append(
                            UsageEvent(
                                event_id=f"dsh:{sid}:u:{seq}",
                                provider_id=self.id,
                                session_id=sid,
                                project_name=proj_name or title,
                                model=model,
                                timestamp=ts,
                                message_count=1,
                            )
                        )
                elif etype == "assistant/message":
                    usage = data.get("usage")
                    if isinstance(usage, dict):
                        in_tok = int(usage.get("inputTokens") or usage.get("input_tokens") or 0)
                        out_tok = int(usage.get("outputTokens") or usage.get("output_tokens") or 0)
                        cache_read = int(usage.get("cacheReadTokens") or usage.get("cache_read_tokens") or 0)
                        cache_write = int(usage.get("cacheWriteTokens") or usage.get("cache_write_tokens") or 0)
                        reason_tok = int(usage.get("reasoningTokens") or usage.get("reasoning_tokens") or 0)
                        total = in_tok + out_tok + cache_read + cache_write
                        dur_ms = 0
                        if last_step_start_ms > 0 and t_ms > last_step_start_ms:
                            dur_ms = min(300_000, t_ms - last_step_start_ms)
                            if out_tok > 0 and dur_ms >= 500:
                                last_tps = min(350.0, round(out_tok / (dur_ms / 1000.0), 1))
                        if collect_events and total > 0:
                            events.append(
                                UsageEvent(
                                    event_id=f"dsh:{sid}:a:{seq}",
                                    provider_id=self.id,
                                    session_id=sid,
                                    project_name=proj_name or title,
                                    model=model,
                                    timestamp=ts,
                                    input_tokens=in_tok,
                                    output_tokens=out_tok,
                                    reasoning_tokens=reason_tok,
                                    cache_read_tokens=cache_read,
                                    cache_write_tokens=cache_write,
                                    total_tokens=total,
                                    duration_ms=dur_ms,
                                )
                            )

            info.update(
                {
                    "session_id": sid,
                    "cwd": cwd,
                    "project_name": proj_name or title or "DSH",
                    "title": title or proj_name or "DSH 会话",
                    "model": model,
                    "in_turn": len(open_turns) > 0,
                    "tps": last_tps,
                    "events": events,
                }
            )
        except Exception:
            pass
        return info

    def _probe_activity_sync(self) -> ActivitySnapshot:
        now = time.time()
        proc_alive = is_process_running(["@deepseek-ai/dsh", "dsh"])
        zfiles: list[Path] = []
        if self.sessions_dir.exists():
            zfiles = sorted(
                self.sessions_dir.rglob("session.jsonl.zstd"),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )[:6]

        active_tasks: list[TaskInfo] = []
        recent_tasks: list[TaskInfo] = []
        total_tps = 0.0
        latest_ts = 0.0

        for zpath in zfiles:
            mtime = zpath.stat().st_mtime
            latest_ts = max(latest_ts, mtime)
            parsed = self._get_session_summary(zpath)
            age = now - mtime
            is_running = parsed["in_turn"] and age <= 90.0 and (proc_alive or age <= 30.0)
            tps = parsed["tps"] if (is_running and age <= 60.0) else 0.0

            task = TaskInfo(
                session_id=parsed["session_id"],
                project_name=parsed["project_name"],
                project_path=parsed["cwd"],
                title=parsed["title"],
                status=ProviderStatus.RUNNING if is_running else ProviderStatus.IDLE,
                model=parsed["model"],
                tps=tps,
                last_active_at=mtime,
            )
            if is_running:
                active_tasks.append(task)
                total_tps += tps
            elif len(recent_tasks) < 5:
                recent_tasks.append(task)

        if active_tasks:
            status = ProviderStatus.RUNNING
        elif zfiles or proc_alive:
            status = ProviderStatus.IDLE
        else:
            status = ProviderStatus.OFFLINE

        return ActivitySnapshot(
            provider_id=self.id,
            display_name=self.display_name,
            color=self.color,
            status=status,
            active_tasks=active_tasks,
            recent_tasks=recent_tasks,
            live_tps=round(total_tps, 1),
            burn_rate_per_min=round(total_tps * 60.0, 1),
            last_active_at=latest_ts,
            source="session.jsonl.zstd",
            updated_at=now,
        )

    async def probe_activity(self) -> ActivitySnapshot:
        return await asyncio.to_thread(self._probe_activity_sync)

    def _collect_usage_sync(self, since_ts: float | None = None) -> list[UsageEvent]:
        if not self.sessions_dir.exists():
            return []
        out: list[UsageEvent] = []
        for zpath in self.sessions_dir.rglob("session.jsonl.zstd"):
            try:
                st = zpath.stat()
                if since_ts is not None and st.st_mtime < since_ts:
                    continue
                key = str(zpath)
                cached = self._file_cache.get(key)
                if cached and cached == (st.st_mtime, st.st_size):
                    continue
                parsed = self._parse_session_zstd(zpath)
                out.extend(parsed["events"])
                self._file_cache[key] = (st.st_mtime, st.st_size)
            except Exception:
                continue
        return out

    async def collect_usage_events(self, since_ts: float | None = None) -> list[UsageEvent]:
        return await asyncio.to_thread(self._collect_usage_sync, since_ts)

    def available_quota_sources(self) -> list[QuotaSourceOption]:
        return [
            QuotaSourceOption(id="none", label="仅监控运行态（不查额度）", description="零配置，不发起网络请求"),
            QuotaSourceOption(id="deepseek_api", label="DeepSeek 官方余额", description="查询 /user/balance 账户余额"),
            QuotaSourceOption(id="dsh_quota_monitor", label="dsh-quota-monitor 插件", description="读取本机 DSH 插件接口"),
            QuotaSourceOption(id="custom_http", label="自定义中转站 HTTP", description="填写 URL 与 JSON 字段路径"),
            QuotaSourceOption(id="custom_command", label="自定义本地脚本", description="运行返回 JSON 的命令"),
        ]

    async def probe_quota(self, config: AppConfig) -> QuotaSnapshot:
        dcfg = config.dsh_quota
        now = time.time()
        sources = self.available_quota_sources()
        mode = dcfg.mode or "none"

        if mode == "none":
            return QuotaSnapshot(
                provider_id=self.id,
                source_id="none",
                source_label="仅监控运行态",
                buckets=[],
                available_sources=sources,
                updated_at=now,
            )

        if mode == "deepseek_api":
            api_key = dcfg.api_key.strip() or os.environ.get(dcfg.api_key_env or "DEEPSEEK_API_KEY", "").strip()
            if not api_key:
                return QuotaSnapshot(
                    provider_id=self.id,
                    source_id="deepseek_api",
                    source_label="DeepSeek 官方余额",
                    available_sources=sources,
                    error="请在设置中填写 API Key 或配置环境变量",
                    updated_at=now,
                )
            url = dcfg.api_base_url.rstrip("/") + "/user/balance"
            try:
                async with httpx.AsyncClient(timeout=8.0) as client:
                    resp = await client.get(url, headers={"Authorization": f"Bearer {api_key}"})
                    resp.raise_for_status()
                    data = resp.json()
                buckets: list[QuotaBucket] = []
                for idx, item in enumerate(data.get("balance_infos") or []):
                    cur = item.get("currency", "CNY")
                    sym = "¥" if cur == "CNY" else "$"
                    total_bal = float(item.get("total_balance") or 0.0)
                    buckets.append(
                        QuotaBucket(
                            id=f"ds_{cur.lower()}_{idx}",
                            label=f"DeepSeek 账户余额 ({cur})",
                            balance_text=f"{sym}{total_bal:.2f}",
                            is_warning=total_bal < 5.0,
                        )
                    )
                return QuotaSnapshot(
                    provider_id=self.id,
                    source_id="deepseek_api",
                    source_label="DeepSeek 官方余额",
                    buckets=buckets,
                    available_sources=sources,
                    updated_at=now,
                )
            except Exception as exc:
                return QuotaSnapshot(
                    provider_id=self.id,
                    source_id="deepseek_api",
                    source_label="DeepSeek 官方余额",
                    available_sources=sources,
                    error=f"查询失败: {exc}",
                    updated_at=now,
                )

        if mode == "dsh_quota_monitor":
            endpoint = dcfg.plugin_endpoint.strip() or "http://127.0.0.1:3080/api/quota"
            try:
                async with httpx.AsyncClient(timeout=5.0) as client:
                    resp = await client.get(endpoint)
                    resp.raise_for_status()
                    data = resp.json()
                from .antigravity import _parse_external_quota_json
                buckets = _parse_external_quota_json(data if isinstance(data, dict) else {}, "dsh")
                if not buckets and isinstance(data, dict):
                    val = extract_json_path(data, "balance") or extract_json_path(data, "remaining")
                    if val is not None:
                        buckets.append(QuotaBucket(id="plugin", label="DSH 插件余额", balance_text=str(val)))
                return QuotaSnapshot(
                    provider_id=self.id,
                    source_id="dsh_quota_monitor",
                    source_label="dsh-quota-monitor",
                    buckets=buckets,
                    available_sources=sources,
                    updated_at=now,
                )
            except Exception as exc:
                return QuotaSnapshot(
                    provider_id=self.id,
                    source_id="dsh_quota_monitor",
                    source_label="dsh-quota-monitor",
                    available_sources=sources,
                    error=f"未连接到插件端点 ({endpoint}): {exc}",
                    updated_at=now,
                )

        if mode == "custom_http":
            url = dcfg.custom_http_url.strip()
            if not url:
                return QuotaSnapshot(
                    provider_id=self.id,
                    source_id="custom_http",
                    source_label="自定义中转 HTTP",
                    available_sources=sources,
                    error="请在设置中填写接口 URL",
                    updated_at=now,
                )
            headers = {}
            if dcfg.custom_http_header_name.strip() and dcfg.custom_http_header_value.strip():
                headers[dcfg.custom_http_header_name.strip()] = dcfg.custom_http_header_value.strip()
            try:
                async with httpx.AsyncClient(timeout=8.0) as client:
                    resp = await client.get(url, headers=headers)
                    resp.raise_for_status()
                    data = resp.json()
                val = extract_json_path(data, dcfg.custom_http_json_path or "balance")
                rem_pct = None
                bal_text = "—"
                if isinstance(val, (int, float)):
                    bal_text = f"{dcfg.custom_http_currency}{float(val):.2f}"
                    if dcfg.custom_http_max_budget > 0:
                        rem_pct = round(min(100.0, max(0.0, (float(val) / dcfg.custom_http_max_budget) * 100.0)), 1)
                elif val is not None:
                    bal_text = f"{dcfg.custom_http_currency}{val}"
                return QuotaSnapshot(
                    provider_id=self.id,
                    source_id="custom_http",
                    source_label="自定义中转 HTTP",
                    buckets=[
                        QuotaBucket(
                            id="custom_http",
                            label="自定义接口余额",
                            balance_text=bal_text,
                            remaining_percent=rem_pct,
                            is_warning=bool(rem_pct is not None and rem_pct <= config.low_quota_alert_percent),
                        )
                    ],
                    available_sources=sources,
                    updated_at=now,
                )
            except Exception as exc:
                return QuotaSnapshot(
                    provider_id=self.id,
                    source_id="custom_http",
                    source_label="自定义中转 HTTP",
                    available_sources=sources,
                    error=f"接口请求失败: {exc}",
                    updated_at=now,
                )

        if mode == "custom_command":
            cmd = dcfg.custom_command.strip()
            if not cmd:
                return QuotaSnapshot(
                    provider_id=self.id,
                    source_id="custom_command",
                    source_label="自定义脚本",
                    available_sources=sources,
                    error="请在设置中填写本地命令",
                    updated_at=now,
                )
            try:
                data = await run_quota_json_command(cmd)
                from .antigravity import _parse_external_quota_json
                buckets = _parse_external_quota_json(data if isinstance(data, dict) else {}, "dsh")
                return QuotaSnapshot(
                    provider_id=self.id,
                    source_id="custom_command",
                    source_label="自定义脚本",
                    buckets=buckets,
                    available_sources=sources,
                    updated_at=now,
                )
            except Exception as exc:
                return QuotaSnapshot(
                    provider_id=self.id,
                    source_id="custom_command",
                    source_label="自定义脚本",
                    available_sources=sources,
                    error=str(exc),
                    updated_at=now,
                )

        return QuotaSnapshot(
            provider_id=self.id,
            source_id=mode,
            source_label=mode,
            available_sources=sources,
            updated_at=now,
        )

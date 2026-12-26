from __future__ import annotations

import asyncio
import json
import os
import shutil
import sqlite3
import time
from pathlib import Path
from typing import Any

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
    is_process_running,
    parse_iso_timestamp,
    project_name_from_path,
    run_quota_json_command,
)


class AntigravityProvider(BaseProvider):
    """Read-only local provider for Google Antigravity."""

    id = "antigravity"
    display_name = "Antigravity"
    color = "#7aa2ff"

    def __init__(self, base_dir: Path | None = None) -> None:
        home = Path(os.environ.get("USERPROFILE") or Path.home())
        self.base_dir = base_dir or (home / ".gemini" / "antigravity")
        self.summaries_db = self.base_dir / "conversation_summaries.db"
        self.brain_dir = self.base_dir / "brain"
        self._file_cache: dict[str, tuple[float, int]] = {}
        self._hook_override: dict[str, Any] | None = None

    def handle_hook(self, payload: dict[str, Any]) -> None:
        self._hook_override = {"payload": payload, "ts": time.time()}

    def _read_summaries(self) -> dict[str, dict[str, Any]]:
        if not self.summaries_db.exists():
            return {}
        out: dict[str, dict[str, Any]] = {}
        try:
            con = sqlite3.connect(f"file:{self.summaries_db}?mode=ro", uri=True, timeout=2.0)
            con.row_factory = sqlite3.Row
            try:
                rows = con.execute(
                    """
                    SELECT conversation_id, title, workspace_uris, status,
                           last_modified_time, not_fully_idle, killed, parent_conversation_id
                    FROM conversation_summaries
                    ORDER BY last_modified_time DESC
                    LIMIT 200
                    """
                ).fetchall()
                for r in rows:
                    cid = r["conversation_id"]
                    ws_raw = r["workspace_uris"] or ""
                    proj_path = ""
                    proj_name = ""
                    if ws_raw:
                        try:
                            parsed = json.loads(ws_raw)
                            if isinstance(parsed, list) and parsed:
                                proj_path = str(parsed[0])
                            elif isinstance(parsed, str):
                                proj_path = parsed
                        except Exception:
                            proj_path = ws_raw.split(",")[0].strip().strip("[]\"'")
                        proj_name = project_name_from_path(proj_path)
                    out[cid] = {
                        "conversation_id": cid,
                        "title": (r["title"] or "").strip(),
                        "project_path": proj_path,
                        "project_name": proj_name or (r["title"] or "").strip() or "Antigravity",
                        "status": (r["status"] or "").upper(),
                        "last_modified": parse_iso_timestamp(r["last_modified_time"]),
                        "not_fully_idle": bool(r["not_fully_idle"]),
                        "killed": bool(r["killed"]),
                        "is_child": bool(r["parent_conversation_id"]),
                    }
            finally:
                con.close()
        except Exception:
            pass
        return out

    def _estimate_conv_tps_and_model(self, conv_id: str, now: float) -> tuple[float, str, float, int]:
        tfile = self.brain_dir / conv_id / ".system_generated" / "logs" / "transcript.jsonl"
        if not tfile.exists():
            return 0.0, "", 0.0, 0
        try:
            st = tfile.stat()
            mtime = st.st_mtime
            size = st.st_size
            # Tail-read last 128KB for fast live TPS, TTFT, and latest model
            with open(tfile, "rb") as f:
                if size > 131072:
                    f.seek(size - 131072)
                tail = f.read().decode("utf-8", errors="ignore").splitlines()
            if size > 131072 and tail:
                tail = tail[1:]

            model = ""
            prev_ts = 0.0
            last_user_ts = 0.0
            last_ttft_ms = 0
            recent_samples: list[tuple[float, int, float]] = []  # (ts, out_tok, dt)
            for line in tail:
                try:
                    obj = json.loads(line)
                except Exception:
                    continue
                etype = obj.get("type")
                ts = parse_iso_timestamp(obj.get("created_at"))
                if etype == "USER_INPUT":
                    if ts > 0:
                        prev_ts = ts
                        last_user_ts = ts
                elif etype in ("PLANNER_RESPONSE", "CHECKPOINT"):
                    if obj.get("model"):
                        model = str(obj["model"])
                    out_tok = int(obj.get("output_tokens") or 0)
                    raw_ttft = int(obj.get("ttft_ms") or obj.get("time_to_first_token_ms") or 0)
                    if raw_ttft > 0:
                        last_ttft_ms = raw_ttft
                    elif etype == "PLANNER_RESPONSE" and last_user_ts > 0 and ts > last_user_ts:
                        delta_ms = int((ts - last_user_ts) * 1000)
                        if 100 <= delta_ms <= 90_000:
                            last_ttft_ms = delta_ms
                        last_user_ts = 0.0
                    if ts > 0 and out_tok > 0:
                        dt = (ts - prev_ts) if (prev_ts > 0 and 0.5 <= (ts - prev_ts) <= 240.0) else 0.0
                        recent_samples.append((ts, out_tok, dt))
                    if ts > 0:
                        prev_ts = ts

            tps = 0.0
            if recent_samples and (now - mtime) <= 180.0:
                last_ts, last_out, last_dt = recent_samples[-1]
                if last_dt >= 0.8:
                    tps = min(350.0, round(last_out / last_dt, 1))
                elif len(recent_samples) >= 2:
                    dt = max(1.5, last_ts - recent_samples[-2][0])
                    if dt <= 240.0:
                        tps = min(350.0, round(last_out / dt, 1))
                elif (now - last_ts) <= 180.0:
                    dt = max(2.0, min(60.0, now - last_ts))
                    tps = min(350.0, round(last_out / dt, 1))
            return tps, model, mtime, last_ttft_ms
        except Exception:
            return 0.0, "", 0.0, 0

    def _probe_activity_sync(self) -> ActivitySnapshot:
        now = time.time()
        summaries = self._read_summaries()
        app_alive = is_process_running(
            ["antigravity", "language_server_windows", "language_server_macos", "language_server_linux", "agy"]
        )

        active_tasks: list[TaskInfo] = []
        recent_tasks: list[TaskInfo] = []
        total_tps = 0.0
        latest_ts = 0.0
        latest_ttft_ms = 0
        active_subagents = 0

        for cid, info in summaries.items():
            last_mod = info["last_modified"]
            latest_ts = max(latest_ts, last_mod)
            is_running = (
                not info["killed"]
                and (
                    "RUNNING" in info["status"]
                    or "CANCELLING" in info["status"]
                    or info["not_fully_idle"]
                )
            )
            # Guard against stale DB flags if process crashed long ago
            if is_running and not app_alive and (now - last_mod) > 300:
                is_running = False

            if info["is_child"]:
                if is_running and (now - last_mod) <= 300:
                    active_subagents += 1
                continue

            tps = 0.0
            model = ""
            ttft_ms = 0
            if is_running or len(recent_tasks) < 5:
                tps, model, t_mtime, ttft_ms = self._estimate_conv_tps_and_model(cid, now)
                last_mod = max(last_mod, t_mtime)
                latest_ts = max(latest_ts, last_mod)
                if ttft_ms > 0 and latest_ttft_ms == 0:
                    latest_ttft_ms = ttft_ms

            task = TaskInfo(
                session_id=cid,
                project_name=info["project_name"],
                project_path=info["project_path"],
                title=info["title"] or info["project_name"],
                status=ProviderStatus.RUNNING if is_running else ProviderStatus.IDLE,
                model=model,
                tps=tps if is_running else 0.0,
                ttft_ms=ttft_ms,
                subagent_count=active_subagents if is_running else 0,
                last_active_at=last_mod,
            )
            if is_running:
                active_tasks.append(task)
                total_tps += tps
            elif len(recent_tasks) < 5:
                recent_tasks.append(task)

        # Apply recent webhook override if present (within 30s)
        if self._hook_override and (now - self._hook_override["ts"]) <= 30.0:
            p = self._hook_override["payload"]
            if p.get("status") == "running" and not active_tasks:
                active_tasks.append(
                    TaskInfo(
                        session_id=str(p.get("session_id") or "hook"),
                        project_name=str(p.get("project") or "Antigravity"),
                        title=str(p.get("title") or "Hook 活跃任务"),
                        status=ProviderStatus.RUNNING,
                        tps=float(p.get("tps") or 0.0),
                        last_active_at=now,
                    )
                )

        if active_tasks:
            status = ProviderStatus.RUNNING
        elif summaries or app_alive:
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
            ttft_ms=latest_ttft_ms,
            subagent_count=active_subagents,
            source="conversation_summaries.db",
            updated_at=now,
        )

    async def probe_activity(self) -> ActivitySnapshot:
        return await asyncio.to_thread(self._probe_activity_sync)

    def _collect_usage_sync(self, since_ts: float | None = None) -> list[UsageEvent]:
        if not self.brain_dir.exists():
            return []
        summaries = self._read_summaries()
        events: list[UsageEvent] = []

        for tfile in self.brain_dir.glob("*/.system_generated/logs/transcript.jsonl"):
            try:
                st = tfile.stat()
                if since_ts is not None and st.st_mtime < since_ts:
                    continue
                key = str(tfile)
                cached = self._file_cache.get(key)
                if cached and cached == (st.st_mtime, st.st_size):
                    continue

                conv_id = tfile.parents[2].name
                proj_name = summaries.get(conv_id, {}).get("project_name", "")
                last_model = "gemini-4-neon"
                prev_ts = 0.0

                with open(tfile, "r", encoding="utf-8", errors="ignore") as f:
                    for idx, line in enumerate(f):
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            obj = json.loads(line)
                        except Exception:
                            continue
                        etype = obj.get("type")
                        step_idx = obj.get("step_index", idx)
                        ts = parse_iso_timestamp(obj.get("created_at")) or st.st_mtime

                        if etype == "USER_INPUT":
                            events.append(
                                UsageEvent(
                                    event_id=f"agy:{conv_id}:u:{step_idx}",
                                    provider_id=self.id,
                                    session_id=conv_id,
                                    project_name=proj_name,
                                    model=last_model,
                                    timestamp=ts,
                                    message_count=1,
                                )
                            )
                            prev_ts = ts
                        elif etype in ("PLANNER_RESPONSE", "CHECKPOINT"):
                            if obj.get("model"):
                                last_model = str(obj["model"])
                            in_tok = int(obj.get("input_tokens") or 0)
                            cache_read = int(obj.get("cache_read_tokens") or 0)
                            out_tok = int(obj.get("output_tokens") or 0)
                            total = in_tok + cache_read + out_tok
                            if total <= 0:
                                continue
                            dur_ms = 0
                            if prev_ts > 0 and 0 < (ts - prev_ts) <= 300:
                                dur_ms = int((ts - prev_ts) * 1000)
                            ttft_val = int(obj.get("ttft_ms") or obj.get("time_to_first_token_ms") or 0)
                            if ttft_val <= 0 and etype == "PLANNER_RESPONSE" and 100 <= dur_ms <= 90_000:
                                ttft_val = dur_ms
                            prev_ts = ts
                            events.append(
                                UsageEvent(
                                    event_id=f"agy:{conv_id}:r:{step_idx}:{etype}",
                                    provider_id=self.id,
                                    session_id=conv_id,
                                    project_name=proj_name,
                                    model=last_model,
                                    timestamp=ts,
                                    input_tokens=in_tok,
                                    output_tokens=out_tok,
                                    cache_read_tokens=cache_read,
                                    total_tokens=total,
                                    duration_ms=dur_ms,
                                    ttft_ms=ttft_val,
                                    message_count=0,
                                )
                            )
                self._file_cache[key] = (st.st_mtime, st.st_size)
            except Exception:
                continue
        return events

    async def collect_usage_events(self, since_ts: float | None = None) -> list[UsageEvent]:
        return await asyncio.to_thread(self._collect_usage_sync, since_ts)

    def available_quota_sources(self) -> list[QuotaSourceOption]:
        return [
            QuotaSourceOption(id="auto", label="自动检测 (usage CLI)", description="若本机安装了 usage CLI 则自动读取"),
            QuotaSourceOption(id="custom_command", label="自定义脚本命令", description="执行返回 JSON 的本地命令"),
            QuotaSourceOption(id="none", label="不查额度", description="仅监控运行状态与 Token 用量"),
        ]

    async def probe_quota(self, config: AppConfig) -> QuotaSnapshot:
        qcfg = config.antigravity_quota
        now = time.time()
        sources = self.available_quota_sources()

        if qcfg.mode == "none":
            return QuotaSnapshot(
                provider_id=self.id,
                source_id="none",
                source_label="已关闭额度查询",
                available_sources=sources,
                updated_at=now,
            )

        cmd = ""
        source_label = "自动检测"
        if qcfg.mode == "custom_command" and qcfg.custom_command.strip():
            cmd = qcfg.custom_command.strip()
            source_label = "自定义命令"
        elif qcfg.mode == "auto":
            if shutil.which("usage"):
                cmd = "usage status --json"
                source_label = "usage CLI"

        if cmd:
            try:
                data = await run_quota_json_command(cmd)
                if isinstance(data, dict):
                    buckets = _parse_external_quota_json(data, "antigravity")
                    if buckets:
                        return QuotaSnapshot(
                            provider_id=self.id,
                            source_id=qcfg.mode,
                            source_label=source_label,
                            buckets=buckets,
                            available_sources=sources,
                            updated_at=now,
                        )
            except Exception as exc:
                return QuotaSnapshot(
                    provider_id=self.id,
                    source_id=qcfg.mode,
                    source_label=source_label,
                    available_sources=sources,
                    error=str(exc),
                    updated_at=now,
                )

        return QuotaSnapshot(
            provider_id=self.id,
            source_id="auto",
            source_label="待配置外部额度源",
            buckets=[],
            available_sources=sources,
            updated_at=now,
        )


def _parse_external_quota_json(data: dict[str, Any], key: str) -> list[QuotaBucket]:
    target = data.get(key) if isinstance(data.get(key), dict) else data
    buckets: list[QuotaBucket] = []
    if isinstance(target.get("buckets"), list):
        for idx, b in enumerate(target["buckets"]):
            if not isinstance(b, dict):
                continue
            rem = b.get("remaining_percent")
            used = b.get("used_percent")
            if rem is None and used is not None:
                rem = round(max(0.0, 100.0 - float(used)), 1)
            buckets.append(
                QuotaBucket(
                    id=str(b.get("id") or f"b{idx}"),
                    label=str(b.get("label") or "配额"),
                    used_percent=float(used) if used is not None else None,
                    remaining_percent=float(rem) if rem is not None else None,
                    reset_at=float(b["reset_at"]) if b.get("reset_at") else None,
                    balance_text=str(b["balance_text"]) if b.get("balance_text") else None,
                    is_warning=bool(rem is not None and float(rem) <= 20.0),
                )
            )
    elif "percent_remaining" in target or "remaining_percent" in target:
        rem = float(target.get("remaining_percent", target.get("percent_remaining", 0)))
        buckets.append(
            QuotaBucket(
                id="primary",
                label="当前窗口额度",
                remaining_percent=round(rem, 1),
                used_percent=round(max(0.0, 100.0 - rem), 1),
                is_warning=rem <= 20.0,
            )
        )
    return buckets

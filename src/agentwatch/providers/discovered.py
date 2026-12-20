from __future__ import annotations

import asyncio
import json
import os
import time
from pathlib import Path
from typing import Any

from agentwatch.core.interfaces import BaseProvider
from agentwatch.core.models import (
    ActivitySnapshot,
    AppConfig,
    ProviderStatus,
    QuotaSnapshot,
    QuotaSourceOption,
    TaskInfo,
    UsageEvent,
)
from ._utils import is_process_running, parse_iso_timestamp, project_name_from_path


class GenericLocalProvider(BaseProvider):
    """Lightweight extensible provider for auto-discovered local AI tools (Claude Code, Cursor, Copilot, OpenCode, etc.)."""

    def __init__(
        self,
        provider_id: str,
        display_name: str,
        color: str,
        watch_dirs: list[Path],
        process_keywords: list[str],
        claude_projects_dir: Path | None = None,
    ) -> None:
        self.id = provider_id
        self.display_name = display_name
        self.color = color
        self.watch_dirs = watch_dirs
        self.process_keywords = process_keywords
        self.claude_projects_dir = claude_projects_dir
        self._file_cache: dict[str, tuple[float, int]] = {}

    def _latest_mtime(self) -> tuple[float, str]:
        best_ts = 0.0
        best_label = ""
        for root in self.watch_dirs:
            if not root.exists():
                continue
            try:
                best_ts = max(best_ts, root.stat().st_mtime)
                # Fast shallow scan (depth <= 2) for recent activity files
                for p in list(root.glob("*"))[:40]:
                    try:
                        st = p.stat()
                        if st.st_mtime > best_ts:
                            best_ts = st.st_mtime
                            best_label = p.name
                    except Exception:
                        continue
            except Exception:
                continue
        return best_ts, best_label

    def _probe_sync(self) -> ActivitySnapshot:
        now = time.time()
        proc_alive = is_process_running(self.process_keywords)
        latest_ts, latest_name = self._latest_mtime()

        # Check Claude Code JSONL transcripts if applicable
        active_tasks: list[TaskInfo] = []
        recent_tasks: list[TaskInfo] = []
        if self.claude_projects_dir and self.claude_projects_dir.exists():
            jfiles = sorted(
                self.claude_projects_dir.rglob("*.jsonl"),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )[:5]
            for jf in jfiles:
                mt = jf.stat().st_mtime
                latest_ts = max(latest_ts, mt)
                is_run = (now - mt) <= 45.0 and proc_alive
                proj = jf.parent.name
                task = TaskInfo(
                    session_id=jf.stem,
                    project_name=proj,
                    title=proj,
                    status=ProviderStatus.RUNNING if is_run else ProviderStatus.IDLE,
                    last_active_at=mt,
                )
                if is_run:
                    active_tasks.append(task)
                else:
                    recent_tasks.append(task)
        else:
            is_run = proc_alive and latest_ts > 0 and (now - latest_ts) <= 45.0
            if is_run:
                active_tasks.append(
                    TaskInfo(
                        session_id=f"{self.id}-active",
                        project_name=self.display_name,
                        title=latest_name or f"{self.display_name} 活跃中",
                        status=ProviderStatus.RUNNING,
                        last_active_at=latest_ts,
                    )
                )
            elif latest_ts > 0:
                recent_tasks.append(
                    TaskInfo(
                        session_id=f"{self.id}-recent",
                        project_name=self.display_name,
                        title=f"{self.display_name} 本地目录",
                        status=ProviderStatus.IDLE,
                        last_active_at=latest_ts,
                    )
                )

        if active_tasks:
            status = ProviderStatus.RUNNING
        elif proc_alive or latest_ts > 0:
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
            live_tps=0.0,
            last_active_at=latest_ts,
            source="local-detected",
            updated_at=now,
        )

    async def probe_activity(self) -> ActivitySnapshot:
        return await asyncio.to_thread(self._probe_sync)

    def _collect_claude_usage_sync(self) -> list[UsageEvent]:
        if not self.claude_projects_dir or not self.claude_projects_dir.exists():
            return []
        events: list[UsageEvent] = []
        for jf in self.claude_projects_dir.rglob("*.jsonl"):
            try:
                st = jf.stat()
                key = str(jf)
                if self._file_cache.get(key) == (st.st_mtime, st.st_size):
                    continue
                proj = project_name_from_path(jf.parent.name)
                with open(jf, "r", encoding="utf-8", errors="ignore") as f:
                    for idx, line in enumerate(f):
                        try:
                            obj = json.loads(line)
                        except Exception:
                            continue
                        ts = parse_iso_timestamp(obj.get("timestamp")) or st.st_mtime
                        msg = obj.get("message")
                        if obj.get("type") == "user":
                            events.append(
                                UsageEvent(
                                    event_id=f"claude:{jf.stem}:u:{idx}",
                                    provider_id=self.id,
                                    session_id=jf.stem,
                                    project_name=proj,
                                    model="claude-sonnet",
                                    timestamp=ts,
                                    message_count=1,
                                )
                            )
                        elif isinstance(msg, dict) and isinstance(msg.get("usage"), dict):
                            u = msg["usage"]
                            in_tok = int(u.get("input_tokens") or 0)
                            out_tok = int(u.get("output_tokens") or 0)
                            cr = int(u.get("cache_read_input_tokens") or 0)
                            cw = int(u.get("cache_creation_input_tokens") or 0)
                            tot = in_tok + out_tok + cr + cw
                            if tot > 0:
                                events.append(
                                    UsageEvent(
                                        event_id=f"claude:{jf.stem}:a:{obj.get('uuid') or idx}",
                                        provider_id=self.id,
                                        session_id=jf.stem,
                                        project_name=proj,
                                        model=str(msg.get("model") or "claude-sonnet"),
                                        timestamp=ts,
                                        input_tokens=in_tok,
                                        output_tokens=out_tok,
                                        cache_read_tokens=cr,
                                        cache_write_tokens=cw,
                                        total_tokens=tot,
                                    )
                                )
                self._file_cache[key] = (st.st_mtime, st.st_size)
            except Exception:
                continue
        return events

    def _collect_copilot_usage_sync(self) -> list[UsageEvent]:
        """Parse GitHub Copilot CLI session JSONL events (read-only, cached)."""
        events: list[UsageEvent] = []
        for root in self.watch_dirs:
            sess_dir = root / "session-state"
            if not sess_dir.exists():
                continue
            for jf in sess_dir.rglob("*.jsonl"):
                try:
                    st = jf.stat()
                    key = str(jf)
                    if self._file_cache.get(key) == (st.st_mtime, st.st_size):
                        continue
                    sid = jf.parent.name if jf.stem == "events" else jf.stem
                    proj = project_name_from_path(jf.parent.name) or "Copilot"
                    with open(jf, "r", encoding="utf-8", errors="ignore") as f:
                        for idx, line in enumerate(f):
                            try:
                                obj = json.loads(line)
                            except Exception:
                                continue
                            ts = parse_iso_timestamp(obj.get("timestamp")) or st.st_mtime
                            etype = str(obj.get("type") or "")
                            data = obj.get("data") if isinstance(obj.get("data"), dict) else obj
                            if isinstance(data, dict) and data.get("cwd"):
                                proj = project_name_from_path(str(data["cwd"])) or proj
                            if etype in ("user.message", "user"):
                                events.append(
                                    UsageEvent(
                                        event_id=f"copilot:{sid}:u:{idx}",
                                        provider_id=self.id,
                                        session_id=sid,
                                        project_name=proj,
                                        model=str(data.get("model") or "copilot"),
                                        timestamp=ts,
                                        message_count=1,
                                    )
                                )
                            usage = data.get("usage") if isinstance(data, dict) else None
                            if isinstance(usage, dict):
                                in_tok = int(usage.get("inputTokens") or usage.get("input_tokens") or usage.get("prompt_tokens") or 0)
                                out_tok = int(usage.get("outputTokens") or usage.get("output_tokens") or usage.get("completion_tokens") or 0)
                                cr = int(usage.get("cacheReadTokens") or usage.get("cache_read_tokens") or usage.get("cached_tokens") or 0)
                                cw = int(usage.get("cacheWriteTokens") or usage.get("cache_write_tokens") or 0)
                                tot = int(usage.get("totalTokens") or usage.get("total_tokens") or (in_tok + out_tok + cr + cw))
                                if tot > 0:
                                    events.append(
                                        UsageEvent(
                                            event_id=f"copilot:{sid}:a:{obj.get('id') or idx}",
                                            provider_id=self.id,
                                            session_id=sid,
                                            project_name=proj,
                                            model=str(data.get("model") or "copilot"),
                                            timestamp=ts,
                                            input_tokens=in_tok,
                                            output_tokens=out_tok,
                                            cache_read_tokens=cr,
                                            cache_write_tokens=cw,
                                            total_tokens=tot,
                                        )
                                    )
                    self._file_cache[key] = (st.st_mtime, st.st_size)
                except Exception:
                    continue
        return events

    def _collect_gemini_cli_usage_sync(self) -> list[UsageEvent]:
        """Parse Gemini CLI chat session JSON logs (~/.gemini/tmp/*/chats/session-*.json)."""
        events: list[UsageEvent] = []
        for root in self.watch_dirs:
            if not root.exists():
                continue
            for jf in root.rglob("session-*.json"):
                try:
                    st = jf.stat()
                    key = str(jf)
                    if self._file_cache.get(key) == (st.st_mtime, st.st_size):
                        continue
                    data = json.loads(jf.read_text(encoding="utf-8", errors="ignore"))
                    if not isinstance(data, dict):
                        continue
                    sid = str(data.get("sessionId") or jf.stem)
                    proj = str(data.get("projectHash") or jf.parent.parent.name or "Gemini CLI")[:24]
                    for idx, m in enumerate(data.get("messages") or []):
                        if not isinstance(m, dict):
                            continue
                        ts = parse_iso_timestamp(m.get("timestamp")) or st.st_mtime
                        mtype = str(m.get("type") or m.get("role") or "")
                        model = str(m.get("model") or "gemini-2.5-pro")
                        if mtype == "user":
                            events.append(
                                UsageEvent(
                                    event_id=f"gcli:{sid}:u:{idx}",
                                    provider_id=self.id,
                                    session_id=sid,
                                    project_name=proj,
                                    model=model,
                                    timestamp=ts,
                                    message_count=1,
                                )
                            )
                        toks = m.get("tokens")
                        if isinstance(toks, dict):
                            in_tok = int(toks.get("input") or 0)
                            out_tok = int(toks.get("output") or 0)
                            cr = int(toks.get("cached") or 0)
                            reason = int(toks.get("thoughts") or 0)
                            tot = int(toks.get("total") or (in_tok + out_tok + cr + reason))
                            if tot > 0:
                                events.append(
                                    UsageEvent(
                                        event_id=f"gcli:{sid}:a:{m.get('id') or idx}",
                                        provider_id=self.id,
                                        session_id=sid,
                                        project_name=proj,
                                        model=model,
                                        timestamp=ts,
                                        input_tokens=max(0, in_tok - cr) if in_tok >= cr else in_tok,
                                        output_tokens=out_tok + reason,
                                        reasoning_tokens=reason,
                                        cache_read_tokens=cr,
                                        total_tokens=tot,
                                    )
                                )
                    self._file_cache[key] = (st.st_mtime, st.st_size)
                except Exception:
                    continue
        return events

    def _collect_cursor_usage_sync(self) -> list[UsageEvent]:
        """Parse Cursor agent transcript JSONL logs (~/.cursor/projects/*/agent-transcripts/*.jsonl)."""
        events: list[UsageEvent] = []
        for root in self.watch_dirs:
            proj_root = root / "projects"
            if not proj_root.exists():
                continue
            for jf in proj_root.rglob("*.jsonl"):
                try:
                    st = jf.stat()
                    key = str(jf)
                    if self._file_cache.get(key) == (st.st_mtime, st.st_size):
                        continue
                    sid = jf.stem
                    proj = project_name_from_path(jf.parent.parent.name) or "Cursor"
                    with open(jf, "r", encoding="utf-8", errors="ignore") as f:
                        for idx, line in enumerate(f):
                            try:
                                obj = json.loads(line)
                            except Exception:
                                continue
                            ts = parse_iso_timestamp(obj.get("timestamp")) or st.st_mtime
                            role = str(obj.get("role") or obj.get("type") or "")
                            if role == "user":
                                events.append(
                                    UsageEvent(
                                        event_id=f"cursor:{sid}:u:{idx}",
                                        provider_id=self.id,
                                        session_id=sid,
                                        project_name=proj,
                                        model=str(obj.get("model") or "cursor-agent"),
                                        timestamp=ts,
                                        message_count=1,
                                    )
                                )
                            u = obj.get("usage") or (obj.get("message") or {}).get("usage")
                            if isinstance(u, dict):
                                in_tok = int(u.get("input_tokens") or u.get("prompt_tokens") or 0)
                                out_tok = int(u.get("output_tokens") or u.get("completion_tokens") or 0)
                                cr = int(u.get("cache_read_input_tokens") or u.get("cached_tokens") or 0)
                                cw = int(u.get("cache_creation_input_tokens") or 0)
                                tot = int(u.get("total_tokens") or (in_tok + out_tok + cr + cw))
                                if tot > 0:
                                    events.append(
                                        UsageEvent(
                                            event_id=f"cursor:{sid}:a:{obj.get('id') or idx}",
                                            provider_id=self.id,
                                            session_id=sid,
                                            project_name=proj,
                                            model=str(obj.get("model") or (obj.get("message") or {}).get("model") or "cursor-agent"),
                                            timestamp=ts,
                                            input_tokens=in_tok,
                                            output_tokens=out_tok,
                                            cache_read_tokens=cr,
                                            cache_write_tokens=cw,
                                            total_tokens=tot,
                                        )
                                    )
                    self._file_cache[key] = (st.st_mtime, st.st_size)
                except Exception:
                    continue
        return events

    async def collect_usage_events(self, since_ts: float | None = None) -> list[UsageEvent]:
        if self.claude_projects_dir:
            return await asyncio.to_thread(self._collect_claude_usage_sync)
        if self.id == "copilot":
            return await asyncio.to_thread(self._collect_copilot_usage_sync)
        if self.id == "gemini_cli":
            return await asyncio.to_thread(self._collect_gemini_cli_usage_sync)
        if self.id == "cursor":
            return await asyncio.to_thread(self._collect_cursor_usage_sync)
        return []

    def available_quota_sources(self) -> list[QuotaSourceOption]:
        return [QuotaSourceOption(id="none", label="仅监控运行态")]

    async def probe_quota(self, config: AppConfig) -> QuotaSnapshot:
        return QuotaSnapshot(
            provider_id=self.id,
            source_id="none",
            source_label="仅监控运行态",
            available_sources=self.available_quota_sources(),
            updated_at=time.time(),
        )

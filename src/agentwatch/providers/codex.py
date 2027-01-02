from __future__ import annotations

import asyncio
import json
import os
import sqlite3
import time
from pathlib import Path
from typing import Any

from agentwatch.core.interfaces import BaseProvider
from agentwatch.core.models import (
    ActivitySnapshot,
    AppConfig,
    FileCursor,
    ProviderStatus,
    QuotaBucket,
    QuotaSnapshot,
    QuotaSourceOption,
    TaskInfo,
    UsageEvent,
)
from ._utils import (
    format_reset_countdown,
    is_process_running,
    parse_iso_timestamp,
    project_name_from_path,
    run_quota_json_command,
)


class CodexProvider(BaseProvider):
    """Read-only local provider for OpenAI Codex Desktop & CLI."""

    id = "codex"
    display_name = "Codex"
    color = "#5fc4b8"

    def __init__(self, base_dir: Path | None = None) -> None:
        home = Path(os.environ.get("USERPROFILE") or Path.home())
        self.base_dir = base_dir or (home / ".codex")
        self.db_path = self.base_dir / "sqlite" / "codex.db"
        self.sessions_dir = self.base_dir / "sessions"
        self._file_cache: dict[str, tuple[float, int]] = {}
        self._cursors: dict[str, FileCursor] = {}
        self._known_rollouts: list[Path] = []
        self._last_discovery_ts: float = 0.0
        self._latest_rate_limits: dict[str, Any] | None = None
        self._latest_rate_limits_ts: float = 0.0
        self._hook_override: dict[str, Any] | None = None

    def reset_cache(self) -> None:
        self._file_cache.clear()
        self._cursors.clear()
        self._known_rollouts.clear()
        self._last_discovery_ts = 0.0

    def handle_hook(self, payload: dict[str, Any]) -> None:
        self._hook_override = {"payload": payload, "ts": time.time()}

    def _read_codex_db(self) -> tuple[dict[str, float], dict[str, dict[str, Any]]]:
        active_turns: dict[str, float] = {}
        catalog: dict[str, dict[str, Any]] = {}
        if not self.db_path.exists():
            return active_turns, catalog
        try:
            con = sqlite3.connect(f"file:{self.db_path}?mode=ro", uri=True, timeout=2.0)
            con.row_factory = sqlite3.Row
            try:
                for r in con.execute("SELECT thread_id, observed_at_ms FROM active_chat_turns"):
                    tid = str(r["thread_id"])
                    obs = float(r["observed_at_ms"] or 0) / 1000.0
                    active_turns[tid] = max(active_turns.get(tid, 0.0), obs)
            except Exception:
                pass
            try:
                for r in con.execute(
                    """
                    SELECT thread_id, display_title, cwd, source_updated_at
                    FROM local_thread_catalog
                    ORDER BY source_updated_at DESC
                    LIMIT 300
                    """
                ):
                    tid = str(r["thread_id"])
                    cwd = str(r["cwd"] or "")
                    catalog[tid] = {
                        "title": str(r["display_title"] or "").strip(),
                        "cwd": cwd,
                        "project_name": project_name_from_path(cwd) or str(r["display_title"] or "Codex"),
                        "updated_at": parse_iso_timestamp(r["source_updated_at"]),
                    }
            except Exception:
                pass
            finally:
                con.close()
        except Exception:
            pass
        return active_turns, catalog

    def _inspect_rollout_tail(self, path: Path, now: float) -> dict[str, Any]:
        info: dict[str, Any] = {
            "session_id": path.stem,
            "cwd": "",
            "model": "",
            "running": False,
            "waiting": False,
            "waiting_reason": None,
            "tps": 0.0,
            "ttft_ms": 0,
            "subagent_count": 0,
            "mtime": 0.0,
            "rate_limits": None,
        }
        try:
            st = path.stat()
            info["mtime"] = st.st_mtime
            # Extract session_id from rollout filename (rollout-YYYY-...-<uuid>)
            parts = path.stem.split("-")
            if len(parts) >= 6:
                info["session_id"] = "-".join(parts[-5:])

            # Read head for session_meta / cwd if small or first 8KB
            with open(path, "rb") as f:
                head = f.read(16384).decode("utf-8", errors="ignore").splitlines()
                for line in head[:30]:
                    try:
                        obj = json.loads(line)
                    except Exception:
                        continue
                    p = obj.get("payload")
                    if isinstance(p, dict):
                        if p.get("cwd"):
                            info["cwd"] = str(p["cwd"])
                        if p.get("id") and obj.get("type") == "session_meta":
                            info["session_id"] = str(p["id"])
                        if p.get("model"):
                            info["model"] = str(p["model"])

                # Read tail 96KB for active turn state, TPS, and latest rate_limits
                tail_size = 98304
                offset = max(0, st.st_size - tail_size)
                drop_first = False
                if offset > 0:
                    f.seek(offset - 1)
                    drop_first = f.read(1) != b"\n"
                f.seek(offset)
                tail_lines = f.read().decode("utf-8", errors="ignore").splitlines()
                if drop_first and tail_lines:
                    tail_lines = tail_lines[1:]

            last_started_ord = -1
            last_finished_ord = -1
            last_waiting_ord = -1
            waiting_reason: str | None = None
            last_resumed_ord = -1
            last_output_tokens = 0
            last_duration_ms = 0
            last_ttft_ms = 0
            subagent_calls = 0

            _WAIT_EVENT_MAP = {
                "exec_approval_request": "等待批准命令",
                "apply_patch_approval_request": "等待批准文件修改",
                "request_approval": "等待用户审批",
                "approval_requested": "等待用户审批",
                "waiting_for_approval": "等待用户审批",
                "ask_user_question": "等待用户回答",
                "request_user_input": "等待用户输入",
                "elicitation_request": "等待用户确认",
                "input_required": "等待用户输入",
                "user_input_required": "等待用户输入",
            }
            _RESUME_EVENTS = {
                "exec_command_begin",
                "exec_command_end",
                "patch_apply_begin",
                "patch_apply_end",
                "approval_granted",
                "approval_denied",
                "user_input_received",
                "task_complete",
                "turn_complete",
                "turn_aborted",
            }

            for idx, line in enumerate(tail_lines):
                try:
                    obj = json.loads(line)
                except Exception:
                    continue
                t = obj.get("type")
                p = obj.get("payload")
                ordinal = int(obj.get("ordinal") or idx)
                if not isinstance(p, dict):
                    continue
                if t == "turn_context":
                    if p.get("cwd"):
                        info["cwd"] = str(p["cwd"])
                    if p.get("model"):
                        info["model"] = str(p["model"])
                    last_started_ord = max(last_started_ord, ordinal)
                elif t in _WAIT_EVENT_MAP:
                    last_waiting_ord = max(last_waiting_ord, ordinal)
                    waiting_reason = _WAIT_EVENT_MAP[t]
                elif t == "event_msg":
                    pt = str(p.get("type") or "")
                    if pt in _WAIT_EVENT_MAP:
                        last_waiting_ord = max(last_waiting_ord, ordinal)
                        waiting_reason = _WAIT_EVENT_MAP[pt]
                    elif pt in ("task_started", "turn_started"):
                        last_started_ord = max(last_started_ord, ordinal)
                    elif pt in ("task_complete", "turn_complete", "turn_aborted"):
                        last_finished_ord = max(last_finished_ord, ordinal)
                        last_resumed_ord = max(last_resumed_ord, ordinal)
                        last_duration_ms = int(p.get("duration_ms") or 0)
                        last_ttft_ms = int(p.get("time_to_first_token_ms") or 0)
                    elif pt in _RESUME_EVENTS:
                        last_resumed_ord = max(last_resumed_ord, ordinal)
                    elif pt in ("subagent_started", "agent_spawned"):
                        subagent_calls += 1
                    elif pt == "token_count":
                        if isinstance(p.get("rate_limits"), dict):
                            info["rate_limits"] = p["rate_limits"]
                        u = (p.get("info") or {}).get("last_token_usage")
                        if isinstance(u, dict):
                            last_output_tokens = int(u.get("output_tokens") or 0)
                elif t == "response_item":
                    if p.get("type") == "function_call" and p.get("name") in ("ask_user_question", "request_user_input"):
                        last_waiting_ord = max(last_waiting_ord, ordinal)
                        waiting_reason = "等待用户回答"
                    elif p.get("type") in ("function_call_output", "message"):
                        last_resumed_ord = max(last_resumed_ord, ordinal)
                elif t == "token_usage_record":
                    if p.get("model"):
                        info["model"] = str(p["model"])
                    u = p.get("usage")
                    if isinstance(u, dict):
                        last_output_tokens = int(u.get("output_tokens") or 0)

            age = now - st.st_mtime
            info["ttft_ms"] = last_ttft_ms if last_ttft_ms > 0 else 0
            info["subagent_count"] = subagent_calls if age <= 180.0 else 0
            is_waiting = last_waiting_ord >= 0 and last_waiting_ord > last_resumed_ord and last_waiting_ord > last_finished_ord and age <= 3600.0
            if is_waiting:
                info["waiting"] = True
                info["waiting_reason"] = waiting_reason or "等待用户确认"
            elif last_started_ord > last_finished_ord and age <= 75.0:
                info["running"] = True

            if age <= 180.0 and last_output_tokens > 0:
                gen_ms = max(800, last_duration_ms - last_ttft_ms) if last_duration_ms > 0 else int(max(2.0, min(60.0, age)) * 1000)
                info["tps"] = min(350.0, round(last_output_tokens / (gen_ms / 1000.0), 1))
        except Exception:
            pass
        return info

    def _probe_activity_sync(self) -> ActivitySnapshot:
        now = time.time()
        active_turns, catalog = self._read_codex_db()
        proc_alive = is_process_running(["codex"])

        rollouts: list[Path] = []
        if self.sessions_dir.exists():
            rollouts = sorted(
                self.sessions_dir.rglob("rollout-*.jsonl"),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )[:8]

        active_tasks: list[TaskInfo] = []
        recent_tasks: list[TaskInfo] = []
        seen_ids: set[str] = set()
        total_tps = 0.0
        latest_ts = 0.0
        latest_ttft_ms = 0
        total_subagents = 0

        # Check active_chat_turns from SQLite first
        for tid, obs_ts in active_turns.items():
            if (now - obs_ts) > 120.0 and not proc_alive:
                continue
            cat = catalog.get(tid, {})
            seen_ids.add(tid)
            latest_ts = max(latest_ts, obs_ts)
            active_tasks.append(
                TaskInfo(
                    session_id=tid,
                    project_name=cat.get("project_name") or "Codex",
                    project_path=cat.get("cwd") or "",
                    title=cat.get("title") or cat.get("project_name") or "Codex 活跃任务",
                    status=ProviderStatus.RUNNING,
                    last_active_at=obs_ts,
                )
            )

        # Inspect latest rollout files for running state, TPS, and rate_limits
        for rpath in rollouts:
            tail = self._inspect_rollout_tail(rpath, now)
            sid = tail["session_id"]
            mtime = tail["mtime"]
            latest_ts = max(latest_ts, mtime)

            if tail["rate_limits"] and mtime >= self._latest_rate_limits_ts:
                self._latest_rate_limits = tail["rate_limits"]
                self._latest_rate_limits_ts = mtime

            cat = catalog.get(sid, {})
            proj_path = tail["cwd"] or cat.get("cwd") or ""
            proj_name = project_name_from_path(proj_path) or cat.get("project_name") or "Codex"
            title = cat.get("title") or proj_name

            if tail.get("ttft_ms") and latest_ttft_ms == 0:
                latest_ttft_ms = int(tail["ttft_ms"])
            total_subagents += int(tail.get("subagent_count") or 0)

            if sid in seen_ids:
                for t in active_tasks:
                    if t.session_id == sid:
                        if tail.get("waiting"):
                            t.status = ProviderStatus.WAITING
                            t.waiting_reason = tail.get("waiting_reason")
                            t.tps = 0.0
                        else:
                            t.tps = tail["tps"]
                            total_tps += tail["tps"]
                        t.model = tail["model"]
                        t.ttft_ms = int(tail.get("ttft_ms") or 0)
                        t.subagent_count = int(tail.get("subagent_count") or 0)
                continue

            is_waiting = bool(tail.get("waiting")) and (proc_alive or (now - mtime) <= 300.0)
            is_running = (not is_waiting) and tail["running"] and (proc_alive or (now - mtime) <= 45.0)
            task_status = (
                ProviderStatus.WAITING
                if is_waiting
                else (ProviderStatus.RUNNING if is_running else ProviderStatus.IDLE)
            )
            task = TaskInfo(
                session_id=sid,
                project_name=proj_name,
                project_path=proj_path,
                title=title,
                status=task_status,
                waiting_reason=tail.get("waiting_reason") if is_waiting else None,
                model=tail["model"],
                tps=tail["tps"] if is_running else 0.0,
                ttft_ms=int(tail.get("ttft_ms") or 0),
                subagent_count=int(tail.get("subagent_count") or 0),
                last_active_at=mtime,
            )
            if is_waiting or is_running:
                active_tasks.append(task)
                if is_running:
                    total_tps += tail["tps"]
            elif len(recent_tasks) < 5:
                recent_tasks.append(task)
            seen_ids.add(sid)

        waiting_tasks = [t for t in active_tasks if t.status == ProviderStatus.WAITING]
        running_tasks = [t for t in active_tasks if t.status == ProviderStatus.RUNNING]
        waiting_reason_top = waiting_tasks[0].waiting_reason if waiting_tasks else None
        if waiting_tasks and not running_tasks:
            status = ProviderStatus.WAITING
        elif active_tasks:
            status = ProviderStatus.RUNNING
        elif rollouts or catalog or proc_alive:
            status = ProviderStatus.IDLE
        else:
            status = ProviderStatus.OFFLINE

        return ActivitySnapshot(
            provider_id=self.id,
            display_name=self.display_name,
            color=self.color,
            status=status,
            waiting_reason=waiting_reason_top,
            active_tasks=active_tasks,
            recent_tasks=recent_tasks,
            live_tps=round(total_tps, 1),
            burn_rate_per_min=round(total_tps * 60.0, 1),
            last_active_at=latest_ts,
            ttft_ms=latest_ttft_ms,
            subagent_count=total_subagents,
            source="codex.db + rollout.jsonl",
            updated_at=now,
        )

    async def probe_activity(self) -> ActivitySnapshot:
        return await asyncio.to_thread(self._probe_activity_sync)

    def _discover_rollouts(self, active_only: bool = False) -> list[Path]:
        if not self.sessions_dir.exists():
            return []
        now = time.time()
        if not active_only or not self._known_rollouts or (now - self._last_discovery_ts) >= 300.0:
            found = list(self.sessions_dir.rglob("rollout-*.jsonl"))
            self._known_rollouts = found
            self._last_discovery_ts = now
            if not active_only:
                return found

        # On fast active_only ticks: check today's & yesterday's date folders plus recent known files
        candidates: dict[str, Path] = {}
        from datetime import datetime, timedelta
        today = datetime.now().date()
        for day_delta in (0, 1):
            d = today - timedelta(days=day_delta)
            day_dir = self.sessions_dir / f"{d.year:04d}" / f"{d.month:02d}" / f"{d.day:02d}"
            if day_dir.exists():
                for p in day_dir.glob("rollout-*.jsonl"):
                    candidates[str(p)] = p
        # Also include top 10 recently modified known rollouts (handles custom flat test folders)
        for p in self._known_rollouts:
            if p.exists():
                try:
                    if (now - p.stat().st_mtime) <= 3600.0:
                        candidates[str(p)] = p
                except OSError:
                    pass
        return list(candidates.values()) if candidates else list(self._known_rollouts)

    def _collect_usage_incremental_sync(
        self,
        cursors: dict[str, FileCursor] | None = None,
        since_ts: float | None = None,
        active_only: bool = False,
    ) -> tuple[list[UsageEvent], list[FileCursor]]:
        if not self.sessions_dir.exists():
            return [], []
        _, catalog = self._read_codex_db()
        cursor_store = cursors if cursors is not None else self._cursors
        events: list[UsageEvent] = []
        updated_cursors: list[FileCursor] = []
        now_ts = time.time()

        for rpath in self._discover_rollouts(active_only=active_only):
            try:
                if not rpath.exists():
                    continue
                st = rpath.stat()
                if since_ts is not None and st.st_mtime < since_ts:
                    continue
                key = str(rpath)
                cur = cursor_store.get(key)

                # Fast skip when size & mtime are unchanged and offset already reached EOF
                if cur is not None and cur.offset == st.st_size and cur.file_size == st.st_size and cur.modified_at == st.st_mtime:
                    continue

                # Handle file truncation or rotation cleanly by resetting cursor to byte 0
                if cur is None or st.st_size < cur.offset:
                    default_sid = rpath.stem
                    parts = default_sid.split("-")
                    if len(parts) >= 6:
                        default_sid = "-".join(parts[-5:])
                    cur = FileCursor(
                        path=key,
                        provider_id=self.id,
                        offset=0,
                        file_size=0,
                        modified_at=0.0,
                        session_id=default_sid,
                        last_model="gpt-6.2-sol",
                        last_cwd=catalog.get(default_sid, {}).get("cwd", ""),
                    )

                with open(rpath, "rb") as f:
                    f.seek(cur.offset)
                    chunk = f.read()

                if not chunk:
                    if cur.modified_at != st.st_mtime or cur.file_size != st.st_size:
                        cur.file_size = st.st_size
                        cur.modified_at = st.st_mtime
                        cur.updated_at = now_ts
                        cursor_store[key] = cur
                        updated_cursors.append(cur)
                    continue

                # Protect against reading a partially written trailing JSONL line
                consumed_bytes = len(chunk)
                if not chunk.endswith(b"\n"):
                    last_nl = chunk.rfind(b"\n")
                    tail_slice = chunk[last_nl + 1 :] if last_nl >= 0 else chunk
                    tail_valid = False
                    if tail_slice.strip():
                        try:
                            json.loads(tail_slice.decode("utf-8"))
                            tail_valid = True
                        except Exception:
                            tail_valid = False
                    if not tail_valid:
                        if last_nl < 0:
                            # Entire newly appended chunk is still an incomplete line; wait for next poll
                            continue
                        chunk = chunk[: last_nl + 1]
                        consumed_bytes = last_nl + 1

                sid = cur.session_id
                cwd = cur.last_cwd or catalog.get(sid, {}).get("cwd", "")
                proj_name = project_name_from_path(cwd) or catalog.get(sid, {}).get("project_name", "")
                current_model = cur.last_model or "gpt-6.2-sol"
                has_tur = cur.has_tur
                line_idx = cur.line_count
                prev_total_in = cur.last_total_in
                prev_total_cached = cur.last_total_cached
                prev_total_cwrite = cur.last_total_cwrite
                prev_total_out = cur.last_total_out
                prev_total_reason = cur.last_total_reason

                tur_events: list[UsageEvent] = []
                tc_events: list[UsageEvent] = []

                for raw_line in chunk.decode("utf-8", errors="ignore").splitlines():
                    idx = line_idx
                    line_idx += 1
                    line = raw_line.strip()
                    if not line:
                        continue
                    try:
                        obj = json.loads(line)
                    except Exception:
                        continue
                    t = obj.get("type")
                    p = obj.get("payload")
                    ts = parse_iso_timestamp(obj.get("timestamp")) or st.st_mtime
                    ordinal = obj.get("ordinal", idx)
                    if not isinstance(p, dict):
                        continue

                    if t == "session_meta":
                        if p.get("id"):
                            sid = str(p["id"])
                        if p.get("cwd"):
                            cwd = str(p["cwd"])
                            proj_name = project_name_from_path(cwd) or proj_name
                    elif t == "turn_context":
                        if p.get("model"):
                            current_model = str(p["model"])
                        if p.get("cwd"):
                            cwd = str(p["cwd"])
                            proj_name = project_name_from_path(cwd) or proj_name
                    elif t == "response_item" and p.get("type") == "message" and p.get("role") == "user":
                        events.append(
                            UsageEvent(
                                event_id=f"codex:{sid}:u:{ordinal}",
                                provider_id=self.id,
                                session_id=sid,
                                project_name=proj_name,
                                model=current_model,
                                timestamp=ts,
                                message_count=1,
                            )
                        )
                    elif t == "token_usage_record":
                        has_tur = True
                        model = str(p.get("model") or current_model)
                        current_model = model
                        u = p.get("usage")
                        if isinstance(u, dict):
                            raw_in = int(u.get("input_tokens") or 0)
                            cached_in = int(u.get("cached_input_tokens") or 0)
                            cwrite_in = int(u.get("cache_write_input_tokens") or 0)
                            out_tok = int(u.get("output_tokens") or 0)
                            reason_tok = int(u.get("reasoning_output_tokens") or 0)
                            non_cached_in = max(0, raw_in - cached_in - cwrite_in)
                            total_tok = int(u.get("total_tokens") or (raw_in + out_tok))
                            if total_tok > 0:
                                resp_id = p.get("response_id") or ordinal
                                tur_events.append(
                                    UsageEvent(
                                        event_id=f"codex:{sid}:tur:{resp_id}",
                                        provider_id=self.id,
                                        session_id=sid,
                                        project_name=proj_name,
                                        model=model,
                                        timestamp=ts,
                                        input_tokens=non_cached_in,
                                        output_tokens=out_tok,
                                        reasoning_tokens=reason_tok,
                                        cache_read_tokens=cached_in,
                                        cache_write_tokens=cwrite_in,
                                        total_tokens=total_tok,
                                    )
                                )
                    elif t == "event_msg" and p.get("type") == "token_count":
                        if isinstance(p.get("rate_limits"), dict) and ts >= self._latest_rate_limits_ts:
                            self._latest_rate_limits = p["rate_limits"]
                            self._latest_rate_limits_ts = ts
                        tot = (p.get("info") or {}).get("total_token_usage")
                        if isinstance(tot, dict):
                            t_in = int(tot.get("input_tokens") or 0)
                            t_cached = int(tot.get("cached_input_tokens") or 0)
                            t_cwrite = int(tot.get("cache_write_input_tokens") or 0)
                            t_out = int(tot.get("output_tokens") or 0)
                            t_reason = int(tot.get("reasoning_output_tokens") or 0)
                            d_in = max(0, t_in - prev_total_in)
                            d_cached = max(0, t_cached - prev_total_cached)
                            d_cwrite = max(0, t_cwrite - prev_total_cwrite)
                            d_out = max(0, t_out - prev_total_out)
                            d_reason = max(0, t_reason - prev_total_reason)
                            prev_total_in, prev_total_cached, prev_total_cwrite, prev_total_out, prev_total_reason = (
                                t_in, t_cached, t_cwrite, t_out, t_reason
                            )
                            d_total = d_in + d_out
                            if d_total > 0:
                                tc_events.append(
                                    UsageEvent(
                                        event_id=f"codex:{sid}:tc:{ordinal}",
                                        provider_id=self.id,
                                        session_id=sid,
                                        project_name=proj_name,
                                        model=current_model,
                                        timestamp=ts,
                                        input_tokens=max(0, d_in - d_cached - d_cwrite),
                                        output_tokens=d_out,
                                        reasoning_tokens=d_reason,
                                        cache_read_tokens=d_cached,
                                        cache_write_tokens=d_cwrite,
                                        total_tokens=d_total,
                                    )
                                )

                events.extend(tur_events if has_tur else tc_events)
                new_cur = FileCursor(
                    path=key,
                    provider_id=self.id,
                    offset=cur.offset + consumed_bytes,
                    file_size=st.st_size,
                    modified_at=st.st_mtime,
                    session_id=sid,
                    last_model=current_model,
                    last_cwd=cwd,
                    last_total_in=prev_total_in,
                    last_total_cached=prev_total_cached,
                    last_total_cwrite=prev_total_cwrite,
                    last_total_out=prev_total_out,
                    last_total_reason=prev_total_reason,
                    has_tur=has_tur,
                    line_count=line_idx,
                    updated_at=now_ts,
                )
                cursor_store[key] = new_cur
                updated_cursors.append(new_cur)
                self._file_cache[key] = (st.st_mtime, st.st_size)
            except Exception:
                continue
        return events, updated_cursors

    async def collect_usage_with_cursors(
        self,
        cursors: dict[str, FileCursor] | None = None,
        since_ts: float | None = None,
        active_only: bool = False,
    ) -> tuple[list[UsageEvent], list[FileCursor]]:
        return await asyncio.to_thread(
            self._collect_usage_incremental_sync,
            cursors,
            since_ts,
            active_only,
        )

    async def collect_usage_events(self, since_ts: float | None = None) -> list[UsageEvent]:
        events, _ = await self.collect_usage_with_cursors(cursors=None, since_ts=since_ts, active_only=False)
        return events

    def available_quota_sources(self) -> list[QuotaSourceOption]:
        return [
            QuotaSourceOption(id="auto", label="本地日志自动解析（零消耗）", description="直接读取 Codex rollout 中的官方配额快照"),
            QuotaSourceOption(id="custom_command", label="自定义脚本命令", description="执行返回 JSON 的本地命令"),
            QuotaSourceOption(id="none", label="不查额度", description="仅监控运行状态与 Token 用量"),
        ]

    def _find_latest_rate_limits_sync(self) -> tuple[dict[str, Any] | None, float | None]:
        if not self.sessions_dir.exists():
            return self._latest_rate_limits, (self._latest_rate_limits_ts or None)
        rollouts = sorted(
            self.sessions_dir.rglob("rollout-*.jsonl"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )[:5]
        newest_mtime = rollouts[0].stat().st_mtime if rollouts else 0.0
        if self._latest_rate_limits is not None and newest_mtime <= self._latest_rate_limits_ts:
            return self._latest_rate_limits, (self._latest_rate_limits_ts or None)
        for rpath in rollouts:
            tail = self._inspect_rollout_tail(rpath, time.time())
            if tail["rate_limits"] and tail["mtime"] >= self._latest_rate_limits_ts:
                self._latest_rate_limits = tail["rate_limits"]
                self._latest_rate_limits_ts = tail["mtime"]
                return self._latest_rate_limits, (self._latest_rate_limits_ts or None)
        return self._latest_rate_limits, (self._latest_rate_limits_ts or None)

    async def probe_quota(self, config: AppConfig) -> QuotaSnapshot:
        qcfg = config.codex_quota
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

        if qcfg.mode == "custom_command" and qcfg.custom_command.strip():
            try:
                data = await run_quota_json_command(qcfg.custom_command.strip())
                if isinstance(data, dict):
                    from .antigravity import _parse_external_quota_json
                    buckets = _parse_external_quota_json(data, "codex")
                    return QuotaSnapshot(
                        provider_id=self.id,
                        source_id="custom_command",
                        source_label="自定义命令",
                        buckets=buckets,
                        available_sources=sources,
                        observed_at=now,
                        updated_at=now,
                    )
            except Exception as exc:
                return QuotaSnapshot(
                    provider_id=self.id,
                    source_id="custom_command",
                    source_label="自定义命令",
                    available_sources=sources,
                    error=str(exc),
                    updated_at=now,
                )

        rl, observed_at = await asyncio.to_thread(self._find_latest_rate_limits_sync)
        buckets: list[QuotaBucket] = []
        if isinstance(rl, dict):
            def _make_bucket(bid: str, raw: dict[str, Any], default_win: int, default_weekly: bool) -> QuotaBucket:
                used = float(raw["used_percent"])
                rem = round(max(0.0, 100.0 - used), 1)
                resets_at = float(raw["resets_at"]) if raw.get("resets_at") else None
                wmin = int(raw.get("window_minutes") or default_win)
                if default_weekly and wmin >= 1440:
                    wlabel = "7 天周额度"
                elif wmin >= 60:
                    wlabel = f"{wmin // 60} 小时窗口"
                else:
                    wlabel = f"{wmin} 分钟窗口"

                is_expired = bool(resets_at is not None and resets_at <= now)
                if is_expired:
                    stale_msg = "已过重置时间，等待下次调用确认"
                    return QuotaBucket(
                        id=bid,
                        label=wlabel,
                        used_percent=round(used, 1),
                        remaining_percent=None,
                        reset_at=resets_at,
                        window_minutes=wmin,
                        balance_text="等待更新",
                        forecast_text=stale_msg,
                        burn_forecast=stale_msg,
                        is_warning=False,
                        observed_at=observed_at,
                        is_stale=True,
                        stale_reason=stale_msg,
                    )
                cd = format_reset_countdown(resets_at, now)
                return QuotaBucket(
                    id=bid,
                    label=wlabel,
                    used_percent=round(used, 1),
                    remaining_percent=rem,
                    reset_at=resets_at,
                    window_minutes=wmin,
                    forecast_text=cd or None,
                    is_warning=rem <= config.low_quota_alert_percent,
                    observed_at=observed_at,
                    is_stale=False,
                    stale_reason=None,
                )

            primary = rl.get("primary")
            if isinstance(primary, dict) and primary.get("used_percent") is not None:
                buckets.append(_make_bucket("primary", primary, 300, False))

            secondary = rl.get("secondary")
            if isinstance(secondary, dict) and secondary.get("used_percent") is not None:
                buckets.append(_make_bucket("secondary", secondary, 10080, True))

            plan = rl.get("plan_type")
            source_label = f"Codex {str(plan).capitalize()} 本地快照" if plan else "本地日志快照"
            return QuotaSnapshot(
                provider_id=self.id,
                source_id="auto",
                source_label=source_label,
                buckets=buckets,
                available_sources=sources,
                observed_at=observed_at,
                updated_at=now,
            )

        return QuotaSnapshot(
            provider_id=self.id,
            source_id="auto",
            source_label="暂无近期配额记录",
            buckets=[],
            available_sources=sources,
            updated_at=now,
        )

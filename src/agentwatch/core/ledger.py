from __future__ import annotations

import json
import re
import sqlite3
import threading
import time
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from .config import get_project_root
from .models import BudgetConfig, FileCursor, QuotaSnapshot, UsageEvent
from .pricing import PricingEngine, normalize_model_name


def _fmt_eta_minutes(minutes: float) -> str:
    m = max(1, int(round(minutes)))
    if m < 60:
        return f"{m}m"
    if m < 1440:
        h, rem = divmod(m, 60)
        return f"{h}h {rem}m" if rem else f"{h}h"
    d, rem_m = divmod(m, 1440)
    h = rem_m // 60
    return f"{d}d {h}h" if h else f"{d}d"


def _parse_balance_number(text: str | None) -> tuple[float | None, str]:
    if not text:
        return None, ""
    m = re.search(r"([0-9]+(?:\.[0-9]+)?)", text.replace(",", ""))
    if not m:
        return None, ""
    val = float(m.group(1))
    currency = "CNY" if ("¥" in text or "￥" in text or "CNY" in text.upper()) else "USD"
    return val, currency


PROVIDER_META = {
    "antigravity": {"name": "Antigravity", "color": "#7aa2ff"},
    "codex": {"name": "Codex", "color": "#5fc4b8"},
    "dsh": {"name": "DSH", "color": "#a78bfa"},
    "claude_code": {"name": "Claude Code", "color": "#e29578"},
    "copilot": {"name": "GitHub Copilot", "color": "#67b8e3"},
    "cursor": {"name": "Cursor", "color": "#c084fc"},
}


class MetricsLedger:
    """Local SQLite ledger storing idempotent usage events & analytics queries."""

    def __init__(self, db_path: Path | None = None, pricing: PricingEngine | None = None) -> None:
        root = get_project_root()
        data_dir = root / "data"
        data_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = db_path or (data_dir / "metrics.db")
        self.pricing = pricing or PricingEngine()
        self._lock = threading.RLock()
        self._tps_history: list[dict[str, Any]] = []
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(str(self.db_path), timeout=10.0)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA synchronous=NORMAL")
        return con

    def _init_db(self) -> None:
        with self._lock, self._connect() as con:
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS usage_events (
                    event_id TEXT PRIMARY KEY,
                    provider_id TEXT NOT NULL,
                    session_id TEXT NOT NULL,
                    project_name TEXT NOT NULL DEFAULT '',
                    model TEXT NOT NULL DEFAULT 'unknown',
                    model_norm TEXT NOT NULL DEFAULT 'unknown',
                    timestamp REAL NOT NULL,
                    day TEXT NOT NULL,
                    hour INTEGER NOT NULL,
                    input_tokens INTEGER NOT NULL DEFAULT 0,
                    output_tokens INTEGER NOT NULL DEFAULT 0,
                    reasoning_tokens INTEGER NOT NULL DEFAULT 0,
                    cache_read_tokens INTEGER NOT NULL DEFAULT 0,
                    cache_write_tokens INTEGER NOT NULL DEFAULT 0,
                    total_tokens INTEGER NOT NULL DEFAULT 0,
                    cost_usd REAL NOT NULL DEFAULT 0.0,
                    cache_savings_usd REAL NOT NULL DEFAULT 0.0,
                    duration_ms INTEGER NOT NULL DEFAULT 0,
                    message_count INTEGER NOT NULL DEFAULT 0
                )
                """
            )
            con.execute("CREATE INDEX IF NOT EXISTS idx_usage_day ON usage_events(day)")
            con.execute("CREATE INDEX IF NOT EXISTS idx_usage_ts ON usage_events(timestamp)")
            con.execute("CREATE INDEX IF NOT EXISTS idx_usage_provider ON usage_events(provider_id, day)")
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS quota_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    provider_id TEXT NOT NULL,
                    bucket_id TEXT NOT NULL,
                    timestamp REAL NOT NULL,
                    used_percent REAL,
                    remaining_percent REAL,
                    reset_at REAL,
                    balance_value REAL
                )
                """
            )
            con.execute(
                "CREATE INDEX IF NOT EXISTS idx_quota_hist ON quota_history(provider_id, bucket_id, timestamp)"
            )
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS guard_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp REAL NOT NULL,
                    event_type TEXT NOT NULL,
                    level TEXT NOT NULL DEFAULT 'info',
                    title TEXT NOT NULL,
                    detail TEXT NOT NULL DEFAULT ''
                )
                """
            )
            con.execute("CREATE INDEX IF NOT EXISTS idx_guard_events_ts ON guard_events(timestamp DESC)")
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS run_reports (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at REAL NOT NULL,
                    started_at REAL NOT NULL,
                    ended_at REAL NOT NULL,
                    trigger_reason TEXT NOT NULL DEFAULT 'manual',
                    action_mode TEXT NOT NULL DEFAULT 'notify',
                    duration_seconds INTEGER NOT NULL DEFAULT 0,
                    total_tokens INTEGER NOT NULL DEFAULT 0,
                    total_cost REAL NOT NULL DEFAULT 0.0,
                    cache_savings REAL NOT NULL DEFAULT 0.0,
                    cache_hit_rate REAL NOT NULL DEFAULT 0.0,
                    had_stall INTEGER NOT NULL DEFAULT 0,
                    had_cache_drop INTEGER NOT NULL DEFAULT 0,
                    top_project TEXT NOT NULL DEFAULT '',
                    top_model TEXT NOT NULL DEFAULT '',
                    summary_text TEXT NOT NULL DEFAULT '',
                    payload_json TEXT NOT NULL DEFAULT '{}'
                )
                """
            )
            con.execute("CREATE INDEX IF NOT EXISTS idx_run_reports_ts ON run_reports(created_at DESC)")
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS file_cursors (
                    path TEXT PRIMARY KEY,
                    provider_id TEXT NOT NULL DEFAULT 'codex',
                    offset INTEGER NOT NULL DEFAULT 0,
                    file_size INTEGER NOT NULL DEFAULT 0,
                    modified_at REAL NOT NULL DEFAULT 0.0,
                    session_id TEXT NOT NULL DEFAULT '',
                    last_model TEXT NOT NULL DEFAULT 'gpt-6.2-sol',
                    last_cwd TEXT NOT NULL DEFAULT '',
                    last_total_in INTEGER NOT NULL DEFAULT 0,
                    last_total_cached INTEGER NOT NULL DEFAULT 0,
                    last_total_cwrite INTEGER NOT NULL DEFAULT 0,
                    last_total_out INTEGER NOT NULL DEFAULT 0,
                    last_total_reason INTEGER NOT NULL DEFAULT 0,
                    has_tur INTEGER NOT NULL DEFAULT 0,
                    line_count INTEGER NOT NULL DEFAULT 0,
                    updated_at REAL NOT NULL DEFAULT 0.0
                )
                """
            )
            con.execute("CREATE INDEX IF NOT EXISTS idx_file_cursors_provider ON file_cursors(provider_id)")
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS daily_summary (
                    day TEXT NOT NULL,
                    provider_id TEXT NOT NULL,
                    project_name TEXT NOT NULL DEFAULT '',
                    model_norm TEXT NOT NULL DEFAULT 'unknown',
                    input_tokens INTEGER NOT NULL DEFAULT 0,
                    output_tokens INTEGER NOT NULL DEFAULT 0,
                    reasoning_tokens INTEGER NOT NULL DEFAULT 0,
                    cache_read_tokens INTEGER NOT NULL DEFAULT 0,
                    cache_write_tokens INTEGER NOT NULL DEFAULT 0,
                    total_tokens INTEGER NOT NULL DEFAULT 0,
                    cost_usd REAL NOT NULL DEFAULT 0.0,
                    cache_savings_usd REAL NOT NULL DEFAULT 0.0,
                    duration_ms INTEGER NOT NULL DEFAULT 0,
                    message_count INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY (day, provider_id, project_name, model_norm)
                )
                """
            )
            con.execute("CREATE INDEX IF NOT EXISTS idx_daily_summary_day ON daily_summary(day)")
            con.execute("CREATE INDEX IF NOT EXISTS idx_daily_summary_provider ON daily_summary(provider_id, day)")
            # Non-destructive schema migration for ttft_ms on existing databases
            cols = {str(r["name"]) for r in con.execute("PRAGMA table_info(usage_events)").fetchall()}
            if "ttft_ms" not in cols:
                con.execute("ALTER TABLE usage_events ADD COLUMN ttft_ms INTEGER NOT NULL DEFAULT 0")
            # Backfill daily_summary on existing databases once if empty while usage_events has rows
            ds_cnt = int(con.execute("SELECT COUNT(*) AS c FROM daily_summary").fetchone()["c"] or 0)
            if ds_cnt == 0:
                ue_cnt = int(con.execute("SELECT COUNT(*) AS c FROM usage_events").fetchone()["c"] or 0)
                if ue_cnt > 0:
                    self._rebuild_daily_summary_unlocked(con)

    def _rebuild_daily_summary_unlocked(self, con: sqlite3.Connection, days: set[str] | None = None) -> None:
        """Atomically refresh daily_summary for affected days (or entire table if days is None)."""
        if days is None:
            con.execute("DELETE FROM daily_summary")
            con.execute(
                """
                INSERT INTO daily_summary (
                    day, provider_id, project_name, model_norm,
                    input_tokens, output_tokens, reasoning_tokens,
                    cache_read_tokens, cache_write_tokens, total_tokens,
                    cost_usd, cache_savings_usd, duration_ms, message_count
                )
                SELECT
                    day, provider_id, project_name, model_norm,
                    COALESCE(SUM(input_tokens), 0),
                    COALESCE(SUM(output_tokens), 0),
                    COALESCE(SUM(reasoning_tokens), 0),
                    COALESCE(SUM(cache_read_tokens), 0),
                    COALESCE(SUM(cache_write_tokens), 0),
                    COALESCE(SUM(total_tokens), 0),
                    COALESCE(SUM(cost_usd), 0.0),
                    COALESCE(SUM(cache_savings_usd), 0.0),
                    COALESCE(SUM(duration_ms), 0),
                    COALESCE(SUM(message_count), 0)
                FROM usage_events
                GROUP BY day, provider_id, project_name, model_norm
                """
            )
            return
        if not days:
            return
        day_list = sorted(days)
        placeholders = ",".join("?" for _ in day_list)
        con.execute(f"DELETE FROM daily_summary WHERE day IN ({placeholders})", tuple(day_list))
        con.execute(
            f"""
            INSERT INTO daily_summary (
                day, provider_id, project_name, model_norm,
                input_tokens, output_tokens, reasoning_tokens,
                cache_read_tokens, cache_write_tokens, total_tokens,
                cost_usd, cache_savings_usd, duration_ms, message_count
            )
            SELECT
                day, provider_id, project_name, model_norm,
                COALESCE(SUM(input_tokens), 0),
                COALESCE(SUM(output_tokens), 0),
                COALESCE(SUM(reasoning_tokens), 0),
                COALESCE(SUM(cache_read_tokens), 0),
                COALESCE(SUM(cache_write_tokens), 0),
                COALESCE(SUM(total_tokens), 0),
                COALESCE(SUM(cost_usd), 0.0),
                COALESCE(SUM(cache_savings_usd), 0.0),
                COALESCE(SUM(duration_ms), 0),
                COALESCE(SUM(message_count), 0)
            FROM usage_events
            WHERE day IN ({placeholders})
            GROUP BY day, provider_id, project_name, model_norm
            """,
            tuple(day_list),
        )

    def get_file_cursors(self, provider_id: str | None = None) -> dict[str, FileCursor]:
        with self._lock, self._connect() as con:
            if provider_id:
                rows = con.execute("SELECT * FROM file_cursors WHERE provider_id = ?", (provider_id,)).fetchall()
            else:
                rows = con.execute("SELECT * FROM file_cursors").fetchall()
        out: dict[str, FileCursor] = {}
        for r in rows:
            out[str(r["path"])] = FileCursor(
                path=str(r["path"]),
                provider_id=str(r["provider_id"]),
                offset=int(r["offset"]),
                file_size=int(r["file_size"]),
                modified_at=float(r["modified_at"]),
                session_id=str(r["session_id"]),
                last_model=str(r["last_model"]),
                last_cwd=str(r["last_cwd"]),
                last_total_in=int(r["last_total_in"]),
                last_total_cached=int(r["last_total_cached"]),
                last_total_cwrite=int(r["last_total_cwrite"]),
                last_total_out=int(r["last_total_out"]),
                last_total_reason=int(r["last_total_reason"]),
                has_tur=bool(r["has_tur"]),
                line_count=int(r["line_count"]),
                updated_at=float(r["updated_at"]),
            )
        return out

    def get_table_stats(self) -> dict[str, int]:
        """Return lightweight row counts for diagnostics."""
        with self._lock, self._connect() as con:
            return {
                "usage_events": int(con.execute("SELECT COUNT(*) FROM usage_events").fetchone()[0] or 0),
                "daily_summary": int(con.execute("SELECT COUNT(*) FROM daily_summary").fetchone()[0] or 0),
                "file_cursors": int(con.execute("SELECT COUNT(*) FROM file_cursors").fetchone()[0] or 0),
                "quota_history": int(con.execute("SELECT COUNT(*) FROM quota_history").fetchone()[0] or 0),
                "guard_events": int(con.execute("SELECT COUNT(*) FROM guard_events").fetchone()[0] or 0),
                "run_reports": int(con.execute("SELECT COUNT(*) FROM run_reports").fetchone()[0] or 0),
            }

    def ingest_events(self, events: list[UsageEvent]) -> int:
        return self.ingest_events_with_cursors(events, cursors=None)

    def ingest_events_with_cursors(
        self,
        events: list[UsageEvent],
        cursors: list[FileCursor] | None = None,
    ) -> int:
        if not events and not cursors:
            return 0
        rows = []
        affected_days: set[str] = set()
        for ev in events:
            dt = datetime.fromtimestamp(ev.timestamp)
            day = dt.strftime("%Y-%m-%d")
            affected_days.add(day)
            hour = dt.hour
            model_norm = normalize_model_name(ev.model)
            total = ev.total_tokens or (
                ev.input_tokens + ev.output_tokens + ev.cache_read_tokens + ev.cache_write_tokens
            )
            cost = self.pricing.estimate_cost(
                ev.model,
                input_tokens=ev.input_tokens,
                output_tokens=ev.output_tokens,
                cache_read_tokens=ev.cache_read_tokens,
                cache_write_tokens=ev.cache_write_tokens,
            )
            savings = self.pricing.estimate_cache_savings(ev.model, ev.cache_read_tokens)
            rows.append(
                (
                    ev.event_id,
                    ev.provider_id,
                    ev.session_id,
                    ev.project_name or "",
                    ev.model or "unknown",
                    model_norm,
                    ev.timestamp,
                    day,
                    hour,
                    max(0, ev.input_tokens),
                    max(0, ev.output_tokens),
                    max(0, ev.reasoning_tokens),
                    max(0, ev.cache_read_tokens),
                    max(0, ev.cache_write_tokens),
                    max(0, total),
                    cost,
                    savings,
                    max(0, ev.duration_ms),
                    max(0, ev.ttft_ms),
                    max(0, ev.message_count),
                )
            )
        # Track Codex sessions receiving authoritative token_usage_record (tur) rows so any
        # provisional token_count (tc) rows from an earlier poll are atomically replaced.
        codex_tur_sessions: set[str] = {
            ev.session_id
            for ev in events
            if ev.provider_id == "codex" and ":tur:" in ev.event_id
        }
        codex_tc_sessions: set[str] = {
            ev.session_id
            for ev in events
            if ev.provider_id == "codex" and ":tc:" in ev.event_id and ev.session_id not in codex_tur_sessions
        }

        with self._lock, self._connect() as con:
            existing_tur_sessions: set[str] = set()
            if codex_tc_sessions:
                placeholders = ",".join("?" for _ in codex_tc_sessions)
                found = con.execute(
                    f"""
                    SELECT DISTINCT session_id FROM usage_events
                    WHERE provider_id = 'codex'
                      AND session_id IN ({placeholders})
                      AND event_id LIKE 'codex:%:tur:%'
                    """,
                    tuple(codex_tc_sessions),
                ).fetchall()
                existing_tur_sessions = {str(r["session_id"]) for r in found}

            if codex_tur_sessions:
                placeholders = ",".join("?" for _ in codex_tur_sessions)
                old_days = con.execute(
                    f"""
                    SELECT DISTINCT day FROM usage_events
                    WHERE provider_id = 'codex' AND session_id IN ({placeholders}) AND event_id LIKE 'codex:%:tc:%'
                    """,
                    tuple(codex_tur_sessions),
                ).fetchall()
                affected_days.update(str(r["day"]) for r in old_days)
                con.executemany(
                    """
                    DELETE FROM usage_events
                    WHERE provider_id = 'codex' AND session_id = ? AND event_id LIKE 'codex:%:tc:%'
                    """,
                    [(sid,) for sid in codex_tur_sessions],
                )

            skip_tc_sessions = codex_tur_sessions | existing_tur_sessions
            if skip_tc_sessions:
                rows = [
                    r for r in rows
                    if not (r[1] == "codex" and r[2] in skip_tc_sessions and ":tc:" in r[0])
                ]

            if rows:
                con.executemany(
                    """
                    INSERT INTO usage_events (
                        event_id, provider_id, session_id, project_name, model, model_norm,
                        timestamp, day, hour, input_tokens, output_tokens, reasoning_tokens,
                        cache_read_tokens, cache_write_tokens, total_tokens, cost_usd,
                        cache_savings_usd, duration_ms, ttft_ms, message_count
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(event_id) DO UPDATE SET
                        project_name = excluded.project_name,
                        model = excluded.model,
                        model_norm = excluded.model_norm,
                        input_tokens = excluded.input_tokens,
                        output_tokens = excluded.output_tokens,
                        reasoning_tokens = excluded.reasoning_tokens,
                        cache_read_tokens = excluded.cache_read_tokens,
                        cache_write_tokens = excluded.cache_write_tokens,
                        total_tokens = excluded.total_tokens,
                        cost_usd = excluded.cost_usd,
                        cache_savings_usd = excluded.cache_savings_usd,
                        duration_ms = excluded.duration_ms,
                        ttft_ms = CASE WHEN excluded.ttft_ms > 0 THEN excluded.ttft_ms ELSE usage_events.ttft_ms END,
                        message_count = excluded.message_count
                    """,
                    rows,
                )

            if affected_days:
                self._rebuild_daily_summary_unlocked(con, affected_days)

            if cursors:
                now_ts = time.time()
                con.executemany(
                    """
                    INSERT INTO file_cursors (
                        path, provider_id, offset, file_size, modified_at, session_id,
                        last_model, last_cwd, last_total_in, last_total_cached,
                        last_total_cwrite, last_total_out, last_total_reason,
                        has_tur, line_count, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(path) DO UPDATE SET
                        provider_id = excluded.provider_id,
                        offset = excluded.offset,
                        file_size = excluded.file_size,
                        modified_at = excluded.modified_at,
                        session_id = excluded.session_id,
                        last_model = excluded.last_model,
                        last_cwd = excluded.last_cwd,
                        last_total_in = excluded.last_total_in,
                        last_total_cached = excluded.last_total_cached,
                        last_total_cwrite = excluded.last_total_cwrite,
                        last_total_out = excluded.last_total_out,
                        last_total_reason = excluded.last_total_reason,
                        has_tur = excluded.has_tur,
                        line_count = excluded.line_count,
                        updated_at = excluded.updated_at
                    """,
                    [
                        (
                            c.path,
                            c.provider_id,
                            int(c.offset),
                            int(c.file_size),
                            float(c.modified_at),
                            c.session_id,
                            c.last_model,
                            c.last_cwd,
                            int(c.last_total_in),
                            int(c.last_total_cached),
                            int(c.last_total_cwrite),
                            int(c.last_total_out),
                            int(c.last_total_reason),
                            1 if c.has_tur else 0,
                            int(c.line_count),
                            c.updated_at or now_ts,
                        )
                        for c in cursors
                    ],
                )
        return len(rows)

    def clear_usage_events(self) -> int:
        """Delete all usage_events, daily_summary, and file_cursors rows cleanly for full ledger rebuild."""
        with self._lock, self._connect() as con:
            cur = con.execute("DELETE FROM usage_events")
            con.execute("DELETE FROM daily_summary")
            con.execute("DELETE FROM file_cursors")
            return int(cur.rowcount or 0)

    def record_tps_point(self, total_tps: float, by_provider: dict[str, float]) -> None:
        now = time.time()
        with self._lock:
            self._tps_history.append(
                {
                    "timestamp": now,
                    "label": datetime.fromtimestamp(now).strftime("%H:%M:%S"),
                    "total": round(total_tps, 1),
                    "by_provider": {k: round(v, 1) for k, v in by_provider.items()},
                }
            )
            if len(self._tps_history) > 60:
                self._tps_history = self._tps_history[-60:]

    def get_tps_history(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._tps_history)

    def get_speed_telemetry(
        self,
        activities: dict[str, Any] | None = None,
        provider_meta: dict[str, dict[str, str]] | None = None,
        now: float | None = None,
    ) -> dict[str, Any]:
        """Compute live/recent speed card metrics: tok/s, TPM, gradient sparkline series, and per-model speeds."""
        ts = now if now is not None else time.time()
        acts = activities or {}

        is_running = False
        live_tps = 0.0
        live_models: dict[str, dict[str, Any]] = {}
        for pid, snap in acts.items():
            status = getattr(snap, "status", None)
            status_val = status.value if hasattr(status, "value") else str(status or "")
            if status_val == "running":
                is_running = True
                snap_tps = float(getattr(snap, "live_tps", 0.0) or 0.0)
                live_tps += snap_tps
                for task in getattr(snap, "active_tasks", []) or []:
                    m_raw = getattr(task, "model", "") or ""
                    t_tps = float(getattr(task, "tps", 0.0) or 0.0)
                    if m_raw and t_tps > 0:
                        m_norm = normalize_model_name(m_raw)
                        meta = self._provider_meta(pid, provider_meta)
                        prev = live_models.get(m_norm)
                        live_models[m_norm] = {
                            "model": m_norm,
                            "provider_id": pid,
                            "color": meta["color"],
                            "tps": round((prev["tps"] if prev else 0.0) + t_tps, 1),
                            "is_live": True,
                        }

        with self._lock, self._connect() as con:
            # Pull recent turns with positive output & duration for historical speed fallback and sparkline backfill
            turn_rows = con.execute(
                """
                SELECT timestamp, provider_id, model_norm, output_tokens, total_tokens, duration_ms
                FROM usage_events
                WHERE output_tokens > 0
                ORDER BY timestamp DESC
                LIMIT 30
                """
            ).fetchall()

            # Compute TPM from recent 5-min window (or latest active 5-min burst when idle)
            latest_ts_row = con.execute("SELECT MAX(timestamp) AS max_ts FROM usage_events WHERE total_tokens > 0").fetchone()
            ref_ts = ts if is_running else (float(latest_ts_row["max_ts"]) if (latest_ts_row and latest_ts_row["max_ts"]) else ts)
            win_start = ref_ts - 300.0
            tpm_row = con.execute(
                """
                SELECT COALESCE(SUM(total_tokens), 0) AS toks,
                       MIN(timestamp) AS min_ts,
                       MAX(timestamp) AS max_ts,
                       COALESCE(SUM(duration_ms), 0) AS dur_ms
                FROM usage_events
                WHERE timestamp >= ? AND timestamp <= ?
                """,
                (win_start, ref_ts),
            ).fetchone()

        # Estimate TPM cleanly from active burst duration
        tpm = 0.0
        if tpm_row and int(tpm_row["toks"]) > 0:
            toks = int(tpm_row["toks"])
            span_s = max(0.0, float(tpm_row["max_ts"] or 0.0) - float(tpm_row["min_ts"] or 0.0))
            dur_s = float(tpm_row["dur_ms"] or 0.0) / 1000.0
            effective_min = max(1.0, min(5.0, max(span_s, dur_s) / 60.0))
            tpm = round(toks / effective_min, 1)

        # Build recent turn-derived speeds (oldest -> newest) and per-model recent speeds
        recent_turn_speeds: list[float] = []
        model_stats: dict[str, dict[str, Any]] = {}
        for r in reversed(turn_rows):
            dur_ms = int(r["duration_ms"] or 0)
            out_tok = int(r["output_tokens"] or 0)
            if dur_ms >= 500 and out_tok > 0:
                spd = min(350.0, round(out_tok / (dur_ms / 1000.0), 1))
                recent_turn_speeds.append(spd)
                m = str(r["model_norm"])
                pid = str(r["provider_id"])
                if m not in model_stats:
                    model_stats[m] = {"provider_id": pid, "out": 0, "dur_ms": 0, "last_ts": 0.0, "last_spd": spd}
                model_stats[m]["out"] += out_tok
                model_stats[m]["dur_ms"] += dur_ms
                model_stats[m]["last_ts"] = max(model_stats[m]["last_ts"], float(r["timestamp"]))
                model_stats[m]["last_spd"] = spd

        # Build series for smooth sparkline: prefer live tps_history if it has >=3 non-zero samples, else recent turns
        with self._lock:
            hist_vals = [float(p.get("total") or 0.0) for p in self._tps_history[-16:]]
        non_zero_hist = [v for v in hist_vals if v > 0]
        if len(non_zero_hist) >= 3:
            series = hist_vals[-12:]
        elif recent_turn_speeds:
            series = recent_turn_speeds[-10:]
            if live_tps > 0:
                series = (series + [round(live_tps, 1)])[-12:]
        else:
            series = [round(live_tps, 1)] if live_tps > 0 else []

        # Display TPS: live when running & > 0, else hold last observed recent speed cleanly
        last_observed_tps = recent_turn_speeds[-1] if recent_turn_speeds else 0.0
        display_tps = round(live_tps, 1) if live_tps > 0 else round(last_observed_tps, 1)
        peak_tps = round(max([display_tps, live_tps] + series, default=0.0), 1)

        # Merge live models + recent historical models (sorted by live first, then recency)
        by_model: list[dict[str, Any]] = list(live_models.values())
        seen_models = set(live_models.keys())
        for m, st in sorted(model_stats.items(), key=lambda x: x[1]["last_ts"], reverse=True):
            if m in seen_models:
                continue
            avg_spd = min(350.0, round(st["out"] / max(0.5, st["dur_ms"] / 1000.0), 1))
            meta = self._provider_meta(st["provider_id"], provider_meta)
            by_model.append(
                {
                    "model": m,
                    "provider_id": st["provider_id"],
                    "color": meta["color"],
                    "tps": avg_spd,
                    "is_live": False,
                }
            )
            seen_models.add(m)
            if len(by_model) >= 4:
                break

        # Pull latest TTFT & active subagent counts across activities + recent DB fallback
        live_ttft_ms = 0
        active_subagents = 0
        for snap in (activities or {}).values():
            st_ttft = int(getattr(snap, "ttft_ms", 0) or 0)
            if st_ttft > 0 and (live_ttft_ms == 0 or st_ttft < live_ttft_ms):
                live_ttft_ms = st_ttft
            active_subagents += int(getattr(snap, "subagent_count", 0) or 0)
        if live_ttft_ms <= 0:
            with self._lock, self._connect() as con:
                row_ttft = con.execute(
                    "SELECT ttft_ms FROM usage_events WHERE ttft_ms > 0 ORDER BY timestamp DESC LIMIT 1"
                ).fetchone()
                if row_ttft:
                    live_ttft_ms = int(row_ttft["ttft_ms"] or 0)

        return {
            "is_running": is_running,
            "live_tps": round(live_tps, 1),
            "display_tps": display_tps,
            "tpm": tpm,
            "peak_tps": peak_tps,
            "latest_ttft_ms": live_ttft_ms,
            "active_subagents": active_subagents,
            "series": series,
            "by_model": by_model[:3],
        }

    def get_all_provider_tokens(self) -> dict[str, int]:
        """Return cumulative total_tokens per provider from materialized daily_summary."""
        with self._lock, self._connect() as con:
            rows = con.execute(
                "SELECT provider_id, COALESCE(SUM(total_tokens), 0) AS tokens FROM daily_summary GROUP BY provider_id"
            ).fetchall()
        return {str(r["provider_id"]): int(r["tokens"]) for r in rows}

    def record_guard_event(
        self,
        event_type: str,
        title: str,
        detail: str = "",
        level: str = "info",
        now: float | None = None,
    ) -> None:
        ts = now if now is not None else time.time()
        with self._lock, self._connect() as con:
            con.execute(
                "INSERT INTO guard_events (timestamp, event_type, level, title, detail) VALUES (?, ?, ?, ?, ?)",
                (ts, event_type, level, title, detail),
            )
            con.execute(
                "DELETE FROM guard_events WHERE id NOT IN (SELECT id FROM guard_events ORDER BY id DESC LIMIT 200)"
            )

    def get_guard_events(self, limit: int = 30) -> list[dict[str, Any]]:
        with self._lock, self._connect() as con:
            rows = con.execute(
                "SELECT id, timestamp, event_type, level, title, detail FROM guard_events ORDER BY id DESC LIMIT ?",
                (max(1, min(200, int(limit))),),
            ).fetchall()
        return [
            {
                "id": int(r["id"]),
                "timestamp": float(r["timestamp"]),
                "time_label": datetime.fromtimestamp(float(r["timestamp"])).strftime("%m/%d %H:%M:%S"),
                "event_type": str(r["event_type"]),
                "level": str(r["level"]),
                "title": str(r["title"]),
                "detail": str(r["detail"]),
            }
            for r in rows
        ]

    def get_latest_context_and_cache_alerts(
        self,
        provider_ids: list[str] | None = None,
        now: float | None = None,
    ) -> dict[str, dict[str, Any]]:
        """Compute latest prompt context window % and cache-drop warnings per provider."""
        ts = now if now is not None else time.time()
        out: dict[str, dict[str, Any]] = {}
        with self._lock, self._connect() as con:
            if provider_ids is None:
                pids = [
                    str(r["provider_id"])
                    for r in con.execute("SELECT DISTINCT provider_id FROM usage_events").fetchall()
                ]
            else:
                pids = list(provider_ids)

            for pid in pids:
                latest = con.execute(
                    """
                    SELECT session_id, model_norm, timestamp, input_tokens, cache_read_tokens, cache_write_tokens
                    FROM usage_events
                    WHERE provider_id = ? AND (input_tokens + cache_read_tokens + cache_write_tokens) > 0
                    ORDER BY timestamp DESC
                    LIMIT 1
                    """,
                    (pid,),
                ).fetchone()
                if not latest:
                    continue

                sid = str(latest["session_id"])
                model = str(latest["model_norm"] or "unknown")
                ctx_tok = (
                    int(latest["input_tokens"])
                    + int(latest["cache_read_tokens"])
                    + int(latest["cache_write_tokens"])
                )
                ctx_limit = self.pricing.get_context_limit(model)
                ctx_pct = round(min(100.0, (ctx_tok / max(1, ctx_limit)) * 100.0), 1)

                # Cache-drop alert: examine last 5 substantial turns of this session within last 2 hours
                cache_warning: str | None = None
                recent_cache_rate: float | None = None
                if (ts - float(latest["timestamp"])) <= 7200.0:
                    turns = con.execute(
                        """
                        SELECT input_tokens, cache_read_tokens, cache_write_tokens
                        FROM usage_events
                        WHERE provider_id = ? AND session_id = ? AND total_tokens >= 8000
                        ORDER BY timestamp DESC
                        LIMIT 5
                        """,
                        (pid, sid),
                    ).fetchall()
                    if len(turns) >= 4:
                        rates = []
                        low_cnt = 0
                        for t in turns:
                            in_side = int(t["input_tokens"]) + int(t["cache_read_tokens"]) + int(t["cache_write_tokens"])
                            if in_side <= 0:
                                continue
                            r_pct = (int(t["cache_read_tokens"]) / in_side) * 100.0
                            rates.append(r_pct)
                            if r_pct < 40.0 and int(t["input_tokens"]) >= 12_000:
                                low_cnt += 1
                        if rates:
                            recent_cache_rate = round(sum(rates) / len(rates), 1)
                        if low_cnt >= 4 and recent_cache_rate is not None:
                            cache_warning = f"近 {len(rates)} 轮缓存命中仅 {recent_cache_rate:.0f}%，疑似缓存失效"

                out[pid] = {
                    "session_id": sid,
                    "model": model,
                    "context_tokens": ctx_tok,
                    "context_limit": ctx_limit,
                    "context_percent": ctx_pct,
                    "cache_drop_warning": cache_warning,
                    "recent_cache_rate": recent_cache_rate,
                }
        return out

    @staticmethod
    def _fmt_tok_short(n: int) -> str:
        if n >= 1_000_000_000:
            return f"{n / 1_000_000_000:.2f}".rstrip("0").rstrip(".") + "B"
        if n >= 1_000_000:
            return f"{n / 1_000_000:.1f}".rstrip("0").rstrip(".") + "M"
        if n >= 1_000:
            return f"{n / 1_000:.1f}".rstrip("0").rstrip(".") + "K"
        return str(n)

    def generate_run_report(
        self,
        started_at: float | None = None,
        ended_at: float | None = None,
        trigger_reason: str = "idle",
        action_mode: str = "shutdown",
        quotas: dict[str, QuotaSnapshot] | None = None,
        activities: dict[str, Any] | None = None,
        provider_meta: dict[str, dict[str, str]] | None = None,
        persist: bool = True,
    ) -> dict[str, Any]:
        """Compile and optionally persist a post-run / morning briefing summary report."""
        end_ts = float(ended_at if ended_at is not None else time.time())
        if started_at is None or (end_ts - float(started_at)) < 10.0:
            start_ts = end_ts - 86400.0
        else:
            start_ts = float(started_at)
        dur_sec = max(0, int(round(end_ts - start_ts)))

        with self._lock, self._connect() as con:
            agg = con.execute(
                """
                SELECT
                    COALESCE(SUM(total_tokens), 0) AS total_tokens,
                    COALESCE(SUM(cost_usd), 0.0) AS total_cost,
                    COALESCE(SUM(cache_savings_usd), 0.0) AS cache_savings,
                    COALESCE(SUM(input_tokens), 0) AS input_tokens,
                    COALESCE(SUM(cache_read_tokens), 0) AS cache_read_tokens,
                    COALESCE(SUM(cache_write_tokens), 0) AS cache_write_tokens,
                    COALESCE(SUM(message_count), 0) AS message_count
                FROM usage_events
                WHERE timestamp >= ? AND timestamp <= ?
                """,
                (start_ts, end_ts),
            ).fetchone()

            tool_rows = con.execute(
                """
                SELECT provider_id, SUM(total_tokens) AS tokens, SUM(cost_usd) AS cost
                FROM usage_events
                WHERE timestamp >= ? AND timestamp <= ?
                GROUP BY provider_id
                ORDER BY tokens DESC
                """,
                (start_ts, end_ts),
            ).fetchall()

            proj_row = con.execute(
                """
                SELECT CASE WHEN project_name = '' THEN '未分组工作区' ELSE project_name END AS project,
                       SUM(total_tokens) AS tokens
                FROM usage_events
                WHERE timestamp >= ? AND timestamp <= ?
                GROUP BY project
                ORDER BY tokens DESC
                LIMIT 1
                """,
                (start_ts, end_ts),
            ).fetchone()

            mod_row = con.execute(
                """
                SELECT model_norm, SUM(total_tokens) AS tokens
                FROM usage_events
                WHERE timestamp >= ? AND timestamp <= ?
                GROUP BY model_norm
                ORDER BY tokens DESC
                LIMIT 1
                """,
                (start_ts, end_ts),
            ).fetchone()

            stall_row = con.execute(
                """
                SELECT COUNT(*) AS c FROM guard_events
                WHERE timestamp >= ? AND timestamp <= ? AND event_type = 'stall_detected'
                """,
                (start_ts, end_ts),
            ).fetchone()

        total_tokens = int(agg["total_tokens"] or 0)
        total_cost = round(float(agg["total_cost"] or 0.0), 4)
        cache_savings = round(float(agg["cache_savings"] or 0.0), 4)
        in_side = int(agg["input_tokens"] or 0) + int(agg["cache_read_tokens"] or 0) + int(agg["cache_write_tokens"] or 0)
        cache_rate = round((int(agg["cache_read_tokens"] or 0) / in_side) * 100.0, 1) if in_side > 0 else 0.0
        msg_count = int(agg["message_count"] or 0)
        top_project = str(proj_row["project"]) if (proj_row and int(proj_row["tokens"] or 0) > 0) else "—"
        top_model = str(mod_row["model_norm"]) if (mod_row and int(mod_row["tokens"] or 0) > 0) else "—"

        had_stall = (trigger_reason == "stall") or bool(stall_row and int(stall_row["c"]) > 0)
        had_cache_drop = any(
            bool(getattr(a, "cache_drop_warning", None) if not isinstance(a, dict) else a.get("cache_drop_warning"))
            for a in (activities or {}).values()
        )

        by_tool = []
        for r in tool_rows:
            tok = int(r["tokens"] or 0)
            if tok <= 0:
                continue
            meta = self._provider_meta(r["provider_id"], provider_meta)
            by_tool.append(
                {
                    "id": r["provider_id"],
                    "name": meta["name"],
                    "color": meta["color"],
                    "tokens": tok,
                    "cost": round(float(r["cost"] or 0.0), 4),
                }
            )

        quotas_summary: list[str] = []
        for pid, q in (quotas or {}).items():
            meta = self._provider_meta(pid, provider_meta)
            buckets = getattr(q, "buckets", None) or []
            for b in buckets[:2]:
                if b.remaining_percent is not None:
                    win = ""
                    if b.window_minutes:
                        win = f"{round(b.window_minutes / 1440)}d" if b.window_minutes >= 1440 else f"{round(b.window_minutes / 60)}h"
                    quotas_summary.append(f"{meta['name']} {win or b.label} 剩 {b.remaining_percent:.0f}%")
                elif b.balance_text:
                    quotas_summary.append(f"{meta['name']} 余额 {b.balance_text}")

        dur_text = _fmt_eta_minutes(max(1.0, dur_sec / 60.0)) if dur_sec >= 60 else f"{dur_sec}s"
        reason_lbl = {
            "idle": "全部任务自然完成",
            "stall": "检测到卡死触发保护",
            "deadline": "到达最晚兜底时间",
            "manual": "手动生成时段战报",
        }.get(trigger_reason, trigger_reason)

        lines = [
            f"状态：{reason_lbl}（跨度 {dur_text}）",
            f"用量：{self._fmt_tok_short(total_tokens)} tokens · 预估 ${total_cost:.2f}（缓存省 ${cache_savings:.2f}，命中 {cache_rate:.0f}%）",
        ]
        if top_project != "—" or top_model != "—":
            lines.append(f"主力：{top_project} · {top_model}")
        if quotas_summary:
            lines.append("余量：" + " | ".join(quotas_summary[:3]))
        flags = []
        if had_stall:
            flags.append("曾触发卡死预警")
        if had_cache_drop:
            flags.append("曾出现缓存骤降")
        if flags:
            lines.append("异常：" + "、".join(flags))
        summary_text = "\n".join(lines)

        payload = {
            "message_count": msg_count,
            "by_tool": by_tool,
            "quotas_summary": quotas_summary,
            "duration_text": dur_text,
            "reason_label": reason_lbl,
        }

        report_id = 0
        if persist:
            with self._lock, self._connect() as con:
                cur = con.execute(
                    """
                    INSERT INTO run_reports (
                        created_at, started_at, ended_at, trigger_reason, action_mode,
                        duration_seconds, total_tokens, total_cost, cache_savings, cache_hit_rate,
                        had_stall, had_cache_drop, top_project, top_model, summary_text, payload_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        end_ts, start_ts, end_ts, trigger_reason, action_mode,
                        dur_sec, total_tokens, total_cost, cache_savings, cache_rate,
                        1 if had_stall else 0, 1 if had_cache_drop else 0,
                        top_project, top_model, summary_text,
                        json.dumps(payload, ensure_ascii=False),
                    ),
                )
                report_id = int(cur.lastrowid or 0)
                con.execute(
                    "DELETE FROM run_reports WHERE id NOT IN (SELECT id FROM run_reports ORDER BY id DESC LIMIT 50)"
                )

        return {
            "id": report_id,
            "created_at": end_ts,
            "started_at": start_ts,
            "ended_at": end_ts,
            "time_label": datetime.fromtimestamp(end_ts).strftime("%m/%d %H:%M"),
            "started_label": datetime.fromtimestamp(start_ts).strftime("%m/%d %H:%M"),
            "ended_label": datetime.fromtimestamp(end_ts).strftime("%m/%d %H:%M"),
            "trigger_reason": trigger_reason,
            "reason_label": reason_lbl,
            "action_mode": action_mode,
            "duration_seconds": dur_sec,
            "duration_text": dur_text,
            "total_tokens": total_tokens,
            "total_cost": total_cost,
            "cache_savings": cache_savings,
            "cache_hit_rate": cache_rate,
            "message_count": msg_count,
            "had_stall": had_stall,
            "had_cache_drop": had_cache_drop,
            "top_project": top_project,
            "top_model": top_model,
            "by_tool": by_tool,
            "quotas_summary": quotas_summary,
            "summary_text": summary_text,
        }

    def get_run_reports(self, limit: int = 10) -> list[dict[str, Any]]:
        with self._lock, self._connect() as con:
            rows = con.execute(
                "SELECT * FROM run_reports ORDER BY id DESC LIMIT ?",
                (max(1, min(50, int(limit))),),
            ).fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            try:
                extra = json.loads(r["payload_json"] or "{}")
            except Exception:
                extra = {}
            out.append(
                {
                    "id": int(r["id"]),
                    "created_at": float(r["created_at"]),
                    "started_at": float(r["started_at"]),
                    "ended_at": float(r["ended_at"]),
                    "time_label": datetime.fromtimestamp(float(r["created_at"])).strftime("%m/%d %H:%M"),
                    "started_label": datetime.fromtimestamp(float(r["started_at"])).strftime("%m/%d %H:%M"),
                    "ended_label": datetime.fromtimestamp(float(r["ended_at"])).strftime("%m/%d %H:%M"),
                    "trigger_reason": str(r["trigger_reason"]),
                    "reason_label": str(extra.get("reason_label") or r["trigger_reason"]),
                    "action_mode": str(r["action_mode"]),
                    "duration_seconds": int(r["duration_seconds"]),
                    "duration_text": str(extra.get("duration_text") or _fmt_eta_minutes(max(1, int(r["duration_seconds"]) / 60))),
                    "total_tokens": int(r["total_tokens"]),
                    "total_cost": round(float(r["total_cost"]), 4),
                    "cache_savings": round(float(r["cache_savings"]), 4),
                    "cache_hit_rate": round(float(r["cache_hit_rate"]), 1),
                    "message_count": int(extra.get("message_count") or 0),
                    "had_stall": bool(r["had_stall"]),
                    "had_cache_drop": bool(r["had_cache_drop"]),
                    "top_project": str(r["top_project"] or "—"),
                    "top_model": str(r["top_model"] or "—"),
                    "by_tool": extra.get("by_tool") or [],
                    "quotas_summary": extra.get("quotas_summary") or [],
                    "summary_text": str(r["summary_text"] or ""),
                }
            )
        return out

    def get_latest_run_report(self) -> dict[str, Any] | None:
        items = self.get_run_reports(limit=1)
        return items[0] if items else None

    def get_efficiency_insights(
        self,
        days: int = 7,
        provider_meta: dict[str, dict[str, str]] | None = None,
        now: float | None = None,
    ) -> dict[str, Any]:
        """Pure-local cost, cache-health, long-context, and model-switch efficiency diagnostics."""
        ts = float(now if now is not None else time.time())
        win_sec = max(1, int(days)) * 86400.0
        cur_start = ts - win_sec
        prev_start = cur_start - win_sec

        with self._lock, self._connect() as con:
            cur_agg = con.execute(
                """
                SELECT
                    COALESCE(SUM(total_tokens), 0) AS total_tokens,
                    COALESCE(SUM(cost_usd), 0.0) AS total_cost,
                    COALESCE(SUM(cache_savings_usd), 0.0) AS cache_savings,
                    COALESCE(SUM(input_tokens), 0) AS input_tokens,
                    COALESCE(SUM(cache_read_tokens), 0) AS cache_read_tokens,
                    COALESCE(SUM(cache_write_tokens), 0) AS cache_write_tokens,
                    COUNT(DISTINCT session_id) AS session_count
                FROM usage_events
                WHERE timestamp >= ? AND timestamp <= ?
                """,
                (cur_start, ts),
            ).fetchone()

            prev_agg = con.execute(
                """
                SELECT
                    COALESCE(SUM(input_tokens), 0) AS input_tokens,
                    COALESCE(SUM(cache_read_tokens), 0) AS cache_read_tokens,
                    COALESCE(SUM(cache_write_tokens), 0) AS cache_write_tokens
                FROM usage_events
                WHERE timestamp >= ? AND timestamp < ?
                """,
                (prev_start, cur_start),
            ).fetchone()

            sess_rows = con.execute(
                """
                SELECT
                    session_id,
                    provider_id,
                    MAX(CASE WHEN project_name = '' THEN '未分组工作区' ELSE project_name END) AS project,
                    MAX(model_norm) AS model,
                    SUM(total_tokens) AS tokens,
                    SUM(cost_usd) AS cost,
                    SUM(input_tokens) AS input_tokens,
                    SUM(cache_read_tokens) AS cache_read_tokens,
                    SUM(cache_write_tokens) AS cache_write_tokens,
                    MAX(input_tokens + cache_read_tokens + cache_write_tokens) AS peak_prompt
                FROM usage_events
                WHERE timestamp >= ? AND timestamp <= ? AND total_tokens > 0
                GROUP BY session_id, provider_id
                ORDER BY cost DESC
                LIMIT 30
                """,
                (cur_start, ts),
            ).fetchall()

            model_rows = con.execute(
                """
                SELECT
                    model_norm,
                    SUM(input_tokens) AS input_tokens,
                    SUM(output_tokens) AS output_tokens,
                    SUM(cache_read_tokens) AS cache_read_tokens,
                    SUM(cache_write_tokens) AS cache_write_tokens,
                    SUM(cost_usd) AS cost_usd
                FROM usage_events
                WHERE timestamp >= ? AND timestamp <= ? AND total_tokens > 0
                GROUP BY model_norm
                ORDER BY cost_usd DESC
                """,
                (cur_start, ts),
            ).fetchall()

        cur_in = int(cur_agg["input_tokens"]) + int(cur_agg["cache_read_tokens"]) + int(cur_agg["cache_write_tokens"])
        cur_cr = round((int(cur_agg["cache_read_tokens"]) / cur_in) * 100.0, 1) if cur_in > 0 else 0.0
        prev_in = int(prev_agg["input_tokens"]) + int(prev_agg["cache_read_tokens"]) + int(prev_agg["cache_write_tokens"])
        prev_cr = round((int(prev_agg["cache_read_tokens"]) / prev_in) * 100.0, 1) if prev_in > 0 else None
        delta_cr = round(cur_cr - prev_cr, 1) if (prev_cr is not None and cur_in > 0) else None
        grade = "极佳" if cur_cr >= 85 else ("良好" if cur_cr >= 65 else ("一般" if cur_cr >= 40 else "偏低"))

        top_expensive: list[dict[str, Any]] = []
        heavy_context: list[dict[str, Any]] = []
        for r in sess_rows:
            meta = self._provider_meta(r["provider_id"], provider_meta)
            s_in = int(r["input_tokens"]) + int(r["cache_read_tokens"]) + int(r["cache_write_tokens"])
            s_cr = round((int(r["cache_read_tokens"]) / s_in) * 100.0, 1) if s_in > 0 else 0.0
            peak_tok = int(r["peak_prompt"] or 0)
            ctx_lim = self.pricing.get_context_limit(str(r["model"] or ""))
            peak_pct = round(min(100.0, (peak_tok / max(1, ctx_lim)) * 100.0), 1)
            item = {
                "session_id": str(r["session_id"]),
                "provider_id": str(r["provider_id"]),
                "provider_name": meta["name"],
                "color": meta["color"],
                "project": str(r["project"]),
                "model": str(r["model"]),
                "tokens": int(r["tokens"]),
                "cost": round(float(r["cost"]), 4),
                "cache_hit_rate": s_cr,
                "peak_context_tokens": peak_tok,
                "context_limit": ctx_lim,
                "peak_context_percent": peak_pct,
            }
            if len(top_expensive) < 3:
                top_expensive.append(item)
            if peak_pct >= 70.0:
                heavy_context.append(item)

        heavy_context.sort(key=lambda x: x["peak_context_percent"], reverse=True)

        # Conservative model-switch savings estimate (assuming 50% routine turns move to lighter sibling)
        lighter_map = {
            "gemini-4-neon": "gemini-4-hydrogen",
            "claude-opus-5-5": "claude-sonnet-5-5",
            "claude-opus-4-6": "claude-sonnet-4-6",
            "claude-opus-4": "claude-sonnet-4",
            "gpt-6.1-sol": "gpt-6.3-astra",
            "gpt-6.2-sol": "gpt-6.3-astra",
            "gpt-5": "gpt-5-mini",
            "deepseek-reasoner": "deepseek-chat",
        }
        total_potential = 0.0
        flagship_spend = 0.0
        suggestions: list[dict[str, Any]] = []
        for r in model_rows:
            m_raw = str(r["model_norm"] or "")
            m_l = m_raw.lower()
            alt = lighter_map.get(m_l)
            if not alt:
                for k, v in lighter_map.items():
                    if m_l.startswith(k):
                        alt = v
                        break
            if not alt:
                continue
            actual_cost = float(r["cost_usd"] or 0.0)
            if actual_cost <= 0.01:
                continue
            alt_cost = self.pricing.estimate_cost(
                alt,
                input_tokens=int(r["input_tokens"] or 0),
                output_tokens=int(r["output_tokens"] or 0),
                cache_read_tokens=int(r["cache_read_tokens"] or 0),
                cache_write_tokens=int(r["cache_write_tokens"] or 0),
            )
            if actual_cost > alt_cost:
                flagship_spend += actual_cost
                save_half = (actual_cost - alt_cost) * 0.5
                total_potential += save_half
                suggestions.append(
                    {
                        "from_model": m_raw,
                        "to_model": alt,
                        "actual_cost": round(actual_cost, 4),
                        "potential_savings": round(save_half, 4),
                    }
                )
        suggestions.sort(key=lambda x: x["potential_savings"], reverse=True)

        return {
            "window_days": int(days),
            "total_tokens": int(cur_agg["total_tokens"] or 0),
            "total_cost": round(float(cur_agg["total_cost"] or 0.0), 4),
            "session_count": int(cur_agg["session_count"] or 0),
            "top_expensive_sessions": top_expensive,
            "cache_health": {
                "rate": cur_cr,
                "prev_rate": prev_cr,
                "delta_pct": delta_cr,
                "savings_usd": round(float(cur_agg["cache_savings"] or 0.0), 4),
                "grade": grade,
            },
            "heavy_context_sessions": heavy_context[:3],
            "heavy_context_count": len(heavy_context),
            "model_switch": {
                "flagship_spend_usd": round(flagship_spend, 4),
                "potential_savings_usd": round(total_potential, 4),
                "suggestions": suggestions[:3],
            },
        }

    def get_provider_usage_since(self, provider_id: str, since_ts: float) -> tuple[int, float]:
        with self._lock, self._connect() as con:
            row = con.execute(
                """
                SELECT COALESCE(SUM(total_tokens), 0) AS tokens,
                       COALESCE(SUM(cost_usd), 0.0) AS cost
                FROM usage_events
                WHERE provider_id = ? AND timestamp >= ?
                """,
                (provider_id, since_ts),
            ).fetchone()
        return (int(row["tokens"]), float(row["cost"])) if row else (0, 0.0)

    def record_quota_snapshot(self, snap: QuotaSnapshot, now: float | None = None) -> None:
        """Persist quota samples to SQLite for burn-rate & time-to-exhaustion forecasting."""
        if not snap.buckets:
            return
        ts = now if now is not None else (snap.updated_at or time.time())
        cutoff = ts - 48 * 3600.0
        with self._lock, self._connect() as con:
            for b in snap.buckets:
                bal_val, _ = _parse_balance_number(b.balance_text)
                last = con.execute(
                    """
                    SELECT timestamp, used_percent, balance_value
                    FROM quota_history
                    WHERE provider_id = ? AND bucket_id = ?
                    ORDER BY timestamp DESC
                    LIMIT 1
                    """,
                    (snap.provider_id, b.id),
                ).fetchone()
                if last and (ts - float(last["timestamp"])) < 30.0:
                    if last["used_percent"] == b.used_percent and last["balance_value"] == bal_val:
                        continue
                con.execute(
                    """
                    INSERT INTO quota_history (
                        provider_id, bucket_id, timestamp, used_percent, remaining_percent, reset_at, balance_value
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (snap.provider_id, b.id, ts, b.used_percent, b.remaining_percent, b.reset_at, bal_val),
                )
            con.execute("DELETE FROM quota_history WHERE timestamp < ?", (cutoff,))

    def enrich_quota_forecast(
        self,
        snap: QuotaSnapshot,
        low_quota_alert_percent: int = 15,
        now: float | None = None,
    ) -> QuotaSnapshot:
        """Compute burn rate & exhaustion ETA (早于重置预警) for every quota bucket."""
        ts = now if now is not None else time.time()
        if not snap.buckets:
            return snap

        recent_30m_tok, _ = self.get_provider_usage_since(snap.provider_id, ts - 1800.0)
        _, recent_60m_cost = self.get_provider_usage_since(snap.provider_id, ts - 3600.0)

        with self._lock, self._connect() as con:
            for b in snap.buckets:
                b.burn_rate_pct_per_hour = None
                b.eta_exhaust_minutes = None
                b.will_exhaust_before_reset = False
                b.burn_forecast = None
                b.elapsed_percent = None
                b.time_remaining_percent = None
                b.pace_delta_percent = None
                b.pace_status = None

                # Expired/stale bucket: never extrapolate burn rate or raise low-quota alerts
                if b.is_stale or (b.reset_at is not None and float(b.reset_at) <= ts):
                    b.is_stale = True
                    b.is_warning = False
                    b.will_exhaust_before_reset = False
                    b.stale_reason = b.stale_reason or "已过重置时间，等待下次调用确认"
                    b.burn_forecast = b.stale_reason
                    if not b.balance_text:
                        b.balance_text = "等待更新"
                    continue

                # Type A: Percentage window bucket
                if b.remaining_percent is not None and b.used_percent is not None:
                    # Time Pacing Marker: compare window elapsed % vs quota used %
                    if b.reset_at and b.window_minutes and b.window_minutes > 0:
                        win_sec = float(b.window_minutes) * 60.0
                        rem_sec = max(0.0, min(win_sec, float(b.reset_at) - ts))
                        elapsed_pct = round(max(0.0, min(100.0, (1.0 - rem_sec / win_sec) * 100.0)), 1)
                        b.elapsed_percent = elapsed_pct
                        b.time_remaining_percent = round(max(0.0, min(100.0, 100.0 - elapsed_pct)), 1)
                        delta = round(float(b.used_percent) - elapsed_pct, 1)
                        b.pace_delta_percent = delta
                        if delta >= 12.0:
                            b.pace_status = "fast"
                        elif delta <= -10.0:
                            b.pace_status = "ahead"
                        else:
                            b.pace_status = "normal"
                    pct_per_min = 0.0
                    hist = con.execute(
                        """
                        SELECT timestamp, used_percent, reset_at
                        FROM quota_history
                        WHERE provider_id = ? AND bucket_id = ? AND timestamp >= ? AND used_percent IS NOT NULL
                        ORDER BY timestamp ASC
                        """,
                        (snap.provider_id, b.id, ts - 3600.0),
                    ).fetchall()

                    # Method 1: Direct observed quota delta in the same reset window
                    for row in hist:
                        if b.reset_at and row["reset_at"] and abs(float(row["reset_at"]) - b.reset_at) > 120.0:
                            continue
                        dt_min = (ts - float(row["timestamp"])) / 60.0
                        delta_used = float(b.used_percent) - float(row["used_percent"])
                        if dt_min >= 1.5 and delta_used > 0.05:
                            pct_per_min = delta_used / dt_min
                            break

                    # Method 2: Token-calibrated recent 30m burn fallback (require >=5% used to avoid 1% rounding noise)
                    if pct_per_min <= 0.0 and b.used_percent >= 5.0 and recent_30m_tok > 0:
                        if b.reset_at and b.window_minutes:
                            win_start = b.reset_at - b.window_minutes * 60.0
                        elif b.window_minutes:
                            win_start = ts - b.window_minutes * 60.0
                        else:
                            win_start = ts - 18000.0
                        win_tok_row = con.execute(
                            "SELECT COALESCE(SUM(total_tokens), 0) AS t FROM usage_events WHERE provider_id = ? AND timestamp >= ?",
                            (snap.provider_id, win_start),
                        ).fetchone()
                        win_tok = int(win_tok_row["t"]) if win_tok_row else 0
                        if win_tok > 0:
                            tokens_per_pct = win_tok / float(b.used_percent)
                            if tokens_per_pct > 0:
                                pct_per_min = (recent_30m_tok / 30.0) / tokens_per_pct

                    if pct_per_min > 0.001 and b.remaining_percent > 0:
                        b.burn_rate_pct_per_hour = round(pct_per_min * 60.0, 1)
                        eta_min = float(b.remaining_percent) / pct_per_min
                        if eta_min <= 7 * 1440:
                            b.eta_exhaust_minutes = max(1, int(round(eta_min)))
                            is_multiday_plenty = bool(
                                b.window_minutes and b.window_minutes >= 1440 and b.remaining_percent >= 80.0
                            )
                            if b.reset_at and b.reset_at > ts:
                                mins_to_reset = (b.reset_at - ts) / 60.0
                                if eta_min < mins_to_reset and not is_multiday_plenty:
                                    b.will_exhaust_before_reset = True
                                    b.burn_forecast = f"按当前速率预计 {_fmt_eta_minutes(eta_min)} 后耗尽（早于重置）"
                                    b.is_warning = True
                                else:
                                    b.burn_forecast = f"按当前速率可撑 {_fmt_eta_minutes(eta_min)} · 重置前充足"
                            else:
                                b.burn_forecast = f"按当前速率预计 {_fmt_eta_minutes(eta_min)} 后耗尽"
                                if eta_min <= 90:
                                    b.is_warning = True
                    elif b.remaining_percent <= 0:
                        b.eta_exhaust_minutes = 0
                        b.will_exhaust_before_reset = True
                        b.burn_forecast = "额度已耗尽，等待重置"
                        b.is_warning = True
                    else:
                        b.burn_rate_pct_per_hour = 0.0

                    if b.remaining_percent <= low_quota_alert_percent:
                        b.is_warning = True

                # Type B: Balance-based bucket (e.g., DSH DeepSeek API balance)
                elif b.balance_text:
                    bal_val, currency = _parse_balance_number(b.balance_text)
                    if bal_val is not None and bal_val > 0:
                        burn_per_hour = 0.0
                        hist = con.execute(
                            """
                            SELECT timestamp, balance_value
                            FROM quota_history
                            WHERE provider_id = ? AND bucket_id = ? AND timestamp >= ? AND balance_value IS NOT NULL
                            ORDER BY timestamp ASC
                            """,
                            (snap.provider_id, b.id, ts - 3600.0),
                        ).fetchall()
                        for row in hist:
                            dt_hr = (ts - float(row["timestamp"])) / 3600.0
                            delta_bal = float(row["balance_value"]) - bal_val
                            if dt_hr >= 0.03 and delta_bal > 0.001:
                                burn_per_hour = delta_bal / dt_hr
                                break
                        if burn_per_hour <= 0.0 and recent_60m_cost > 0.001:
                            burn_per_hour = recent_60m_cost * (7.2 if currency == "CNY" else 1.0)
                        if burn_per_hour > 0.001:
                            eta_min = (bal_val / burn_per_hour) * 60.0
                            if eta_min <= 30 * 1440:
                                b.eta_exhaust_minutes = max(1, int(round(eta_min)))
                                b.burn_forecast = f"按当前速率预计 {_fmt_eta_minutes(eta_min)} 后用尽"
                                if eta_min <= 180:
                                    b.is_warning = True

        return snap

    def get_budget_status(
        self,
        budget_cfg: BudgetConfig | None = None,
        now: float | None = None,
    ) -> dict[str, Any]:
        """Compute daily & monthly spend progress against user-configured USD budget caps."""
        cfg = budget_cfg or BudgetConfig()
        ts = now if now is not None else time.time()
        dt = datetime.fromtimestamp(ts)
        today_str = dt.strftime("%Y-%m-%d")
        month_start_str = dt.replace(day=1).strftime("%Y-%m-%d")

        with self._lock, self._connect() as con:
            r_today = con.execute(
                "SELECT COALESCE(SUM(cost_usd), 0.0) AS c FROM usage_events WHERE day = ?",
                (today_str,),
            ).fetchone()
            r_month = con.execute(
                "SELECT COALESCE(SUM(cost_usd), 0.0) AS c FROM usage_events WHERE day >= ? AND day <= ?",
                (month_start_str, today_str),
            ).fetchone()
            r_60m = con.execute(
                "SELECT COALESCE(SUM(cost_usd), 0.0) AS c FROM usage_events WHERE timestamp >= ?",
                (ts - 3600.0,),
            ).fetchone()

        today_cost = float(r_today["c"]) if r_today else 0.0
        month_cost = float(r_month["c"]) if r_month else 0.0
        recent_60m_cost = float(r_60m["c"]) if r_60m else 0.0

        def _cap(limit_usd: float, spent_usd: float) -> dict[str, Any]:
            if limit_usd <= 0.0:
                return {
                    "enabled": False,
                    "limit_usd": 0.0,
                    "spent_usd": round(spent_usd, 4),
                    "remaining_usd": 0.0,
                    "percent": 0.0,
                    "status": "off",
                    "eta_exceed_minutes": None,
                    "eta_text": "",
                }
            pct = round((spent_usd / limit_usd) * 100.0, 1)
            rem = round(max(0.0, limit_usd - spent_usd), 4)
            if pct >= 100.0:
                status = "exceeded"
            elif pct >= cfg.warn_percent:
                status = "warning"
            else:
                status = "ok"

            eta_min: int | None = None
            eta_text = ""
            if status == "exceeded":
                over = spent_usd - limit_usd
                eta_text = f"已超出 ${over:.2f}"
            elif recent_60m_cost > 0.001 and rem > 0.0:
                eta_min = max(1, int(round((rem / recent_60m_cost) * 60.0)))
                if eta_min <= 30 * 1440:
                    eta_text = f"按近 1h 速率预计 {_fmt_eta_minutes(eta_min)} 后触顶"
            elif status == "warning":
                eta_text = f"剩余 ${rem:.2f}，已达预警线"
            else:
                eta_text = f"剩余 ${rem:.2f}"

            return {
                "enabled": True,
                "limit_usd": round(limit_usd, 2),
                "spent_usd": round(spent_usd, 4),
                "remaining_usd": rem,
                "percent": pct,
                "status": status,
                "eta_exceed_minutes": eta_min,
                "eta_text": eta_text,
            }

        daily = _cap(cfg.daily_usd, today_cost)
        monthly = _cap(cfg.monthly_usd, month_cost)
        return {
            "warn_percent": cfg.warn_percent,
            "hourly_burn_usd": round(recent_60m_cost, 4),
            "has_alert": daily["status"] in ("warning", "exceeded") or monthly["status"] in ("warning", "exceeded"),
            "daily": daily,
            "monthly": monthly,
        }

    def get_sparklines_60m(self) -> dict[str, list[int]]:
        """Return 60 1-minute normalized activity bars (0..100) per provider over the last hour."""
        now = time.time()
        start_ts = now - 3600.0
        with self._lock, self._connect() as con:
            rows = con.execute(
                """
                SELECT provider_id,
                       CAST((timestamp - ?) / 60 AS INTEGER) AS bucket,
                       SUM(total_tokens) AS tokens
                FROM usage_events
                WHERE timestamp >= ?
                GROUP BY provider_id, bucket
                """,
                (start_ts, start_ts),
            ).fetchall()

        raw: dict[str, list[int]] = defaultdict(lambda: [0] * 60)
        for r in rows:
            b = int(r["bucket"])
            if 0 <= b < 60:
                raw[r["provider_id"]][b] += int(r["tokens"])

        out: dict[str, list[int]] = {}
        for pid, arr in raw.items():
            mx = max(arr) if arr else 0
            if mx <= 0:
                out[pid] = [0] * 60
            else:
                out[pid] = [int(round((v / mx) * 100)) if v > 0 else 0 for v in arr]
        return out

    def get_recent_sessions(
        self,
        limit: int = 50,
        provider_meta: dict[str, dict[str, str]] | None = None,
        provider_id: str | None = None,
        query: str | None = None,
    ) -> list[dict[str, Any]]:
        """Return recent historical sessions aggregated across all providers with optional search/filter."""
        where = []
        params: list[Any] = []
        if provider_id and provider_id != "all":
            where.append("provider_id = ?")
            params.append(provider_id)
        if query and query.strip():
            like = f"%{query.strip().lower()}%"
            where.append(
                "(LOWER(project_name) LIKE ? OR LOWER(model_norm) LIKE ? OR LOWER(session_id) LIKE ? OR LOWER(provider_id) LIKE ?)"
            )
            params.extend([like, like, like, like])
        where_sql = ("WHERE " + " AND ".join(where)) if where else ""
        params.append(limit)

        with self._lock, self._connect() as con:
            rows = con.execute(
                f"""
                SELECT session_id,
                       provider_id,
                       CASE WHEN project_name = '' THEN '未分组工作区' ELSE project_name END AS project,
                       MAX(model_norm) AS model,
                       SUM(total_tokens) AS tokens,
                       SUM(cost_usd) AS cost,
                       SUM(input_tokens) AS input_tokens,
                       SUM(cache_read_tokens) AS cache_read_tokens,
                       SUM(cache_write_tokens) AS cache_write_tokens,
                       SUM(message_count) AS messages,
                       MIN(timestamp) AS first_ts,
                       MAX(timestamp) AS last_ts
                FROM usage_events
                {where_sql}
                GROUP BY session_id, provider_id
                ORDER BY last_ts DESC
                LIMIT ?
                """,
                params,
            ).fetchall()

        out: list[dict[str, Any]] = []
        for r in rows:
            meta = self._provider_meta(r["provider_id"], provider_meta)
            in_side = int(r["input_tokens"]) + int(r["cache_read_tokens"]) + int(r["cache_write_tokens"])
            cache_rate = round((int(r["cache_read_tokens"]) / in_side) * 100.0, 1) if in_side > 0 else 0.0
            out.append(
                {
                    "session_id": r["session_id"],
                    "provider_id": r["provider_id"],
                    "provider_name": meta["name"],
                    "color": meta["color"],
                    "project": r["project"],
                    "model": r["model"],
                    "tokens": int(r["tokens"]),
                    "cost": round(float(r["cost"]), 4),
                    "cache_hit_rate": cache_rate,
                    "messages": int(r["messages"]),
                    "first_ts": float(r["first_ts"]),
                    "last_ts": float(r["last_ts"]),
                }
            )
        return out

    def get_session_detail(
        self,
        session_id: str,
        provider_id: str | None = None,
        provider_meta: dict[str, dict[str, str]] | None = None,
    ) -> dict[str, Any]:
        """Detailed single-session breakdown (cache rate, token mix, model usage, turn timeline)."""
        where = ["session_id = ?"]
        params: list[Any] = [session_id]
        if provider_id:
            where.append("provider_id = ?")
            params.append(provider_id)
        where_sql = "WHERE " + " AND ".join(where)

        with self._lock, self._connect() as con:
            agg = con.execute(
                f"""
                SELECT
                    MAX(provider_id) AS provider_id,
                    MAX(CASE WHEN project_name = '' THEN '未分组工作区' ELSE project_name END) AS project,
                    COALESCE(SUM(total_tokens), 0) AS total_tokens,
                    COALESCE(SUM(cost_usd), 0.0) AS total_cost,
                    COALESCE(SUM(cache_savings_usd), 0.0) AS cache_savings,
                    COALESCE(SUM(input_tokens), 0) AS input_tokens,
                    COALESCE(SUM(output_tokens), 0) AS output_tokens,
                    COALESCE(SUM(reasoning_tokens), 0) AS reasoning_tokens,
                    COALESCE(SUM(cache_read_tokens), 0) AS cache_read_tokens,
                    COALESCE(SUM(cache_write_tokens), 0) AS cache_write_tokens,
                    COALESCE(SUM(message_count), 0) AS message_count,
                    COALESCE(SUM(duration_ms), 0) AS total_duration_ms,
                    MIN(timestamp) AS first_ts,
                    MAX(timestamp) AS last_ts
                FROM usage_events
                {where_sql}
                """,
                params,
            ).fetchone()

            model_rows = con.execute(
                f"""
                SELECT model_norm, SUM(total_tokens) AS tokens, SUM(cost_usd) AS cost, COUNT(*) AS calls
                FROM usage_events
                {where_sql}
                GROUP BY model_norm
                ORDER BY tokens DESC
                """,
                params,
            ).fetchall()

            turn_rows = con.execute(
                f"""
                SELECT timestamp, model_norm, input_tokens, output_tokens, cache_read_tokens,
                       total_tokens, cost_usd, duration_ms
                FROM usage_events
                {where_sql} AND total_tokens > 0
                ORDER BY timestamp DESC
                LIMIT 30
                """,
                params,
            ).fetchall()

        pid = str(agg["provider_id"] or provider_id or "unknown")
        meta = self._provider_meta(pid, provider_meta)
        total_tok = int(agg["total_tokens"])
        in_side = int(agg["input_tokens"]) + int(agg["cache_read_tokens"]) + int(agg["cache_write_tokens"])
        cache_rate = round((int(agg["cache_read_tokens"]) / in_side) * 100.0, 1) if in_side > 0 else 0.0
        first_ts = float(agg["first_ts"] or 0.0)
        last_ts = float(agg["last_ts"] or 0.0)
        span_min = max(1, int(round((last_ts - first_ts) / 60.0))) if (first_ts and last_ts and last_ts >= first_ts) else 0
        dur_ms = int(agg["total_duration_ms"] or 0)
        avg_tps = round(int(agg["output_tokens"]) / (dur_ms / 1000.0), 1) if dur_ms > 500 else 0.0

        turns = []
        for r in turn_rows:
            t_in = int(r["input_tokens"]) + int(r["cache_read_tokens"])
            t_cr = round((int(r["cache_read_tokens"]) / t_in) * 100.0, 1) if t_in > 0 else 0.0
            turns.append(
                {
                    "timestamp": float(r["timestamp"]),
                    "time_label": datetime.fromtimestamp(float(r["timestamp"])).strftime("%m/%d %H:%M:%S"),
                    "model": r["model_norm"],
                    "tokens": int(r["total_tokens"]),
                    "output_tokens": int(r["output_tokens"]),
                    "cache_hit_rate": t_cr,
                    "cost": round(float(r["cost_usd"]), 4),
                    "duration_ms": int(r["duration_ms"]),
                }
            )

        return {
            "session_id": session_id,
            "provider_id": pid,
            "provider_name": meta["name"],
            "color": meta["color"],
            "project": agg["project"] or "未分组工作区",
            "first_ts": first_ts,
            "last_ts": last_ts,
            "kpi": {
                "total_tokens": total_tok,
                "total_cost": round(float(agg["total_cost"]), 4),
                "cache_savings": round(float(agg["cache_savings"]), 4),
                "cache_hit_rate": cache_rate,
                "message_count": int(agg["message_count"]),
                "duration_minutes": span_min,
                "avg_tps": avg_tps,
            },
            "token_breakdown": {
                "input": int(agg["input_tokens"]),
                "output": int(agg["output_tokens"]),
                "reasoning": int(agg["reasoning_tokens"]),
                "cache_read": int(agg["cache_read_tokens"]),
                "cache_write": int(agg["cache_write_tokens"]),
            },
            "by_model": [
                {
                    "model": r["model_norm"],
                    "tokens": int(r["tokens"]),
                    "cost": round(float(r["cost"]), 4),
                    "calls": int(r["calls"]),
                    "percent": round((int(r["tokens"]) / total_tok) * 100.0, 1) if total_tok > 0 else 0.0,
                }
                for r in model_rows
                if int(r["tokens"]) > 0
            ],
            "turns": turns,
        }

    def export_usage(
        self,
        window: str = "30d",
        fmt: str = "csv",
        provider_meta: dict[str, dict[str, str]] | None = None,
    ) -> tuple[str, str, str]:
        """Export usage breakdown as UTF-8 BOM CSV (Excel-ready) or structured JSON."""
        import csv
        import io
        import json as _json

        start_day, end_day = self._range_bounds(window)
        where = []
        params: list[Any] = []
        if start_day:
            where.append("day >= ?")
            params.append(start_day)
        if end_day:
            where.append("day <= ?")
            params.append(end_day)
        where_sql = ("WHERE " + " AND ".join(where)) if where else ""

        with self._lock, self._connect() as con:
            rows = con.execute(
                f"""
                SELECT day, provider_id, model_norm,
                       CASE WHEN project_name = '' THEN '未分组工作区' ELSE project_name END AS project,
                       SUM(input_tokens) AS input_tokens,
                       SUM(cache_read_tokens) AS cache_read_tokens,
                       SUM(output_tokens) AS output_tokens,
                       SUM(total_tokens) AS total_tokens,
                       SUM(cost_usd) AS cost_usd,
                       SUM(cache_savings_usd) AS cache_savings_usd,
                       SUM(message_count) AS message_count
                FROM usage_events
                {where_sql}
                GROUP BY day, provider_id, model_norm, project
                ORDER BY day DESC, total_tokens DESC
                """,
                params,
            ).fetchall()

        records = []
        for r in rows:
            meta = self._provider_meta(r["provider_id"], provider_meta)
            records.append(
                {
                    "date": r["day"],
                    "provider_id": r["provider_id"],
                    "provider_name": meta["name"],
                    "model": r["model_norm"],
                    "project": r["project"],
                    "input_tokens": int(r["input_tokens"]),
                    "cache_read_tokens": int(r["cache_read_tokens"]),
                    "output_tokens": int(r["output_tokens"]),
                    "total_tokens": int(r["total_tokens"]),
                    "cost_usd": round(float(r["cost_usd"]), 4),
                    "cache_savings_usd": round(float(r["cache_savings_usd"]), 4),
                    "messages": int(r["message_count"]),
                }
            )

        stamp = datetime.now().strftime("%Y%m%d")
        if fmt.lower() == "json":
            payload = _json.dumps(
                {
                    "exported_at": datetime.now().isoformat(),
                    "window": window,
                    "record_count": len(records),
                    "records": records,
                },
                ensure_ascii=False,
                indent=2,
            )
            return payload, "application/json; charset=utf-8", f"agentwatch-{window}-{stamp}.json"

        buf = io.StringIO()
        buf.write("\ufeff")  # UTF-8 BOM for clean Chinese rendering in Excel
        writer = csv.writer(buf)
        writer.writerow([
            "日期", "工具", "模型", "项目",
            "未命中输入Token", "缓存命中Token", "输出Token", "总Token",
            "估算花费(USD)", "缓存节省(USD)", "消息数",
        ])
        for rec in records:
            writer.writerow([
                rec["date"], rec["provider_name"], rec["model"], rec["project"],
                rec["input_tokens"], rec["cache_read_tokens"], rec["output_tokens"], rec["total_tokens"],
                f"{rec['cost_usd']:.4f}", f"{rec['cache_savings_usd']:.4f}", rec["messages"],
            ])
        return buf.getvalue(), "text/csv; charset=utf-8", f"agentwatch-{window}-{stamp}.csv"

    def _range_bounds(self, range_key: str) -> tuple[str | None, str | None]:
        today = datetime.now().date()
        if range_key == "today":
            s = today.strftime("%Y-%m-%d")
            return s, s
        if range_key == "yesterday":
            y = (today - timedelta(days=1)).strftime("%Y-%m-%d")
            return y, y
        if range_key == "week":
            start = today - timedelta(days=today.weekday())
            return start.strftime("%Y-%m-%d"), today.strftime("%Y-%m-%d")
        if range_key == "7d":
            start = today - timedelta(days=6)
            return start.strftime("%Y-%m-%d"), today.strftime("%Y-%m-%d")
        if range_key == "30d":
            start = today - timedelta(days=29)
            return start.strftime("%Y-%m-%d"), today.strftime("%Y-%m-%d")
        if range_key == "90d":
            start = today - timedelta(days=89)
            return start.strftime("%Y-%m-%d"), today.strftime("%Y-%m-%d")
        if range_key == "1y":
            start = today - timedelta(days=364)
            return start.strftime("%Y-%m-%d"), today.strftime("%Y-%m-%d")
        if range_key == "month":
            start = today.replace(day=1)
            return start.strftime("%Y-%m-%d"), today.strftime("%Y-%m-%d")
        return None, None  # all

    def _provider_meta(self, provider_id: str, dynamic_meta: dict[str, dict[str, str]] | None = None) -> dict[str, str]:
        if dynamic_meta and provider_id in dynamic_meta:
            return dynamic_meta[provider_id]
        return PROVIDER_META.get(provider_id, {"name": provider_id, "color": "#8b92a5"})

    def get_overview(
        self,
        range_key: str = "today",
        provider_meta: dict[str, dict[str, str]] | None = None,
    ) -> dict[str, Any]:
        start_day, end_day = self._range_bounds(range_key)
        where = []
        params: list[Any] = []
        if start_day:
            where.append("day >= ?")
            params.append(start_day)
        if end_day:
            where.append("day <= ?")
            params.append(end_day)
        where_sql = ("WHERE " + " AND ".join(where)) if where else ""

        with self._lock, self._connect() as con:
            agg = con.execute(
                f"""
                SELECT
                    COALESCE(SUM(total_tokens), 0) AS total_tokens,
                    COALESCE(SUM(cost_usd), 0.0) AS total_cost,
                    COALESCE(SUM(cache_savings_usd), 0.0) AS cache_savings,
                    COALESCE(SUM(input_tokens), 0) AS input_tokens,
                    COALESCE(SUM(output_tokens), 0) AS output_tokens,
                    COALESCE(SUM(reasoning_tokens), 0) AS reasoning_tokens,
                    COALESCE(SUM(cache_read_tokens), 0) AS cache_read_tokens,
                    COALESCE(SUM(cache_write_tokens), 0) AS cache_write_tokens,
                    COALESCE(SUM(message_count), 0) AS message_count,
                    COUNT(DISTINCT day) AS active_days,
                    COUNT(DISTINCT CAST(timestamp / 300 AS INTEGER)) AS active_5m_buckets,
                    COALESCE(SUM(duration_ms), 0) AS total_duration_ms
                FROM usage_events
                {where_sql}
                """,
                params,
            ).fetchone()

            peak_row = con.execute(
                f"""
                SELECT day, SUM(total_tokens) AS day_tokens
                FROM usage_events
                {where_sql}
                GROUP BY day
                ORDER BY day_tokens DESC
                LIMIT 1
                """,
                params,
            ).fetchone()

            # Compute global streak across all recorded days ending today/yesterday
            all_days = [
                r["day"]
                for r in con.execute(
                    "SELECT DISTINCT day FROM usage_events WHERE total_tokens > 0 ORDER BY day DESC"
                ).fetchall()
            ]
            streak = self._compute_streak(all_days)

            # Attribution: by tool
            tool_rows = con.execute(
                f"""
                SELECT provider_id,
                       COALESCE(SUM(total_tokens), 0) AS tokens,
                       COALESCE(SUM(cost_usd), 0.0) AS cost
                FROM usage_events
                {where_sql}
                GROUP BY provider_id
                ORDER BY tokens DESC
                """,
                params,
            ).fetchall()

            # Attribution: by normalized model
            model_rows = con.execute(
                f"""
                SELECT model_norm, provider_id,
                       COALESCE(SUM(total_tokens), 0) AS tokens,
                       COALESCE(SUM(cost_usd), 0.0) AS cost
                FROM usage_events
                {where_sql}
                GROUP BY model_norm
                ORDER BY tokens DESC
                """,
                params,
            ).fetchall()

            # Attribution: by project
            project_rows = con.execute(
                f"""
                SELECT CASE WHEN project_name = '' THEN '未分组工作区' ELSE project_name END AS project,
                       provider_id,
                       COALESCE(SUM(total_tokens), 0) AS tokens,
                       COALESCE(SUM(cost_usd), 0.0) AS cost
                FROM usage_events
                {where_sql}
                GROUP BY project, provider_id
                ORDER BY tokens DESC
                LIMIT 10
                """,
                params,
            ).fetchall()

        total_tokens = int(agg["total_tokens"])
        total_input_side = int(agg["input_tokens"]) + int(agg["cache_read_tokens"]) + int(agg["cache_write_tokens"])
        cache_hit_rate = (
            round((int(agg["cache_read_tokens"]) / total_input_side) * 100.0, 1)
            if total_input_side > 0
            else 0.0
        )

        # Estimate active minutes from 5-min active windows (clamped sensibly against duration)
        active_minutes = int(agg["active_5m_buckets"]) * 5
        if active_minutes == 0 and int(agg["total_duration_ms"]) > 0:
            active_minutes = max(1, int(round(int(agg["total_duration_ms"]) / 60000)))

        top_model = "—"
        if model_rows and int(model_rows[0]["tokens"]) > 0:
            top_model = str(model_rows[0]["model_norm"])

        by_tool = []
        for r in tool_rows:
            tok = int(r["tokens"])
            if tok <= 0:
                continue
            meta = self._provider_meta(r["provider_id"], provider_meta)
            by_tool.append(
                {
                    "id": r["provider_id"],
                    "name": meta["name"],
                    "color": meta["color"],
                    "tokens": tok,
                    "cost": round(float(r["cost"]), 4),
                    "percent": round((tok / total_tokens) * 100.0, 1) if total_tokens > 0 else 0.0,
                }
            )

        by_model = []
        for r in model_rows:
            tok = int(r["tokens"])
            if tok <= 0:
                continue
            meta = self._provider_meta(r["provider_id"], provider_meta)
            by_model.append(
                {
                    "model": r["model_norm"],
                    "provider_id": r["provider_id"],
                    "color": meta["color"],
                    "tokens": tok,
                    "cost": round(float(r["cost"]), 4),
                    "percent": round((tok / total_tokens) * 100.0, 1) if total_tokens > 0 else 0.0,
                }
            )

        by_project = []
        for r in project_rows:
            tok = int(r["tokens"])
            if tok <= 0:
                continue
            meta = self._provider_meta(r["provider_id"], provider_meta)
            by_project.append(
                {
                    "project": r["project"],
                    "provider_id": r["provider_id"],
                    "provider_name": meta["name"],
                    "color": meta["color"],
                    "tokens": tok,
                    "cost": round(float(r["cost"]), 4),
                    "percent": round((tok / total_tokens) * 100.0, 1) if total_tokens > 0 else 0.0,
                }
            )

        return {
            "range": range_key,
            "kpi": {
                "total_tokens": total_tokens,
                "total_cost": round(float(agg["total_cost"]), 4),
                "cache_savings": round(float(agg["cache_savings"]), 4),
                "active_days": int(agg["active_days"]),
                "streak_days": streak,
                "active_minutes": active_minutes,
                "peak_day_tokens": int(peak_row["day_tokens"]) if peak_row else 0,
                "top_model": top_model,
                "message_count": int(agg["message_count"]),
                "cache_hit_rate": cache_hit_rate,
            },
            "token_breakdown": {
                "input": int(agg["input_tokens"]),
                "output": int(agg["output_tokens"]),
                "reasoning": int(agg["reasoning_tokens"]),
                "cache_read": int(agg["cache_read_tokens"]),
                "cache_write": int(agg["cache_write_tokens"]),
            },
            "attribution": {
                "by_tool": by_tool,
                "by_model": by_model,
                "by_project": by_project,
            },
            "usage_chart": self.get_usage_chart(range_key=range_key),
        }

    def get_usage_chart(self, range_key: str = "today") -> dict[str, Any]:
        """Return hourly (today/yesterday) or daily usage points for the Hero line/bar chart."""
        start_day, end_day = self._range_bounds(range_key)
        today = datetime.now().date()

        if range_key in ("today", "yesterday") and start_day:
            with self._lock, self._connect() as con:
                rows = con.execute(
                    """
                    SELECT hour, provider_id, SUM(total_tokens) AS tokens, SUM(cost_usd) AS cost
                    FROM usage_events
                    WHERE day = ?
                    GROUP BY hour, provider_id
                    """,
                    (start_day,),
                ).fetchall()
            h_tok: dict[int, int] = defaultdict(int)
            h_cost: dict[int, float] = defaultdict(float)
            h_tools: dict[int, dict[str, int]] = defaultdict(lambda: defaultdict(int))
            for r in rows:
                hr = int(r["hour"])
                h_tok[hr] += int(r["tokens"])
                h_cost[hr] += float(r["cost"])
                h_tools[hr][r["provider_id"]] += int(r["tokens"])

            points = [
                {
                    "key": f"{hr:02d}:00",
                    "label": f"{hr:02d}时",
                    "tokens": h_tok.get(hr, 0),
                    "cost": round(h_cost.get(hr, 0.0), 4),
                    "by_tool": dict(h_tools.get(hr, {})),
                }
                for hr in range(24)
            ]
            return {"granularity": "hour", "points": points}

        with self._lock, self._connect() as con:
            if not start_day:
                first_row = con.execute("SELECT MIN(day) AS d FROM daily_summary").fetchone()
                start_date = (
                    datetime.strptime(first_row["d"], "%Y-%m-%d").date()
                    if (first_row and first_row["d"])
                    else (today - timedelta(days=13))
                )
            else:
                start_date = datetime.strptime(start_day, "%Y-%m-%d").date()
            end_date = datetime.strptime(end_day, "%Y-%m-%d").date() if end_day else today
            rows = con.execute(
                """
                SELECT day, provider_id, SUM(total_tokens) AS tokens, SUM(cost_usd) AS cost
                FROM daily_summary
                WHERE day >= ? AND day <= ?
                GROUP BY day, provider_id
                """,
                (start_date.strftime("%Y-%m-%d"), end_date.strftime("%Y-%m-%d")),
            ).fetchall()

        d_tok: dict[str, int] = defaultdict(int)
        d_cost: dict[str, float] = defaultdict(float)
        d_tools: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
        for r in rows:
            d = r["day"]
            d_tok[d] += int(r["tokens"])
            d_cost[d] += float(r["cost"])
            d_tools[d][r["provider_id"]] += int(r["tokens"])

        points = []
        cur = start_date
        while cur <= end_date:
            d_str = cur.strftime("%Y-%m-%d")
            points.append(
                {
                    "key": d_str,
                    "label": f"{cur.month}/{cur.day}",
                    "tokens": d_tok.get(d_str, 0),
                    "cost": round(d_cost.get(d_str, 0.0), 4),
                    "by_tool": dict(d_tools.get(d_str, {})),
                }
            )
            cur += timedelta(days=1)
        return {"granularity": "day", "points": points}

    def get_year_heatmap(self, year: int | None = None) -> dict[str, Any]:
        """Return Codex-style full-year calendar heatmap (1月..12月) with daily, weekly & cumulative views."""
        today = datetime.now().date()
        target_year = year or today.year
        jan1 = datetime(target_year, 1, 1).date()
        dec31 = datetime(target_year, 12, 31).date()
        end_limit = min(dec31, today) if target_year == today.year else dec31

        with self._lock, self._connect() as con:
            rows = con.execute(
                """
                SELECT day,
                       SUM(total_tokens) AS tokens,
                       SUM(cost_usd) AS cost,
                       SUM(message_count) AS messages
                FROM daily_summary
                WHERE day >= ? AND day <= ?
                GROUP BY day
                """,
                (jan1.strftime("%Y-%m-%d"), end_limit.strftime("%Y-%m-%d")),
            ).fetchall()

        day_map = {
            r["day"]: (int(r["tokens"]), round(float(r["cost"]), 4), int(r["messages"]))
            for r in rows
        }
        max_day_tok = max((v[0] for v in day_map.values()), default=0)

        # Pad start back to Sunday (weekday: Mon=0..Sun=6 -> (weekday+1)%7 gives Sun=0..Sat=6)
        start_pad = (jan1.weekday() + 1) % 7
        grid_start = jan1 - timedelta(days=start_pad)
        # End on Saturday of the week containing end_limit
        end_pad = 6 - ((end_limit.weekday() + 1) % 7)
        grid_end = end_limit + timedelta(days=end_pad)

        cells: list[dict[str, Any]] = []
        month_markers: list[dict[str, Any]] = []
        seen_months: set[int] = set()
        weeks_list: list[dict[str, Any]] = []

        cur = grid_start
        col_idx = 0
        cum_tokens = 0
        cum_cost = 0.0
        cur_week_tokens = 0
        cur_week_cost = 0.0
        cur_week_start = ""

        while cur <= grid_end:
            row_idx = (cur.weekday() + 1) % 7
            if row_idx == 0:
                cur_week_tokens = 0
                cur_week_cost = 0.0
                cur_week_start = cur.strftime("%Y-%m-%d")

            in_year = jan1 <= cur <= end_limit
            d_str = cur.strftime("%Y-%m-%d")
            tok, cost, msgs = day_map.get(d_str, (0, 0.0, 0)) if in_year else (0, 0.0, 0)
            if in_year:
                cum_tokens += tok
                cum_cost += cost
                cur_week_tokens += tok
                cur_week_cost += cost
                if cur.month not in seen_months:
                    seen_months.add(cur.month)
                    month_markers.append({"month": cur.month, "label": f"{cur.month}月", "col": col_idx})

            if not in_year or tok <= 0 or max_day_tok <= 0:
                lvl = 0
            else:
                ratio = tok / max_day_tok
                lvl = 1 if ratio < 0.22 else (2 if ratio < 0.48 else (3 if ratio < 0.78 else 4))

            cells.append(
                {
                    "date": d_str,
                    "label": f"{cur.month}月{cur.day}日",
                    "short_label": f"{cur.month}/{cur.day}",
                    "col": col_idx,
                    "row": row_idx,
                    "in_range": in_year,
                    "tokens": tok,
                    "cost": cost,
                    "messages": msgs,
                    "level": lvl,
                    "cumulative_tokens": cum_tokens if in_year else 0,
                    "cumulative_cost": round(cum_cost, 4) if in_year else 0.0,
                }
            )

            if row_idx == 6:
                weeks_list.append(
                    {
                        "col": col_idx,
                        "start_date": cur_week_start,
                        "end_date": d_str,
                        "label": f"{cur.month}月第{(cur.day - 1) // 7 + 1}周",
                        "tokens": cur_week_tokens,
                        "cost": round(cur_week_cost, 4),
                    }
                )
                col_idx += 1
            cur += timedelta(days=1)

        max_week_tok = max((w["tokens"] for w in weeks_list), default=0)
        for w in weeks_list:
            if w["tokens"] <= 0 or max_week_tok <= 0:
                w["level"] = 0
            else:
                ratio = w["tokens"] / max_week_tok
                w["level"] = 1 if ratio < 0.22 else (2 if ratio < 0.48 else (3 if ratio < 0.78 else 4))

        return {
            "year": target_year,
            "total_cols": col_idx,
            "total_tokens": cum_tokens,
            "total_cost": round(cum_cost, 4),
            "months": month_markers,
            "cells": cells,
            "weeks": weeks_list,
        }

    def get_day_detail(
        self,
        day_str: str,
        provider_meta: dict[str, dict[str, str]] | None = None,
    ) -> dict[str, Any]:
        """Detailed single-day breakdown when user clicks a heatmap square."""
        with self._lock, self._connect() as con:
            agg = con.execute(
                """
                SELECT
                    COALESCE(SUM(total_tokens), 0) AS total_tokens,
                    COALESCE(SUM(cost_usd), 0.0) AS total_cost,
                    COALESCE(SUM(input_tokens), 0) AS input_tokens,
                    COALESCE(SUM(output_tokens), 0) AS output_tokens,
                    COALESCE(SUM(reasoning_tokens), 0) AS reasoning_tokens,
                    COALESCE(SUM(cache_read_tokens), 0) AS cache_read_tokens,
                    COALESCE(SUM(cache_write_tokens), 0) AS cache_write_tokens,
                    COALESCE(SUM(message_count), 0) AS message_count,
                    COUNT(DISTINCT CAST(timestamp / 300 AS INTEGER)) AS active_5m_buckets
                FROM usage_events
                WHERE day = ?
                """,
                (day_str,),
            ).fetchone()

            tool_rows = con.execute(
                """
                SELECT provider_id, SUM(total_tokens) AS tokens, SUM(cost_usd) AS cost, SUM(message_count) AS messages
                FROM usage_events WHERE day = ?
                GROUP BY provider_id ORDER BY tokens DESC
                """,
                (day_str,),
            ).fetchall()

            model_rows = con.execute(
                """
                SELECT model_norm, provider_id, SUM(total_tokens) AS tokens, SUM(cost_usd) AS cost
                FROM usage_events WHERE day = ?
                GROUP BY model_norm ORDER BY tokens DESC LIMIT 8
                """,
                (day_str,),
            ).fetchall()

            session_rows = con.execute(
                """
                SELECT session_id, provider_id,
                       CASE WHEN project_name = '' THEN '未分组工作区' ELSE project_name END AS project,
                       MAX(model_norm) AS model,
                       SUM(total_tokens) AS tokens,
                       SUM(cost_usd) AS cost,
                       SUM(message_count) AS messages,
                       MAX(timestamp) AS last_ts
                FROM usage_events WHERE day = ?
                GROUP BY session_id, provider_id
                ORDER BY tokens DESC, last_ts DESC
                LIMIT 10
                """,
                (day_str,),
            ).fetchall()

            hour_rows = con.execute(
                "SELECT hour, SUM(total_tokens) AS tokens FROM usage_events WHERE day = ? GROUP BY hour",
                (day_str,),
            ).fetchall()

        total_tok = int(agg["total_tokens"])
        in_side = int(agg["input_tokens"]) + int(agg["cache_read_tokens"]) + int(agg["cache_write_tokens"])
        cache_rate = round((int(agg["cache_read_tokens"]) / in_side) * 100.0, 1) if in_side > 0 else 0.0

        hour_map = {int(r["hour"]): int(r["tokens"]) for r in hour_rows}
        hourly = [{"hour": h, "label": f"{h:02d}时", "tokens": hour_map.get(h, 0)} for h in range(24)]

        dt_obj = datetime.strptime(day_str, "%Y-%m-%d")
        return {
            "date": day_str,
            "label": f"{dt_obj.year}年{dt_obj.month}月{dt_obj.day}日",
            "total_tokens": total_tok,
            "total_cost": round(float(agg["total_cost"]), 4),
            "cache_hit_rate": cache_rate,
            "message_count": int(agg["message_count"]),
            "active_minutes": int(agg["active_5m_buckets"]) * 5,
            "token_breakdown": {
                "input": int(agg["input_tokens"]),
                "output": int(agg["output_tokens"]),
                "reasoning": int(agg["reasoning_tokens"]),
                "cache_read": int(agg["cache_read_tokens"]),
                "cache_write": int(agg["cache_write_tokens"]),
            },
            "by_tool": [
                {
                    "id": r["provider_id"],
                    "name": self._provider_meta(r["provider_id"], provider_meta)["name"],
                    "color": self._provider_meta(r["provider_id"], provider_meta)["color"],
                    "tokens": int(r["tokens"]),
                    "cost": round(float(r["cost"]), 4),
                    "messages": int(r["messages"]),
                    "percent": round((int(r["tokens"]) / total_tok) * 100.0, 1) if total_tok > 0 else 0.0,
                }
                for r in tool_rows
                if int(r["tokens"]) > 0
            ],
            "by_model": [
                {
                    "model": r["model_norm"],
                    "color": self._provider_meta(r["provider_id"], provider_meta)["color"],
                    "tokens": int(r["tokens"]),
                    "cost": round(float(r["cost"]), 4),
                    "percent": round((int(r["tokens"]) / total_tok) * 100.0, 1) if total_tok > 0 else 0.0,
                }
                for r in model_rows
                if int(r["tokens"]) > 0
            ],
            "sessions": [
                {
                    "session_id": r["session_id"],
                    "provider_id": r["provider_id"],
                    "provider_name": self._provider_meta(r["provider_id"], provider_meta)["name"],
                    "color": self._provider_meta(r["provider_id"], provider_meta)["color"],
                    "project": r["project"],
                    "model": r["model"],
                    "tokens": int(r["tokens"]),
                    "cost": round(float(r["cost"]), 4),
                    "messages": int(r["messages"]),
                    "last_ts": float(r["last_ts"]),
                }
                for r in session_rows
            ],
            "hourly": hourly,
        }

    def get_provider_detail(
        self,
        provider_id: str,
        range_key: str = "today",
        provider_meta: dict[str, dict[str, str]] | None = None,
    ) -> dict[str, Any]:
        """Detailed single-provider breakdown when user clicks a tool card."""
        start_day, end_day = self._range_bounds(range_key)
        where = ["provider_id = ?"]
        params: list[Any] = [provider_id]
        if start_day:
            where.append("day >= ?")
            params.append(start_day)
        if end_day:
            where.append("day <= ?")
            params.append(end_day)
        where_sql = "WHERE " + " AND ".join(where)

        with self._lock, self._connect() as con:
            agg = con.execute(
                f"""
                SELECT
                    COALESCE(SUM(total_tokens), 0) AS total_tokens,
                    COALESCE(SUM(cost_usd), 0.0) AS total_cost,
                    COALESCE(SUM(input_tokens), 0) AS input_tokens,
                    COALESCE(SUM(output_tokens), 0) AS output_tokens,
                    COALESCE(SUM(reasoning_tokens), 0) AS reasoning_tokens,
                    COALESCE(SUM(cache_read_tokens), 0) AS cache_read_tokens,
                    COALESCE(SUM(cache_write_tokens), 0) AS cache_write_tokens,
                    COALESCE(SUM(message_count), 0) AS message_count,
                    COUNT(DISTINCT CAST(timestamp / 300 AS INTEGER)) AS active_5m_buckets
                FROM usage_events {where_sql}
                """,
                params,
            ).fetchone()

            model_rows = con.execute(
                f"""
                SELECT model_norm, SUM(total_tokens) AS tokens, SUM(cost_usd) AS cost
                FROM usage_events {where_sql}
                GROUP BY model_norm ORDER BY tokens DESC LIMIT 8
                """,
                params,
            ).fetchall()

            proj_rows = con.execute(
                f"""
                SELECT CASE WHEN project_name = '' THEN '未分组工作区' ELSE project_name END AS project,
                       SUM(total_tokens) AS tokens, SUM(cost_usd) AS cost, MAX(timestamp) AS last_ts
                FROM usage_events {where_sql}
                GROUP BY project ORDER BY tokens DESC LIMIT 8
                """,
                params,
            ).fetchall()

            # Recent sessions across all time for this provider (so detail drawer is always rich even if today=0)
            sess_rows = con.execute(
                """
                SELECT session_id,
                       CASE WHEN project_name = '' THEN '未分组工作区' ELSE project_name END AS project,
                       MAX(model_norm) AS model,
                       SUM(total_tokens) AS tokens,
                       SUM(cost_usd) AS cost,
                       SUM(message_count) AS messages,
                       MAX(timestamp) AS last_ts
                FROM usage_events
                WHERE provider_id = ?
                GROUP BY session_id
                ORDER BY last_ts DESC
                LIMIT 10
                """,
                (provider_id,),
            ).fetchall()

        total_tok = int(agg["total_tokens"])
        in_side = int(agg["input_tokens"]) + int(agg["cache_read_tokens"]) + int(agg["cache_write_tokens"])
        cache_rate = round((int(agg["cache_read_tokens"]) / in_side) * 100.0, 1) if in_side > 0 else 0.0
        meta = self._provider_meta(provider_id, provider_meta)

        return {
            "provider_id": provider_id,
            "display_name": meta["name"],
            "color": meta["color"],
            "range": range_key,
            "kpi": {
                "total_tokens": total_tok,
                "total_cost": round(float(agg["total_cost"]), 4),
                "cache_hit_rate": cache_rate,
                "message_count": int(agg["message_count"]),
                "active_minutes": int(agg["active_5m_buckets"]) * 5,
            },
            "token_breakdown": {
                "input": int(agg["input_tokens"]),
                "output": int(agg["output_tokens"]),
                "reasoning": int(agg["reasoning_tokens"]),
                "cache_read": int(agg["cache_read_tokens"]),
                "cache_write": int(agg["cache_write_tokens"]),
            },
            "by_model": [
                {
                    "model": r["model_norm"],
                    "tokens": int(r["tokens"]),
                    "cost": round(float(r["cost"]), 4),
                    "percent": round((int(r["tokens"]) / total_tok) * 100.0, 1) if total_tok > 0 else 0.0,
                }
                for r in model_rows
                if int(r["tokens"]) > 0
            ],
            "by_project": [
                {
                    "project": r["project"],
                    "tokens": int(r["tokens"]),
                    "cost": round(float(r["cost"]), 4),
                    "last_ts": float(r["last_ts"]),
                    "percent": round((int(r["tokens"]) / total_tok) * 100.0, 1) if total_tok > 0 else 0.0,
                }
                for r in proj_rows
                if int(r["tokens"]) > 0
            ],
            "recent_sessions": [
                {
                    "session_id": r["session_id"],
                    "project": r["project"],
                    "model": r["model"],
                    "tokens": int(r["tokens"]),
                    "cost": round(float(r["cost"]), 4),
                    "messages": int(r["messages"]),
                    "last_ts": float(r["last_ts"]),
                }
                for r in sess_rows
            ],
        }

    def get_trends(
        self,
        window: str = "30d",
        group_by: str = "tool",
        provider_meta: dict[str, dict[str, str]] | None = None,
    ) -> dict[str, Any]:
        today = datetime.now().date()
        start_day, end_day = self._range_bounds(window)

        with self._lock, self._connect() as con:
            if not start_day:
                first_row = con.execute("SELECT MIN(day) AS d FROM usage_events").fetchone()
                if first_row and first_row["d"]:
                    start_date = datetime.strptime(first_row["d"], "%Y-%m-%d").date()
                else:
                    start_date = today - timedelta(days=29)
            else:
                start_date = datetime.strptime(start_day, "%Y-%m-%d").date()
            end_date = today

            rows = con.execute(
                """
                SELECT day, hour, provider_id, model_norm,
                       SUM(total_tokens) AS tokens,
                       SUM(cost_usd) AS cost
                FROM usage_events
                WHERE day >= ? AND day <= ?
                GROUP BY day, hour, provider_id, model_norm
                """,
                (start_date.strftime("%Y-%m-%d"), end_date.strftime("%Y-%m-%d")),
            ).fetchall()

        day_total_tokens: dict[str, int] = defaultdict(int)
        day_total_cost: dict[str, float] = defaultdict(float)
        day_tool_tokens: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
        day_tool_cost: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
        day_model_tokens: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
        day_model_cost: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
        day_hourly_tokens: dict[str, dict[int, int]] = defaultdict(lambda: defaultdict(int))
        day_hourly_cost: dict[str, dict[int, float]] = defaultdict(lambda: defaultdict(float))

        total_by_tool: dict[str, int] = defaultdict(int)
        cost_by_tool: dict[str, float] = defaultdict(float)
        total_by_model: dict[str, int] = defaultdict(int)
        cost_by_model: dict[str, float] = defaultdict(float)
        model_provider: dict[str, str] = {}

        for r in rows:
            d = r["day"]
            hr = int(r["hour"])
            pid = r["provider_id"]
            m = r["model_norm"]
            tok = int(r["tokens"])
            cost = float(r["cost"])

            day_total_tokens[d] += tok
            day_total_cost[d] += cost
            day_tool_tokens[d][pid] += tok
            day_tool_cost[d][pid] += cost
            day_model_tokens[d][m] += tok
            day_model_cost[d][m] += cost
            day_hourly_tokens[d][hr] += tok
            day_hourly_cost[d][hr] += cost

            total_by_tool[pid] += tok
            cost_by_tool[pid] += cost
            total_by_model[m] += tok
            cost_by_model[m] += cost
            model_provider.setdefault(m, pid)

        # Build continuous calendar series (so empty days show cleanly as "无记录" on hover)
        series = []
        cur = start_date
        prev_close_tok = 0
        prev_close_cost = 0.0
        while cur <= end_date:
            d_str = cur.strftime("%Y-%m-%d")
            label = f"{cur.month}/{cur.day}"
            tok = day_total_tokens.get(d_str, 0)
            cost = round(day_total_cost.get(d_str, 0.0), 4)

            if group_by == "model":
                seg_tok = dict(day_model_tokens.get(d_str, {}))
                seg_cost = {k: round(v, 4) for k, v in day_model_cost.get(d_str, {}).items()}
            else:
                seg_tok = dict(day_tool_tokens.get(d_str, {}))
                seg_cost = {k: round(v, 4) for k, v in day_tool_cost.get(d_str, {}).items()}

            # K-line OHLC derived from previous close, current day close, and intraday peak volatility
            hr_vals = list(day_hourly_tokens.get(d_str, {}).values())
            spread_tok = max(hr_vals) if hr_vals else 0
            k_open_t = prev_close_tok
            k_close_t = tok
            k_high_t = max(k_open_t, k_close_t) + int(spread_tok * 0.25)
            k_low_t = max(0, min(k_open_t, k_close_t) - int(spread_tok * 0.15))

            hr_cvals = list(day_hourly_cost.get(d_str, {}).values())
            spread_c = max(hr_cvals) if hr_cvals else 0.0
            k_open_c = prev_close_cost
            k_close_c = cost
            k_high_c = round(max(k_open_c, k_close_c) + spread_c * 0.25, 4)
            k_low_c = round(max(0.0, min(k_open_c, k_close_c) - spread_c * 0.15), 4)

            series.append(
                {
                    "date": d_str,
                    "label": label,
                    "tokens": tok,
                    "cost": cost,
                    "segments_tokens": seg_tok,
                    "segments_cost": seg_cost,
                    "kline_tokens": {"open": k_open_t, "high": k_high_t, "low": k_low_t, "close": k_close_t},
                    "kline_cost": {"open": k_open_c, "high": k_high_c, "low": k_low_c, "close": k_close_c},
                }
            )
            if tok > 0:
                prev_close_tok = tok
                prev_close_cost = cost
            cur += timedelta(days=1)

        # Build legend items
        grand_tokens = sum(day_total_tokens.values())
        grand_cost = sum(day_total_cost.values())
        legend = []
        if group_by == "model":
            palette = ["#7aa2ff", "#5fc4b8", "#a78bfa", "#e29578", "#67b8e3", "#f5b14c"]
            for idx, (m, tok) in enumerate(sorted(total_by_model.items(), key=lambda x: x[1], reverse=True)):
                pid = model_provider.get(m, "")
                meta = self._provider_meta(pid, provider_meta)
                col = meta["color"] if idx < 3 else palette[idx % len(palette)]
                legend.append(
                    {
                        "key": m,
                        "label": m,
                        "color": col,
                        "tokens": tok,
                        "cost": round(cost_by_model[m], 4),
                        "percent": round((tok / grand_tokens) * 100.0, 1) if grand_tokens > 0 else 0.0,
                        "cost_percent": round((cost_by_model[m] / grand_cost) * 100.0, 1) if grand_cost > 0 else 0.0,
                    }
                )
        else:
            # Always keep standard order/presence for registered tools
            tool_keys = sorted(
                set(total_by_tool.keys()) | set(PROVIDER_META.keys()),
                key=lambda k: total_by_tool.get(k, 0),
                reverse=True,
            )
            for pid in tool_keys:
                tok = total_by_tool.get(pid, 0)
                c = round(cost_by_tool.get(pid, 0.0), 4)
                meta = self._provider_meta(pid, provider_meta)
                legend.append(
                    {
                        "key": pid,
                        "label": pid,
                        "name": meta["name"],
                        "color": meta["color"],
                        "tokens": tok,
                        "cost": c,
                        "percent": round((tok / grand_tokens) * 100.0, 1) if grand_tokens > 0 else 0.0,
                        "cost_percent": round((c / grand_cost) * 100.0, 1) if grand_cost > 0 else 0.0,
                    }
                )

        # Build 每日明细 (active days sorted newest first, with 环比)
        active_days_asc = [s for s in series if s["tokens"] > 0]
        breakdown = []
        for idx, item in enumerate(active_days_asc):
            d_str = item["date"]
            tools_today = day_tool_tokens.get(d_str, {})
            primary_pid = max(tools_today.items(), key=lambda x: x[1])[0] if tools_today else "antigravity"
            meta = self._provider_meta(primary_pid, provider_meta)

            wow_pct: int | None = None
            if idx > 0:
                prev_tok = active_days_asc[idx - 1]["tokens"]
                if prev_tok > 0:
                    wow_pct = int(round(((item["tokens"] - prev_tok) / prev_tok) * 100.0))

            breakdown.append(
                {
                    "date": d_str,
                    "label": item["label"],
                    "primary_tool_id": primary_pid,
                    "primary_tool_name": meta["name"],
                    "primary_tool_color": meta["color"],
                    "tokens": item["tokens"],
                    "cost": item["cost"],
                    "wow_percent": wow_pct,
                }
            )
        breakdown.reverse()

        return {
            "window": window,
            "group_by": group_by,
            "active_days_count": len(breakdown),
            "series": series,
            "legend": legend,
            "daily_breakdown": breakdown,
        }

    def get_project_analytics(
        self,
        range_key: str = "30d",
        aliases: dict[str, str] | None = None,
        provider_meta: dict[str, dict[str, str]] | None = None,
    ) -> dict[str, Any]:
        """Project/repo dimension analytics supporting multi-path alias merging."""
        start_day, end_day = self._range_bounds(range_key)
        where = []
        params: list[Any] = []
        if start_day:
            where.append("day >= ?")
            params.append(start_day)
        if end_day:
            where.append("day <= ?")
            params.append(end_day)
        where_sql = ("WHERE " + " AND ".join(where)) if where else ""
        alias_map = {str(k).strip(): str(v).strip() for k, v in (aliases or {}).items() if str(k).strip() and str(v).strip()}

        with self._lock, self._connect() as con:
            rows = con.execute(
                f"""
                SELECT
                    CASE WHEN project_name = '' THEN '未分组工作区' ELSE project_name END AS raw_project,
                    provider_id,
                    model_norm,
                    COUNT(DISTINCT session_id) AS sessions,
                    COALESCE(SUM(input_tokens), 0) AS input_tokens,
                    COALESCE(SUM(output_tokens), 0) AS output_tokens,
                    COALESCE(SUM(cache_read_tokens), 0) AS cache_read_tokens,
                    COALESCE(SUM(cache_write_tokens), 0) AS cache_write_tokens,
                    COALESCE(SUM(total_tokens), 0) AS total_tokens,
                    COALESCE(SUM(cost_usd), 0.0) AS cost_usd,
                    COALESCE(SUM(cache_savings_usd), 0.0) AS cache_savings_usd,
                    COALESCE(SUM(message_count), 0) AS message_count,
                    MAX(timestamp) AS last_active_at
                FROM usage_events
                {where_sql}
                GROUP BY raw_project, provider_id, model_norm
                """,
                params,
            ).fetchall()

        buckets: dict[str, dict[str, Any]] = {}
        raw_names_all: set[str] = set()
        for r in rows:
            raw_proj = str(r["raw_project"])
            raw_names_all.add(raw_proj)
            canon = alias_map.get(raw_proj, raw_proj)
            b = buckets.get(canon)
            if b is None:
                b = {
                    "project": canon,
                    "raw_names": set(),
                    "providers": set(),
                    "models": defaultdict(int),
                    "sessions": 0,
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "cache_read_tokens": 0,
                    "cache_write_tokens": 0,
                    "tokens": 0,
                    "cost_usd": 0.0,
                    "cache_savings_usd": 0.0,
                    "messages": 0,
                    "last_active_at": 0.0,
                }
                buckets[canon] = b
            b["raw_names"].add(raw_proj)
            b["providers"].add(str(r["provider_id"]))
            tok = int(r["total_tokens"] or 0)
            b["models"][str(r["model_norm"])] += tok
            b["sessions"] += int(r["sessions"] or 0)
            b["input_tokens"] += int(r["input_tokens"] or 0)
            b["output_tokens"] += int(r["output_tokens"] or 0)
            b["cache_read_tokens"] += int(r["cache_read_tokens"] or 0)
            b["cache_write_tokens"] += int(r["cache_write_tokens"] or 0)
            b["tokens"] += tok
            b["cost_usd"] += float(r["cost_usd"] or 0.0)
            b["cache_savings_usd"] += float(r["cache_savings_usd"] or 0.0)
            b["messages"] += int(r["message_count"] or 0)
            b["last_active_at"] = max(b["last_active_at"], float(r["last_active_at"] or 0.0))

        grand_tokens = sum(b["tokens"] for b in buckets.values())
        grand_cost = round(sum(b["cost_usd"] for b in buckets.values()), 4)
        grand_savings = round(sum(b["cache_savings_usd"] for b in buckets.values()), 4)

        items: list[dict[str, Any]] = []
        for b in sorted(buckets.values(), key=lambda x: (x["tokens"], x["cost_usd"]), reverse=True):
            if b["tokens"] <= 0 and b["messages"] <= 0:
                continue
            in_side = b["input_tokens"] + b["cache_read_tokens"] + b["cache_write_tokens"]
            hit_rate = round((b["cache_read_tokens"] / in_side) * 100.0, 1) if in_side > 0 else 0.0
            top_model = max(b["models"].items(), key=lambda kv: kv[1])[0] if b["models"] else "—"
            prov_list = [
                {"id": pid, **self._provider_meta(pid, provider_meta)}
                for pid in sorted(b["providers"])
            ]
            items.append(
                {
                    "project": b["project"],
                    "raw_names": sorted(b["raw_names"]),
                    "merged_count": len(b["raw_names"]),
                    "tokens": b["tokens"],
                    "share_percent": round((b["tokens"] / grand_tokens) * 100.0, 1) if grand_tokens > 0 else 0.0,
                    "input_tokens": b["input_tokens"],
                    "output_tokens": b["output_tokens"],
                    "cache_read_tokens": b["cache_read_tokens"],
                    "cache_hit_rate": hit_rate,
                    "cost_usd": round(b["cost_usd"], 4),
                    "cache_savings_usd": round(b["cache_savings_usd"], 4),
                    "sessions": b["sessions"],
                    "messages": b["messages"],
                    "top_model": top_model,
                    "providers": prov_list,
                    "last_active_at": b["last_active_at"],
                }
            )

        return {
            "range": range_key,
            "summary": {
                "project_count": len(items),
                "total_tokens": grand_tokens,
                "total_cost": grand_cost,
                "cache_savings": grand_savings,
                "alias_count": len(alias_map),
            },
            "aliases": alias_map,
            "raw_projects": sorted(raw_names_all),
            "projects": items,
        }

    def get_heatmap(self, weeks: int = 20) -> list[dict[str, Any]]:
        today = datetime.now().date()
        total_days = weeks * 7
        start_date = today - timedelta(days=total_days - 1)
        with self._lock, self._connect() as con:
            rows = con.execute(
                """
                SELECT day, SUM(total_tokens) AS tokens, SUM(cost_usd) AS cost
                FROM daily_summary
                WHERE day >= ? AND day <= ?
                GROUP BY day
                """,
                (start_date.strftime("%Y-%m-%d"), today.strftime("%Y-%m-%d")),
            ).fetchall()
        day_map = {r["day"]: (int(r["tokens"]), round(float(r["cost"]), 4)) for r in rows}
        max_tok = max((v[0] for v in day_map.values()), default=0)

        out = []
        cur = start_date
        while cur <= today:
            d_str = cur.strftime("%Y-%m-%d")
            tok, cost = day_map.get(d_str, (0, 0.0))
            if tok <= 0 or max_tok <= 0:
                level = 0
            else:
                ratio = tok / max_tok
                level = 1 if ratio < 0.25 else (2 if ratio < 0.5 else (3 if ratio < 0.8 else 4))
            out.append(
                {
                    "date": d_str,
                    "label": f"{cur.month}/{cur.day}",
                    "tokens": tok,
                    "cost": cost,
                    "level": level,
                }
            )
            cur += timedelta(days=1)
        return out

    @staticmethod
    def _compute_streak(days_desc: list[str]) -> int:
        if not days_desc:
            return 0
        day_set = set(days_desc)
        today = datetime.now().date()
        cur = today
        if cur.strftime("%Y-%m-%d") not in day_set:
            cur = today - timedelta(days=1)
            if cur.strftime("%Y-%m-%d") not in day_set:
                return 0
        streak = 0
        while cur.strftime("%Y-%m-%d") in day_set:
            streak += 1
            cur -= timedelta(days=1)
        return streak

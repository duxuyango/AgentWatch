from __future__ import annotations

import asyncio
import json
import platform
import subprocess
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

import psutil


_PROC_CACHE_LOCK = threading.Lock()
_PROC_CACHE_TS = 0.0
_PROC_NAMES: set[str] = set()
_NODE_CMDLINES: list[str] = []


def _refresh_proc_cache() -> None:
    global _PROC_CACHE_TS, _PROC_NAMES, _NODE_CMDLINES
    now = time.monotonic()
    if (now - _PROC_CACHE_TS) < 4.0:
        return
    names: set[str] = set()
    node_cmds: list[str] = []
    try:
        for proc in psutil.process_iter(["name"]):
            n = (proc.info.get("name") or "").lower()
            if not n:
                continue
            names.add(n)
            if n in ("node.exe", "node"):
                try:
                    cmd = " ".join(proc.cmdline()).lower()
                    if cmd:
                        node_cmds.append(cmd)
                except Exception:
                    pass
    except Exception:
        pass
    _PROC_NAMES = names
    _NODE_CMDLINES = node_cmds
    _PROC_CACHE_TS = now


def parse_iso_timestamp(val: Any) -> float:
    if isinstance(val, (int, float)):
        v = float(val)
        return v / 1000.0 if v > 1e12 else v
    if not isinstance(val, str) or not val.strip():
        return 0.0
    s = val.strip()
    try:
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except Exception:
        return 0.0


def project_name_from_path(raw: str) -> str:
    if not raw:
        return ""
    s = raw.strip()
    if s.startswith("file://"):
        parsed = urlparse(s)
        s = unquote(parsed.path or "")
        if len(s) >= 3 and s[0] == "/" and s[2] == ":":
            s = s[1:]
    try:
        name = Path(s.replace("\\", "/")).name
        return name or s
    except Exception:
        return s


def extract_json_path(data: Any, path: str) -> Any:
    cur = data
    for part in (path or "").split("."):
        part = part.strip()
        if not part:
            continue
        if isinstance(cur, dict):
            cur = cur.get(part)
        elif isinstance(cur, list):
            try:
                cur = cur[int(part)]
            except Exception:
                return None
        else:
            return None
    return cur


def is_process_running(keywords: list[str]) -> bool:
    kws = [k.lower() for k in keywords]
    with _PROC_CACHE_LOCK:
        _refresh_proc_cache()
        names = _PROC_NAMES
        node_cmds = _NODE_CMDLINES
    for n in names:
        if any(k in n for k in kws):
            return True
    for cmd in node_cmds:
        if any(k in cmd for k in kws):
            return True
    return False


async def run_quota_json_command(command: str, timeout: float = 10.0) -> dict[str, Any] | None:
    if not command.strip():
        return None

    def _exec() -> dict[str, Any] | None:
        win_kw = (
            {"creationflags": subprocess.CREATE_NO_WINDOW}
            if platform.system() == "Windows" and hasattr(subprocess, "CREATE_NO_WINDOW")
            else {}
        )
        proc = subprocess.run(
            command,
            shell=True,
            capture_output=True,
            text=True,
            timeout=timeout,
            **win_kw,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return None
        return json.loads(proc.stdout.strip())

    return await asyncio.to_thread(_exec)


def format_reset_countdown(reset_ts: float | None, now: float) -> str:
    if not reset_ts or reset_ts <= now:
        return ""
    secs = int(reset_ts - now)
    days, rem = divmod(secs, 86400)
    hrs, rem = divmod(rem, 3600)
    mins = rem // 60
    if days > 0:
        return f"{days}d {hrs}h 后重置"
    if hrs > 0:
        return f"{hrs}h {mins}m 后重置"
    return f"{max(1, mins)}m 后重置"

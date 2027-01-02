from __future__ import annotations

import io
import json
import os
import platform
import re
import sys
import time
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

from .config import ConfigManager, get_project_root
from .ledger import MetricsLedger
from .secrets import DPAPI_PREFIX, KEYCHAIN_PREFIX, get_secret_storage_backend

_WIN_USER_RE = re.compile(r"[A-Za-z]:\\Users\\[^\\/\s\"']+", re.IGNORECASE)
_MAC_USER_RE = re.compile(r"/Users/[^/\s\"']+")
_LINUX_USER_RE = re.compile(r"/home/[^/\s\"']+")
_SECRET_TOKEN_RE = re.compile(
    r"(?:sk-[A-Za-z0-9_\-]{12,}|gh[pou]_[A-Za-z0-9_]{12,}|Bearer\s+[A-Za-z0-9._\-]{10,}|dpapi:[A-Za-z0-9+/=]{12,}|keychain:[A-Za-z0-9._\-]+)",
    re.IGNORECASE,
)
_WEBHOOK_URL_RE = re.compile(r"https?://[^\s\"']*(?:hook|webhook|bot[0-9]+|sctapi|bark|send)[^\s\"']*", re.IGNORECASE)


def scrub_sensitive_text(text: str) -> str:
    """Scrub OS usernames, home paths, API tokens, and webhook URLs from diagnostic text."""
    if not text:
        return ""
    s = str(text)
    home_str = str(Path.home())
    if home_str and len(home_str) > 3:
        s = s.replace(home_str, "<USER_HOME>")
        s = s.replace(home_str.replace("\\", "/"), "<USER_HOME>")
    user_name = os.environ.get("USERNAME") or os.environ.get("USER") or ""
    s = _WIN_USER_RE.sub(r"<USER_HOME>", s)
    s = _MAC_USER_RE.sub("<USER_HOME>", s)
    s = _LINUX_USER_RE.sub("<USER_HOME>", s)
    s = _SECRET_TOKEN_RE.sub("<REDACTED_SECRET>", s)
    s = _WEBHOOK_URL_RE.sub("<REDACTED_WEBHOOK_URL>", s)
    if user_name and len(user_name) >= 3:
        s = re.sub(rf"\b{re.escape(user_name)}\b", "<USER>", s, flags=re.IGNORECASE)
    return s


def _sanitize_obj(obj: Any) -> Any:
    if isinstance(obj, dict):
        out: dict[str, Any] = {}
        for k, v in obj.items():
            kl = str(k).lower()
            if any(tok in kl for tok in ("api_key", "token", "secret", "password", "webhook_url", "header_value", "chat_id")):
                out[k] = "<REDACTED>" if v else ""
            else:
                out[k] = _sanitize_obj(v)
        return out
    if isinstance(obj, list):
        return [_sanitize_obj(x) for x in obj]
    if isinstance(obj, str):
        if obj.startswith(DPAPI_PREFIX) or obj.startswith(KEYCHAIN_PREFIX):
            return "<REDACTED_ENCRYPTED>"
        return scrub_sensitive_text(obj)
    return obj


def export_diagnostics_zip(
    config_manager: ConfigManager,
    ledger: MetricsLedger,
    activities: dict[str, Any] | None = None,
    quotas: dict[str, Any] | None = None,
    app_version: str = "1.2.0",
) -> tuple[bytes, str]:
    """Generate a privacy-scrubbed diagnostic bundle (.zip) safe to attach to GitHub Issues."""
    now = time.time()
    cfg_raw = config_manager.config.model_dump(mode="json")
    cfg_clean = _sanitize_obj(cfg_raw)

    sys_info = {
        "app": "AgentWatch",
        "version": app_version,
        "exported_at": datetime.now().isoformat(),
        "os": platform.system(),
        "os_release": platform.release(),
        "machine": platform.machine(),
        "python_version": sys.version.split()[0],
        "frozen": bool(getattr(sys, "frozen", False)),
        "secret_storage_backend": get_secret_storage_backend(),
        "enabled_providers": cfg_raw.get("enabled_providers", []),
        "poll_intervals": {
            "activity_poll_seconds": cfg_raw.get("activity_poll_seconds"),
            "quota_poll_seconds": cfg_raw.get("quota_poll_seconds"),
            "history_scan_seconds": cfg_raw.get("history_scan_seconds"),
        },
        "table_stats": ledger.get_table_stats(),
    }

    # Provider health without personal titles or project paths
    prov_health: dict[str, Any] = {}
    for pid, snap in (activities or {}).items():
        d = snap.model_dump() if hasattr(snap, "model_dump") else dict(snap)
        prov_health[pid] = {
            "status": d.get("status"),
            "waiting_reason": d.get("waiting_reason"),
            "is_stalled": bool(d.get("is_stalled")),
            "live_tps": d.get("live_tps"),
            "active_task_count": len(d.get("active_tasks") or []),
            "recent_task_count": len(d.get("recent_tasks") or []),
            "context_percent": d.get("context_percent"),
            "updated_age_sec": round(max(0.0, now - float(d.get("updated_at") or now)), 1),
            "error": scrub_sensitive_text(str(d.get("error") or "")) or None,
        }

    quota_health: dict[str, Any] = {}
    for pid, q in (quotas or {}).items():
        qd = q.model_dump() if hasattr(q, "model_dump") else dict(q)
        quota_health[pid] = {
            "source_id": qd.get("source_id"),
            "source_label": qd.get("source_label"),
            "observed_age_sec": round(max(0.0, now - float(qd["observed_at"])), 1) if qd.get("observed_at") else None,
            "error": scrub_sensitive_text(str(qd.get("error") or "")) or None,
            "buckets": [
                {
                    "id": b.get("id"),
                    "remaining_percent": b.get("remaining_percent"),
                    "is_stale": b.get("is_stale"),
                    "is_warning": b.get("is_warning"),
                }
                for b in (qd.get("buckets") or [])
            ],
        }

    cursors_clean = [
        {
            "provider_id": c.provider_id,
            "file_name": Path(c.path).name,
            "offset": c.offset,
            "file_size": c.file_size,
            "has_tur": c.has_tur,
            "line_count": c.line_count,
        }
        for c in list(ledger.get_file_cursors().values())[:50]
    ]

    telemetry_health = {
        "providers": prov_health,
        "quotas": quota_health,
        "file_cursors_sample": cursors_clean,
    }

    guard_events = _sanitize_obj(ledger.get_guard_events(limit=50))

    # Optional redacted log tail
    log_tail = ""
    for candidate in (config_manager.data_dir / "agentwatch.log", get_project_root() / "data" / "agentwatch.log"):
        if candidate.exists():
            try:
                lines = candidate.read_text(encoding="utf-8", errors="ignore").splitlines()[-300:]
                log_tail = scrub_sensitive_text("\n".join(lines))
                break
            except Exception:
                pass

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("system.json", json.dumps(sys_info, ensure_ascii=False, indent=2))
        zf.writestr("config_sanitized.json", json.dumps(cfg_clean, ensure_ascii=False, indent=2))
        zf.writestr("telemetry_health.json", json.dumps(telemetry_health, ensure_ascii=False, indent=2))
        zf.writestr("guard_events.json", json.dumps(guard_events, ensure_ascii=False, indent=2))
        zf.writestr("recent_logs.txt", log_tail or "(no local log file found)\n")

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    return buf.getvalue(), f"AgentWatch-diagnostics-{stamp}.zip"

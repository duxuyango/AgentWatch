from __future__ import annotations

import io
import json
import sqlite3
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from .config import ConfigManager
from .ledger import MetricsLedger
from .models import AppConfig

MAX_BACKUP_BYTES = 100 * 1024 * 1024  # 100 MB safety ceiling
SQLITE_MAGIC = b"SQLite format 3\x00"


def _sanitize_config_dict(cfg_dict: dict[str, Any]) -> dict[str, Any]:
    out = json.loads(json.dumps(cfg_dict))
    if isinstance(out.get("dsh_quota"), dict):
        out["dsh_quota"]["api_key"] = ""
        out["dsh_quota"]["custom_http_header_value"] = ""
    if isinstance(out.get("notifications"), dict):
        out["notifications"]["webhook_url"] = ""
        out["notifications"]["telegram_chat_id"] = ""
    if isinstance(out.get("shutdown"), dict):
        out["shutdown"]["enabled"] = False
    return out


def export_backup_zip(
    project_root: Path,
    config_manager: ConfigManager,
    ledger: MetricsLedger,
    sanitize_secrets: bool = True,
) -> tuple[bytes, str]:
    """Create a portable ZIP bundle of config.yaml, pricing.yaml, and a WAL-safe metrics.db snapshot."""
    cfg_data = config_manager.config.model_dump(mode="json")
    if sanitize_secrets:
        cfg_data = _sanitize_config_dict(cfg_data)
    elif isinstance(cfg_data.get("shutdown"), dict):
        cfg_data["shutdown"]["enabled"] = False

    buf = io.BytesIO()
    manifest = {
        "app": "AgentWatch",
        "format_version": 1,
        "exported_at": datetime.now().isoformat(),
        "sanitized": bool(sanitize_secrets),
    }

    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        zf.writestr("config.yaml", yaml.safe_dump(cfg_data, allow_unicode=True, sort_keys=False))

        pricing_path = project_root / "pricing.yaml"
        if pricing_path.exists():
            zf.write(pricing_path, arcname="pricing.yaml")

        # Online consistent SQLite snapshot (safe even with active WAL writers)
        if ledger.db_path.exists():
            with tempfile.TemporaryDirectory() as tmpdir:
                snap_db = Path(tmpdir) / "metrics.db"
                with ledger._lock:
                    src = sqlite3.connect(str(ledger.db_path), timeout=10.0)
                    dst = sqlite3.connect(str(snap_db))
                    try:
                        src.backup(dst)
                    finally:
                        dst.close()
                        src.close()
                zf.write(snap_db, arcname="metrics.db")

    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    suffix = "-sanitized" if sanitize_secrets else ""
    return buf.getvalue(), f"agentwatch-backup-{stamp}{suffix}.zip"


def restore_backup_zip(
    zip_bytes: bytes,
    project_root: Path,
    config_manager: ConfigManager,
    ledger: MetricsLedger,
) -> dict[str, Any]:
    """Validate and atomically restore AgentWatch config, pricing, and SQLite ledger from ZIP."""
    if not zip_bytes:
        raise ValueError("备份文件为空")
    if len(zip_bytes) > MAX_BACKUP_BYTES:
        raise ValueError("备份文件超过 100MB 限制")

    restored_files: list[str] = []
    with zipfile.ZipFile(io.BytesIO(zip_bytes), mode="r") as zf:
        names = set()
        for info in zf.infolist():
            norm = info.filename.replace("\\", "/")
            if norm.startswith("/") or ".." in norm.split("/"):
                raise ValueError(f"检测到非法路径: {info.filename}")
            if info.file_size > MAX_BACKUP_BYTES:
                raise ValueError(f"压缩包内文件过大: {info.filename}")
            names.add(norm)

        if not ({"config.yaml", "metrics.db", "pricing.yaml"} & names):
            raise ValueError("压缩包内未找到 config.yaml、pricing.yaml 或 metrics.db")

        # 1. Validate & restore config.yaml (always forcing shutdown.enabled = False)
        if "config.yaml" in names:
            raw_cfg = yaml.safe_load(zf.read("config.yaml").decode("utf-8")) or {}
            validated = AppConfig.model_validate(raw_cfg)
            validated.shutdown.enabled = False
            dump_data = validated.model_dump(mode="json")
            config_manager.config_path.parent.mkdir(parents=True, exist_ok=True)
            config_manager.config_path.write_text(
                yaml.safe_dump(dump_data, allow_unicode=True, sort_keys=False),
                encoding="utf-8",
            )
            config_manager.reload()
            restored_files.append("config.yaml")

        # 2. Validate & restore pricing.yaml
        if "pricing.yaml" in names:
            raw_pricing = zf.read("pricing.yaml").decode("utf-8")
            yaml.safe_load(raw_pricing)  # Syntax check
            (project_root / "pricing.yaml").write_text(raw_pricing, encoding="utf-8")
            ledger.pricing.reload()
            restored_files.append("pricing.yaml")

        # 3. Validate & atomically restore metrics.db using SQLite backup API
        if "metrics.db" in names:
            db_bytes = zf.read("metrics.db")
            if not db_bytes.startswith(SQLITE_MAGIC):
                raise ValueError("metrics.db 不是有效的 SQLite 数据库文件")
            with tempfile.TemporaryDirectory() as tmpdir:
                tmp_db = Path(tmpdir) / "restore.db"
                tmp_db.write_bytes(db_bytes)
                # Verify integrity & expected table before replacing live DB
                chk = sqlite3.connect(str(tmp_db))
                try:
                    tables = {
                        r[0]
                        for r in chk.execute(
                            "SELECT name FROM sqlite_master WHERE type='table'"
                        ).fetchall()
                    }
                    if "usage_events" not in tables:
                        raise ValueError("metrics.db 缺少 usage_events 表")
                finally:
                    chk.close()

                with ledger._lock:
                    src = sqlite3.connect(str(tmp_db))
                    dst = sqlite3.connect(str(ledger.db_path), timeout=10.0)
                    try:
                        src.backup(dst)
                    finally:
                        dst.close()
                        src.close()
                ledger._init_db()
            restored_files.append("metrics.db")

    return {
        "ok": True,
        "restored": restored_files,
        "message": "已恢复：" + "、".join(restored_files),
    }

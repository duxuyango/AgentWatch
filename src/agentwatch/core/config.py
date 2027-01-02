from __future__ import annotations

import os
import platform
import sys
import threading
from pathlib import Path
from typing import Any

import yaml

from .models import AppConfig
from .secrets import protect_config_dict, unprotect_config_dict


def get_resource_root() -> Path:
    """Resolve bundled read-only resources (PyInstaller _MEIPASS or editable source root)."""
    meipass = getattr(sys, "_MEIPASS", None)
    if getattr(sys, "frozen", False) and meipass:
        return Path(meipass)
    here = Path(__file__).resolve()
    candidate = here.parents[3]
    if (candidate / "pyproject.toml").exists():
        return candidate
    return Path.cwd()


def get_project_root() -> Path:
    """Resolve writable app root (D:\\AgentWatch in dev, or executable / AppSupport dir when frozen)."""
    env_root = os.environ.get("AGENTWATCH_HOME", "").strip()
    if env_root:
        p = Path(env_root).expanduser()
        p.mkdir(parents=True, exist_ok=True)
        return p
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        # On macOS inside .app/Contents/MacOS, store writable data in ~/Library/Application Support/AgentWatch
        if platform.system() == "Darwin" and ".app/Contents/" in exe_dir.as_posix():
            app_sup = Path.home() / "Library" / "Application Support" / "AgentWatch"
            app_sup.mkdir(parents=True, exist_ok=True)
            return app_sup
        return exe_dir
    here = Path(__file__).resolve()
    # src/agentwatch/core/config.py -> project root is 4 levels up
    candidate = here.parents[3]
    if (candidate / "pyproject.toml").exists():
        return candidate
    return Path.cwd()


class ConfigManager:
    """Thread-safe YAML configuration store with safe shutdown default."""

    def __init__(self, config_path: Path | None = None) -> None:
        root = get_project_root()
        self.data_dir = root / "data"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.config_path = config_path or (self.data_dir / "config.yaml")
        self._lock = threading.RLock()
        self._config = self._load()

    def _load(self) -> AppConfig:
        if self.config_path.exists():
            try:
                raw = yaml.safe_load(self.config_path.read_text(encoding="utf-8")) or {}
                if isinstance(raw, dict):
                    raw = unprotect_config_dict(raw)
                cfg = AppConfig.model_validate(raw)
                # Safety invariant: never arm auto-shutdown automatically on cold start
                cfg.shutdown.enabled = False
                return cfg
            except Exception:
                pass
        cfg = AppConfig()
        self._save_unlocked(cfg)
        return cfg

    def _save_unlocked(self, cfg: AppConfig) -> None:
        dump_data = protect_config_dict(cfg.model_dump(mode="json"))
        # Persist shutdown.enabled as False so reboot never causes surprise shutdown
        if "shutdown" in dump_data:
            dump_data["shutdown"]["enabled"] = False
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        self.config_path.write_text(
            yaml.safe_dump(dump_data, allow_unicode=True, sort_keys=False),
            encoding="utf-8",
        )

    @property
    def config(self) -> AppConfig:
        with self._lock:
            return self._config.model_copy(deep=True)

    def update(self, patch: dict[str, Any]) -> AppConfig:
        with self._lock:
            current = self._config.model_dump()
            merged = _deep_merge(current, patch)
            new_cfg = AppConfig.model_validate(merged)
            self._config = new_cfg
            self._save_unlocked(new_cfg)
            return self._config.model_copy(deep=True)

    def reload(self) -> AppConfig:
        """Re-read config.yaml from disk (used after backup restore)."""
        with self._lock:
            self._config = self._load()
            return self._config.model_copy(deep=True)


def _deep_merge(base: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for k, v in patch.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out

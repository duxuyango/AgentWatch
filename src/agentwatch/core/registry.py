from __future__ import annotations

import importlib.util
import logging
from pathlib import Path
from typing import Any

from .config import get_project_root
from .interfaces import BaseAction, BaseProvider

logger = logging.getLogger(__name__)


class PluginRegistry:
    """Manages built-in and dynamically discovered external providers & actions."""

    def __init__(self, external_dir: Path | None = None) -> None:
        self._providers: dict[str, BaseProvider] = {}
        self._actions: dict[str, BaseAction] = {}
        self.external_dir = external_dir or (get_project_root() / "plugins")
        self.loaded_external_files: list[str] = []

    def register_provider(self, provider: BaseProvider) -> None:
        self._providers[provider.id] = provider

    def register_action(self, action: BaseAction) -> None:
        self._actions[action.id] = action

    def get_provider(self, provider_id: str) -> BaseProvider | None:
        return self._providers.get(provider_id)

    def list_providers(self) -> list[BaseProvider]:
        return list(self._providers.values())

    def get_action(self, action_id: str) -> BaseAction | None:
        return self._actions.get(action_id)

    def list_actions(self) -> list[BaseAction]:
        return list(self._actions.values())

    def discover_external(self, config: Any = None) -> list[str]:
        """Auto-load any .py plugin inside D:\\AgentWatch\\plugins exposing register(registry, config)."""
        loaded: list[str] = []
        if not self.external_dir.exists():
            return loaded
        for py_file in sorted(self.external_dir.glob("*.py")):
            if py_file.name.startswith("_"):
                continue
            try:
                spec = importlib.util.spec_from_file_location(f"agentwatch_ext_{py_file.stem}", py_file)
                if spec is None or spec.loader is None:
                    continue
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                reg_fn = getattr(mod, "register", None)
                if callable(reg_fn):
                    reg_fn(self, config)
                    loaded.append(py_file.name)
            except Exception as exc:
                logger.warning("Failed loading external plugin %s: %s", py_file.name, exc)
        self.loaded_external_files = loaded
        return loaded

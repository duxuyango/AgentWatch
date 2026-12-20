from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from .models import (
    ActivitySnapshot,
    AppConfig,
    QuotaSnapshot,
    QuotaSourceOption,
    UsageEvent,
)


class BaseProvider(ABC):
    """Extensible plugin interface for any AI coding tool or monitored workload."""

    id: str = "base"
    display_name: str = "Base Provider"
    color: str = "#438bff"

    @abstractmethod
    async def probe_activity(self) -> ActivitySnapshot:
        """Return current running/idle status, active projects, and live TPS."""

    async def collect_usage_events(self, since_ts: float | None = None) -> list[UsageEvent]:
        """Collect token/message usage events for the local SQLite ledger (idempotent)."""
        return []

    async def probe_quota(self, config: AppConfig) -> QuotaSnapshot:
        """Return remaining quotas / balances for this provider."""
        return QuotaSnapshot(
            provider_id=self.id,
            source_id="none",
            source_label="未配置额度源",
            available_sources=self.available_quota_sources(),
        )

    def available_quota_sources(self) -> list[QuotaSourceOption]:
        """Return selectable quota sources shown in UI settings."""
        return []

    def handle_hook(self, payload: dict[str, Any]) -> None:
        """Optional webhook/hook receiver for event-driven push updates."""
        return None


class BaseAction(ABC):
    """Extensible plugin interface for triggered automation actions."""

    id: str = "base_action"
    display_name: str = "Base Action"

    @abstractmethod
    async def execute(self, context: dict[str, Any]) -> bool:
        """Execute an action (shutdown, hibernate, notify, webhook, shell, etc.)."""

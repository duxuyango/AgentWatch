from __future__ import annotations

from enum import Enum
from typing import Any
from pydantic import BaseModel, Field


class ProviderStatus(str, Enum):
    RUNNING = "running"
    WAITING = "waiting"
    IDLE = "idle"
    OFFLINE = "offline"
    ERROR = "error"


class TaskInfo(BaseModel):
    session_id: str
    project_name: str = ""
    project_path: str = ""
    title: str = ""
    status: ProviderStatus = ProviderStatus.IDLE
    waiting_reason: str | None = None
    model: str = ""
    tps: float = 0.0
    last_active_at: float = 0.0
    message_count: int = 0
    context_tokens: int = 0
    context_limit: int = 0
    context_percent: float | None = None
    ttft_ms: int = 0
    subagent_count: int = 0


class ActivitySnapshot(BaseModel):
    provider_id: str
    display_name: str
    color: str = "#438bff"
    status: ProviderStatus = ProviderStatus.IDLE
    waiting_reason: str | None = None
    active_tasks: list[TaskInfo] = Field(default_factory=list)
    recent_tasks: list[TaskInfo] = Field(default_factory=list)
    live_tps: float = 0.0
    burn_rate_per_min: float = 0.0
    last_active_at: float = 0.0
    source: str = "local"
    error: str | None = None
    updated_at: float = 0.0
    is_stalled: bool = False
    stalled_seconds: int = 0
    stall_reason: str | None = None
    context_tokens: int = 0
    context_limit: int = 0
    context_percent: float | None = None
    cache_drop_warning: str | None = None
    ttft_ms: int = 0
    subagent_count: int = 0


class QuotaBucket(BaseModel):
    id: str
    label: str
    used_percent: float | None = None
    remaining_percent: float | None = None
    reset_at: float | None = None
    window_minutes: int | None = None
    balance_text: str | None = None
    forecast_text: str | None = None
    burn_rate_pct_per_hour: float | None = None
    eta_exhaust_minutes: int | None = None
    will_exhaust_before_reset: bool = False
    burn_forecast: str | None = None
    is_warning: bool = False
    elapsed_percent: float | None = None
    time_remaining_percent: float | None = None
    pace_delta_percent: float | None = None
    pace_status: str | None = None  # fast | normal | ahead | None
    observed_at: float | None = None
    is_stale: bool = False
    stale_reason: str | None = None


class QuotaSourceOption(BaseModel):
    id: str
    label: str
    description: str = ""


class QuotaSnapshot(BaseModel):
    provider_id: str
    source_id: str = "none"
    source_label: str = "未配置"
    buckets: list[QuotaBucket] = Field(default_factory=list)
    available_sources: list[QuotaSourceOption] = Field(default_factory=list)
    observed_at: float | None = None
    updated_at: float = 0.0
    error: str | None = None


class UsageEvent(BaseModel):
    """Idempotent usage event persisted to the local SQLite ledger."""

    event_id: str
    provider_id: str
    session_id: str
    project_name: str = ""
    model: str = "unknown"
    timestamp: float
    input_tokens: int = 0          # non-cached input tokens
    output_tokens: int = 0         # total output tokens (including reasoning)
    reasoning_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    total_tokens: int = 0
    duration_ms: int = 0
    ttft_ms: int = 0
    message_count: int = 0


class ShutdownState(str, Enum):
    MONITOR_ONLY = "monitor_only"
    ARMED = "armed"
    DEBOUNCING = "debouncing"
    BLOCKED = "blocked"
    COUNTDOWN = "countdown"
    EXECUTED = "executed"


class ShutdownConfig(BaseModel):
    enabled: bool = False
    watched_providers: list[str] = Field(default_factory=lambda: ["antigravity", "codex", "dsh"])
    idle_debounce_minutes: int = Field(default=5, ge=1, le=120)
    countdown_seconds: int = Field(default=60, ge=10, le=600)
    action_mode: str = Field(default="shutdown")  # shutdown | hibernate | notify
    dry_run: bool = False
    fail_safe: bool = True
    stall_enabled: bool = True
    stall_threshold_minutes: int = Field(default=10, ge=1, le=180)
    stall_countdown_seconds: int = Field(default=200, ge=15, le=600)
    deadline_enabled: bool = False
    deadline_time: str = Field(default="03:30")  # HH:MM 24h local time
    deadline_action_mode: str = Field(default="hibernate")  # shutdown | hibernate | notify
    post_run_command: str = Field(default="")
    ignored_sessions: list[str] = Field(default_factory=list)
    pinned_session_id: str = Field(default="")
    watch_processes: list[str] = Field(default_factory=list)
    cpu_guard_enabled: bool = False
    cpu_guard_threshold: int = Field(default=30, ge=5, le=95)
    send_run_report: bool = True


class ShutdownSnapshot(BaseModel):
    enabled: bool = False
    state: ShutdownState = ShutdownState.MONITOR_ONLY
    watched_providers: list[str] = Field(default_factory=list)
    idle_debounce_minutes: int = 5
    countdown_seconds: int = 60
    action_mode: str = "shutdown"
    dry_run: bool = False
    keep_awake_active: bool = False
    debounce_elapsed_seconds: int = 0
    debounce_remaining_seconds: int = 0
    countdown_remaining_seconds: int = 0
    blocked_reason: str | None = None
    message: str = "纯监控模式"
    stall_enabled: bool = True
    stall_threshold_minutes: int = 10
    stall_countdown_seconds: int = 200
    trigger_reason: str | None = None  # idle | stall | deadline | None
    stalled_providers: list[str] = Field(default_factory=list)
    deadline_enabled: bool = False
    deadline_time: str = "03:30"
    deadline_action_mode: str = "hibernate"
    deadline_remaining_seconds: int | None = None
    post_run_command: str = ""
    post_run_status: str | None = None
    ignored_sessions: list[str] = Field(default_factory=list)
    pinned_session_id: str = ""
    watch_processes: list[str] = Field(default_factory=list)
    cpu_guard_enabled: bool = False
    cpu_guard_threshold: int = 30
    busy_reasons: list[str] = Field(default_factory=list)
    armed_at_wall: float | None = None
    send_run_report: bool = True


class HotkeyConfig(BaseModel):
    enabled: bool = True
    toggle_window: str = "Ctrl+Shift+A"
    toggle_hud: str = "Ctrl+Shift+H"
    toggle_shutdown: str = "Ctrl+Shift+P"


class FileCursor(BaseModel):
    """Persistent incremental byte-offset cursor for append-only log files."""

    path: str
    provider_id: str = "codex"
    offset: int = 0
    file_size: int = 0
    modified_at: float = 0.0
    session_id: str = ""
    last_model: str = "gpt-6.2-sol"
    last_cwd: str = ""
    last_total_in: int = 0
    last_total_cached: int = 0
    last_total_cwrite: int = 0
    last_total_out: int = 0
    last_total_reason: int = 0
    has_tur: bool = False
    line_count: int = 0
    updated_at: float = 0.0


class HudConfig(BaseModel):
    """Floating topbar capsule (HUD) customization settings."""

    mode: str = "standard"  # minimal | standard | multi
    click_through: bool = False
    hide_on_fullscreen: bool = True
    visible_fields: list[str] = Field(default_factory=lambda: ["tps", "quota", "ctx", "cost"])
    monitor_positions: dict[str, list[int]] = Field(default_factory=dict)
    completion_toast: bool = True


class NotificationConfig(BaseModel):
    enabled: bool = False
    windows_toast: bool = True
    channel: str = "generic"  # generic | bark | feishu | dingtalk | wecom | serverchan | telegram
    webhook_url: str = ""
    telegram_chat_id: str = ""
    events: list[str] = Field(
        default_factory=lambda: [
            "shutdown_countdown",
            "stall_detected",
            "waiting_input",
            "quota_warning",
            "budget_alert",
        ]
    )
    cooldown_minutes: int = Field(default=15, ge=1, le=240)


class BudgetConfig(BaseModel):
    daily_usd: float = Field(default=0.0, ge=0.0, le=100000.0)
    monthly_usd: float = Field(default=0.0, ge=0.0, le=1000000.0)
    warn_percent: int = Field(default=80, ge=10, le=100)


class DshQuotaConfig(BaseModel):
    mode: str = "none"  # none | deepseek_api | dsh_quota_monitor | custom_http | custom_command
    api_key_env: str = "DEEPSEEK_API_KEY"
    api_key: str = ""
    api_base_url: str = "https://api.deepseek.com"
    plugin_endpoint: str = "http://127.0.0.1:3080/api/quota"
    custom_http_url: str = ""
    custom_http_header_name: str = "Authorization"
    custom_http_header_value: str = ""
    custom_http_json_path: str = "balance"
    custom_http_currency: str = "$"
    custom_http_max_budget: float = 0.0
    custom_command: str = ""


class ExternalQuotaConfig(BaseModel):
    mode: str = "auto"  # auto | custom_command | none
    custom_command: str = ""


class DetectedToolInfo(BaseModel):
    id: str
    display_name: str
    color: str = "#8b909a"
    detected: bool = False
    enabled: bool = False
    builtin: bool = True
    capabilities: list[str] = Field(default_factory=list)
    detect_detail: str = ""
    last_seen_at: float = 0.0


class AppConfig(BaseModel):
    enabled_providers: list[str] = Field(default_factory=lambda: ["antigravity", "codex"])
    activity_poll_seconds: int = Field(default=15, ge=3, le=300)
    quota_poll_seconds: int = Field(default=100, ge=15, le=1800)
    history_scan_seconds: int = Field(default=300, ge=30, le=3600)
    port: int = Field(default=18765, ge=1024, le=65535)
    minimize_to_tray: bool = True
    launch_at_startup: bool = False
    start_minimized_to_tray: bool = True
    mini_hud_enabled: bool = False
    hud_auto_dock: bool = False
    hud_x: int | None = None
    hud_y: int | None = None
    hud: HudConfig = Field(default_factory=HudConfig)
    tray_icon_style: str = "brand"  # brand | gauge
    status_radar_enabled: bool = True
    accent_theme: str = "mint"  # mint | glacier | titanium | amber
    language: str = "zh"  # zh | en
    hotkeys: HotkeyConfig = Field(default_factory=HotkeyConfig)
    low_quota_alert_percent: int = Field(default=15, ge=1, le=80)
    dsh_quota: DshQuotaConfig = Field(default_factory=DshQuotaConfig)
    antigravity_quota: ExternalQuotaConfig = Field(default_factory=ExternalQuotaConfig)
    codex_quota: ExternalQuotaConfig = Field(default_factory=ExternalQuotaConfig)
    shutdown: ShutdownConfig = Field(default_factory=ShutdownConfig)
    budget: BudgetConfig = Field(default_factory=BudgetConfig)
    notifications: NotificationConfig = Field(default_factory=NotificationConfig)
    project_aliases: dict[str, str] = Field(default_factory=dict)
    extra: dict[str, Any] = Field(default_factory=dict)

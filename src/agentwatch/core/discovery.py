from __future__ import annotations

import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from agentwatch.providers._utils import is_process_running
from agentwatch.providers.discovered import GenericLocalProvider

from .models import DetectedToolInfo
from .registry import PluginRegistry


@dataclass
class ToolSignature:
    id: str
    display_name: str
    color: str
    capabilities: list[str]
    dirs: list[Path] = field(default_factory=list)
    cli_commands: list[str] = field(default_factory=list)
    process_keywords: list[str] = field(default_factory=list)
    claude_projects_dir: Path | None = None


def _default_signatures(home: Path | None = None, appdata: Path | None = None) -> list[ToolSignature]:
    h = home or Path(os.environ.get("USERPROFILE") or Path.home())
    ad = appdata or Path(os.environ.get("APPDATA") or (h / "AppData" / "Roaming"))
    lad = Path(os.environ.get("LOCALAPPDATA") or (h / "AppData" / "Local"))
    mac_app_support = h / "Library" / "Application Support"

    cursor_dirs = [
        h / ".cursor",
        ad / "Cursor",
        lad / "Programs" / "cursor",
        mac_app_support / "Cursor",
    ]
    if home is None:
        cursor_dirs.append(Path("/Applications/Cursor.app"))

    return [
        ToolSignature(
            id="antigravity",
            display_name="Antigravity",
            color="#7aa2ff",
            capabilities=["运行态", "Token", "TPS", "额度扩展"],
            dirs=[h / ".gemini" / "antigravity", mac_app_support / "Antigravity"],
            cli_commands=["agy"],
            process_keywords=[
                "antigravity",
                "language_server_windows",
                "language_server_macos",
                "language_server_linux",
                "agy",
            ],
        ),
        ToolSignature(
            id="codex",
            display_name="Codex",
            color="#5fc4b8",
            capabilities=["运行态", "Token", "TPS", "官方额度"],
            dirs=[h / ".codex"],
            cli_commands=["codex"],
            process_keywords=["codex"],
        ),
        ToolSignature(
            id="dsh",
            display_name="DSH",
            color="#a78bfa",
            capabilities=["运行态", "Token", "TPS", "自选额度"],
            dirs=[h / ".dsh"],
            cli_commands=["dsh"],
            process_keywords=["@deepseek-ai/dsh", "dsh.exe", "dsh"],
        ),
        ToolSignature(
            id="claude_code",
            display_name="Claude Code",
            color="#e29578",
            capabilities=["运行态", "Token"],
            dirs=[h / ".claude"],
            cli_commands=["claude"],
            process_keywords=["claude.exe", "claude", "@anthropic-ai/claude-code"],
            claude_projects_dir=h / ".claude" / "projects",
        ),
        ToolSignature(
            id="cursor",
            display_name="Cursor",
            color="#c084fc",
            capabilities=["运行态", "Token"],
            dirs=cursor_dirs,
            cli_commands=["cursor"],
            process_keywords=["cursor.exe", "cursor"],
        ),
        ToolSignature(
            id="copilot",
            display_name="GitHub Copilot",
            color="#67b8e3",
            capabilities=["运行态", "Token"],
            dirs=[h / ".copilot"],
            cli_commands=["github-copilot-cli"],
            process_keywords=["copilot.exe", "copilot", "github-copilot-cli"],
        ),
        ToolSignature(
            id="opencode",
            display_name="OpenCode",
            color="#f5b14c",
            capabilities=["运行态"],
            dirs=[h / ".opencode", h / ".local" / "share" / "opencode", mac_app_support / "opencode"],
            cli_commands=["opencode"],
            process_keywords=["opencode.exe", "opencode", "opencode-ai"],
        ),
        ToolSignature(
            id="gemini_cli",
            display_name="Gemini CLI",
            color="#7aa2ff",
            capabilities=["运行态", "Token"],
            dirs=[h / ".gemini" / "tmp"],
            cli_commands=["gemini"],
            process_keywords=["@google/gemini-cli", "gemini-cli"],
        ),
    ]


class LocalToolDetector:
    """Read-only scanner that detects installed AI coding tools on this machine."""

    def __init__(self, home: Path | None = None, appdata: Path | None = None) -> None:
        self.home = home
        self.appdata = appdata

    def scan(
        self,
        registry: PluginRegistry,
        enabled_ids: list[str],
    ) -> list[DetectedToolInfo]:
        enabled_set = set(enabled_ids)
        sigs = _default_signatures(self.home, self.appdata)
        known_ids: set[str] = set()
        results: list[DetectedToolInfo] = []

        for sig in sigs:
            known_ids.add(sig.id)
            found_dirs = [d for d in sig.dirs if d.exists()]
            found_cli = [c for c in sig.cli_commands if shutil.which(c)]
            proc_up = is_process_running(sig.process_keywords) if sig.process_keywords else False

            detected = bool(found_dirs or found_cli or proc_up)
            last_seen = 0.0
            detail_parts: list[str] = []

            if found_dirs:
                for d in found_dirs:
                    try:
                        last_seen = max(last_seen, d.stat().st_mtime)
                    except Exception:
                        pass
                detail_parts.append(f"目录 {found_dirs[0].name}")
            if found_cli:
                detail_parts.append(f"CLI ({found_cli[0]})")
            if proc_up:
                detail_parts.append("进程运行中")

            # Register a lightweight GenericLocalProvider automatically if detected (or enabled)
            # and not already backed by a specialized provider
            if (detected or sig.id in enabled_set) and registry.get_provider(sig.id) is None:
                registry.register_provider(
                    GenericLocalProvider(
                        provider_id=sig.id,
                        display_name=sig.display_name,
                        color=sig.color,
                        watch_dirs=sig.dirs,
                        process_keywords=sig.process_keywords,
                        claude_projects_dir=sig.claude_projects_dir,
                    )
                )

            results.append(
                DetectedToolInfo(
                    id=sig.id,
                    display_name=sig.display_name,
                    color=sig.color,
                    detected=detected,
                    enabled=sig.id in enabled_set,
                    builtin=sig.id in ("antigravity", "codex", "dsh"),
                    capabilities=sig.capabilities,
                    detect_detail=" · ".join(detail_parts) if detail_parts else "未在本地检测到",
                    last_seen_at=last_seen,
                )
            )

        # Include any external plugins dropped into D:\AgentWatch\plugins\
        for prov in registry.list_providers():
            if prov.id in known_ids:
                continue
            results.append(
                DetectedToolInfo(
                    id=prov.id,
                    display_name=prov.display_name,
                    color=prov.color,
                    detected=True,
                    enabled=prov.id in enabled_set,
                    builtin=False,
                    capabilities=["外部插件"],
                    detect_detail="来自 plugins 目录",
                )
            )

        # Sort: detected first, then enabled, then built-in priority
        results.sort(key=lambda t: (not t.detected, not t.enabled, not t.builtin))
        return results

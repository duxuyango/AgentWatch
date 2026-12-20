<div align="center">

<img src="assets/logo.svg" width="76" height="76" alt="AgentWatch Logo" />

# AgentWatch

**Local-First Windows Desktop Monitor, Token/Quota Analytics, Topbar Capsule & Opt-In Auto-Shutdown Guard for AI Coding Agents**

[![Platform](https://img.shields.io/badge/Platform-Windows%2010%20%2F%2011-0078D6?style=flat-square&logo=windows)](https://github.com/duxuyango/AgentWatch)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![License](https://img.shields.io/badge/License-MIT-5eead4?style=flat-square)](LICENSE)

[简体中文](README.md) · [Quick Start](#-quick-start) · [Features](#-key-features) · [CLI Statusline](#-cli-statusline--statejson)

</div>

---

## ✨ Key Features

- **Multi-Agent Live Telemetry**: Native read-only monitoring for **Antigravity**, **Codex**, and **DSH (DeepSeek Harness)**, plus auto-discovery for **Claude Code**, **GitHub Copilot**, **Cursor**, **Gemini CLI**, and drop-in Python plugins (`plugins/`).
- **Speed, Latency & Context Health**: Dedicated Live Speed card (`tok/s`, `TPM`, **TTFT**, active **Subagent** count), per-tool **Context Window % (`CTX XX%`)**, and automatic **Cache-Drop Alerts**.
- **Quota Forecasting & Time Pacing Marker**: Tracks 5h / 7d rolling windows and balances with vertical **Time-Elapsed Pacing Markers**, exhaustion-before-reset warnings, daily/monthly USD budget caps, and an optional **Upstream Provider Outage Radar** (Google AI / OpenAI / DeepSeek / Anthropic).
- **Analytics & Wrapped Share Cards**: Area / Bar / Live TPS charts, cache efficiency gauge, full-year interactive calendar heatmap, K-line / bar trends, session drill-down, local **Cost & Efficiency Insights**, Excel-ready CSV/JSON exports, and one-click local **PNG Share Card** rendering.
- **Opt-In Overnight Auto-Shutdown Guard**: Pure monitor mode by default; when armed, provides Keep-Awake, Fail-Safe error blocking, idle debounce, **200s Stall-Guard modal** (with auto-recovery & snooze), **single-session pin/ignore**, **background process & CPU load protection**, overnight deadline safety cap, post-run hook commands, persisted guard audit logs, and **Post-Run Briefing Reports**.
- **Mobile & Desktop Notifications**: Windows native tray toasts plus **7 webhook channels** (Bark, Feishu, DingTalk, WeCom, ServerChan, Telegram, Generic JSON) with cooldown deduplication and 1-click connectivity tests.
- **Native Windows & Antigravity Integration**: Ultra-slim topbar HUD capsule (with saved position, blur-to-collapse, and **6px edge auto-dock**), dynamic tray icon (**03 Interlock Brand / Quota Fuel-Gauge**), 4 synchronized Signal accent themes, global hotkeys, `Ctrl+K` Command Palette, 1-click desktop/Start Menu shortcuts, sanitized `.zip` backup/restore, and an official **Antigravity sidebar plugin** (`integrations/antigravity-plugin/`).

---

## 📦 Quick Start

### Prerequisites
- Windows 10 / 11 (WebView2 runtime built-in)
- Python 3.11+

### Install & Launch
1. Download and unzip **`AgentWatch-v1.0.0-win64.zip`** (or clone this repo).
2. Double-click **`setup.bat`** (or **`start.bat`**) to automatically create `.venv`, install dependencies, and launch AgentWatch.
3. Optional: Run **`install-antigravity-plugin.bat`** to install the Antigravity sidebar panel into `%USERPROFILE%\.gemini\config\plugins\agentwatch\`.

---

## ⌨️ CLI Statusline & `state.json`

```powershell
# Compact 1-line statusline (PowerShell / Starship / Oh-My-Posh / Claude statusline)
.\aw.bat status --compact

# Detailed table or JSON output
.\aw.bat status
.\aw.bat status --json --live

# Generate (and optionally push) a 24h run summary report
.\aw.bat report --hours 24 --push
```

Every polling cycle also atomically updates `data/state.json` for external desktop widgets or scripts.

---

## 🔒 Privacy & Local-First Design

- Strictly read-only access to local agent logs and SQLite stores — never modifies host binaries, shortcuts, or internal databases.
- Zero telemetry: all analytics (`data/metrics.db`) and configs stay local.
- Secrets (API keys, webhook URLs/tokens) are never logged and are automatically stripped by default when exporting backup `.zip` files.

## 📄 License

[MIT License](LICENSE)

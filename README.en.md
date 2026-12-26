<div align="center">

<img src="assets/logo.svg" width="76" height="76" alt="AgentWatch Logo" />

# AgentWatch

**Local-First Windows & macOS Desktop Monitor, Token/Quota Analytics, Topbar Capsule & Opt-In Auto-Shutdown Guard for AI Coding Agents**

[![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20macOS-0078D6?style=flat-square&logo=apple&logoColor=white)](https://github.com/duxuyango/AgentWatch)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![License](https://img.shields.io/badge/License-MIT-5eead4?style=flat-square)](LICENSE)

[简体中文](README.md) · [Quick Start](#-quick-start) · [macOS Setup](#-macos-apple-silicon--intel) · [Features](#-key-features) · [CLI Statusline](#-cli-statusline--statejson)

</div>

---

## ✨ Key Features

- **Multi-Agent Live Telemetry**: Native read-only monitoring for **Antigravity**, **Codex**, and **DSH (DeepSeek Harness)**, plus auto-discovery for **Claude Code**, **GitHub Copilot**, **Cursor** (Windows & macOS `~/Library/Application Support/Cursor`), **Gemini CLI**, and drop-in Python plugins (`plugins/`).
- **Speed, Latency & Context Health**: Dedicated Live Speed card (`tok/s`, `TPM`, **TTFT**, active **Subagent** count), per-tool **Context Window % (`CTX XX%`)**, and automatic **Cache-Drop Alerts**.
- **Quota Forecasting & Time Pacing Marker**: Tracks 5h / 7d rolling windows and balances with vertical **Time-Elapsed Pacing Markers**, exhaustion-before-reset warnings, daily/monthly USD budget caps, and an optional **Upstream Provider Outage Radar** (Google AI / OpenAI / DeepSeek / Anthropic).
- **Analytics & Wrapped Share Cards**: Area / Bar / Live TPS charts, cache efficiency gauge, full-year interactive calendar heatmap, K-line / bar trends, session drill-down, local **Cost & Efficiency Insights**, Excel-ready CSV/JSON exports, and one-click local **PNG Share Card** rendering.
- **Opt-In Overnight Auto-Shutdown Guard (Windows & macOS)**: Pure monitor mode by default; when armed, provides Keep-Awake (`SetThreadExecutionState` on Windows, PID-bound `caffeinate -i -s` on macOS), Fail-Safe error blocking, idle debounce, **200s Stall-Guard modal** (with auto-recovery & snooze), **single-session pin/ignore**, **background process & CPU load protection**, overnight deadline cap, post-run hook commands, persisted guard audit logs, and **Post-Run Briefing Reports**.
- **Mobile & Desktop Notifications**: Windows tray toasts, **macOS Notification Center** alerts, plus **7 webhook channels** (Bark, Feishu, DingTalk, WeCom, ServerChan, Telegram, Generic JSON) with cooldown deduplication and 1-click tests.
- **Native Desktop, Bilingual UI & Antigravity Integration**: Native WebView2 (Windows) & Cocoa WKWebView (macOS), **1-click English / Simplified Chinese UI toggle** (instant sync across Dashboard, Topbar HUD, Antigravity Sidebar, Wrapped PNG Share Card & CLI `--lang en`), ultra-slim topbar HUD capsule (with saved position, blur-to-collapse, and **6px edge auto-dock**), 4 synchronized Signal accent themes, `Ctrl+K` / `⌘K` Command Palette, 1-click `.lnk` shortcuts (Windows) or native **`.app` bundles + `LaunchAgent` auto-start** (macOS), sanitized `.zip` backup/restore, and an official cross-platform **Antigravity sidebar plugin** (`integrations/antigravity-plugin/`).

---

## 📦 Quick Start

### Windows 10 / 11
- **Prerequisites**: Windows 10 / 11 (WebView2 built-in) + Python 3.11+
- Download & unzip **`AgentWatch-v1.1.0-win64.zip`**, then double-click **`setup.bat`** (or **`start.bat`**).
- Optional: Run **`install-antigravity-plugin.bat`** to install the Antigravity sidebar panel.

### 🍎 macOS (Apple Silicon & Intel)
- **Prerequisites**: macOS 12+ (Cocoa WebKit built-in) + Python 3.11+ (`brew install python@3.12`)
- Download & unzip **`AgentWatch-v1.1.0-macos.zip`** (or clone this repo), then run:
  ```bash
  cd ~/AgentWatch
  chmod +x setup.sh start.sh start_dev.sh aw.sh install-antigravity-plugin.sh
  ./setup.sh
  ```
- Inside **Settings → Desktop**, click once to create a native **`AgentWatch.app`** bundle on Desktop or `~/Applications` (with custom `.icns` icon) and enable **macOS `LaunchAgent`** login startup.
- Optional: Run **`./install-antigravity-plugin.sh`** to install the Antigravity sidebar panel into `~/.gemini/config/plugins/agentwatch/`.

---

## ⌨️ CLI Statusline & `state.json`

```bash
# Compact 1-line statusline (zsh / Starship / Oh-My-Posh / PowerShell / Claude statusline)
./aw.sh status --compact      # macOS
.\aw.bat status --compact     # Windows

# Detailed table, live JSON, or 24h mobile briefing report
./aw.sh status
./aw.sh status --json --live
./aw.sh report --hours 24 --push
```

Every polling cycle also atomically updates `data/state.json` for SwiftBar, SketchyBar, Rainmeter, StreamDeck, or custom scripts.

---

## 🔒 Privacy & Local-First Design

- Strictly read-only access to local agent logs and SQLite stores — never modifies host binaries, shortcuts, or internal databases.
- Zero telemetry: all analytics (`data/metrics.db`) and configs stay local.
- Secrets (API keys, webhook URLs/tokens) are never logged and are automatically stripped by default when exporting backup `.zip` files.

## 📄 License

[MIT License](LICENSE)

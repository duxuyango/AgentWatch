<div align="center">

<img src="assets/logo.svg" width="76" height="76" alt="AgentWatch Logo" />

# AgentWatch

**Local-First Windows & macOS Desktop Monitor, Token/Quota Analytics, Topbar Capsule & Opt-In Auto-Shutdown Guard for AI Coding Agents**

[![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20macOS-0078D6?style=flat-square&logo=apple&logoColor=white)](https://github.com/duxuyango/AgentWatch)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![License](https://img.shields.io/badge/License-MIT-5eead4?style=flat-square)](LICENSE)

[🇨🇳 简体中文 / Bilingual README](README.md) · [Screenshots](#-screenshots) · [Supported Agents](#-supported-agents--capabilities) · [Quick Start](#-quick-start) · [User Guide](#-user-guide) · [Mobile Push](#-mobile-push-notifications) · [CLI Statusline](#-cli-statusline--statejson)

</div>

---

## 🖼️ Screenshots

<p align="center">
  <img src="assets/screenshots/dashboard-overview-en.png" alt="AgentWatch Dashboard Overview (English)" width="100%" />
</p>

<details>
<summary>More screenshots: Simplified Chinese UI &amp; Ultra-Slim Topbar Capsule HUD</summary>
<br/>
<p align="center">
  <img src="assets/screenshots/dashboard-overview.png" alt="AgentWatch Dashboard Overview (Simplified Chinese)" width="100%" />
</p>
<p align="center">
  <img src="assets/screenshots/topbar-hud.png" alt="AgentWatch Expanded Topbar Capsule HUD" width="420" />
</p>
</details>

---

## 📊 Supported Agents & Capabilities

| Agent | Live Activity | Token / Cost Ledger | Speed & Context | Quota / Balance | Notes |
| --- | :---: | :---: | :---: | :---: | --- |
| **Antigravity** | ✅ | ✅ | ✅ (TTFT & Subagents) | 🔌 Optional CLI source | Strictly read-only local DB & log parsing |
| **Codex** | ✅ | ✅ (Transactional dedup) | ✅ | ✅ (5h / 7d expiry check) | Reconciles provisional & detailed usage events; per-bucket staleness |
| **DSH (DeepSeek Harness)** | ✅ | ✅ | ✅ | ✅ (5 selectable sources) | Activity-only, DeepSeek API, `dsh-quota-monitor`, custom HTTP, or script |
| **Claude Code** | ✅ Auto-detect | ✅ | ✅ | — | Scans local `~/.claude/` session logs |
| **Cursor** | ✅ Auto-detect | ✅ | — | — | Supports Windows AppData & macOS Application Support |
| **GitHub Copilot** | ✅ Auto-detect | ✅ | — | — | Detects local Copilot sessions & status |
| **Gemini CLI** | ✅ Auto-detect | ✅ | — | — | Scans local Gemini CLI telemetry |
| **Custom Plugins (`plugins/`)** | ✅ | ✅ | ✅ | ✅ | Drop a `.py` file exposing `register()` into `plugins/` |

---

## ✨ Key Features

- **Multi-Agent Live Telemetry & Incremental Engine**: Native read-only monitoring for **Antigravity**, **Codex**, and **DSH (DeepSeek Harness)**, plus auto-discovery for **Claude Code**, **GitHub Copilot**, **Cursor**, **Gemini CLI**, and drop-in Python plugins (`plugins/`). Uses persistent **byte-offset file cursors** (atomic with SQLite writes), a materialized **`daily_summary`** rollup table, and tiered polling for minimal idle CPU.
- **Explicit `Waiting` (User Action Required) State & Project Analytics**: Detects pending command/patch approvals & input prompts without falsely triggering stall/idle shutdown, and adds a dedicated **Projects** analytics view with multi-path/worktree merging.
- **Floating Topbar Capsule HUD Pro**: **Minimal / Standard / Multi-Tool** modes, **Click-Through** (hold `Alt` to drag), **Fullscreen / Game Auto-Hide**, per-monitor position memory, status-reactive glow, completion toast, and **6px edge auto-dock**.
- **Speed, Latency & Context Health**: Dedicated Live Speed card (`tok/s`, `TPM`, **TTFT**, active **Subagent** count), per-tool **Context Window % (`CTX XX%`)**, and automatic **Cache-Drop Alerts**.
- **Trustworthy Ledger & Cost Clarity**:
  - Transactional deduplication for Codex rollout events so one-shot, incremental, and repeated imports always agree;
  - Built-in **1-click "Rebuild Local Ledger"** in Settings to reset and cleanly re-scan historical logs;
  - Explicitly labels **API-Equivalent Cost Estimates** (`pricing.yaml`) separately from flat-rate subscription billing, with source and last-observed tooltips.
- **Quota Freshness, Forecasting & Outage Radar**: Independently validates 5h / 7d bucket reset timestamps (marking expired windows as **"Awaiting update"** instead of triggering stale alerts), renders **Time-Elapsed Pacing Markers**, predicts exhaustion-before-reset, enforces daily/monthly USD budget caps, and includes an optional **Upstream Provider Outage Radar** (Google AI / OpenAI / DeepSeek / Anthropic).
- **Analytics & Wrapped Share Cards**: Area / Bar / Live TPS charts, cache efficiency gauge, full-year interactive calendar heatmap, K-line / bar trends, session drill-down, local **Cost & Efficiency Insights**, Excel-ready CSV/JSON exports, and one-click local bilingual **PNG Share Card** rendering.
- **Safe Opt-In Overnight Auto-Shutdown Guard (Windows & macOS)**: Pure monitor mode by default; when armed, runs an **in-app countdown** (no orphaned OS shutdown timers left behind if AgentWatch exits), re-checks probe health, telemetry freshness, background processes & CPU before dispatching OS power commands (`shutdown /s /t 5` with strict exit-code verification on Windows; `caffeinate` + `pmset sleepnow` + passwordless AppleScript shutdown on macOS), and immediately enters `BLOCKED` (Fail-Safe) if any watched probe errors or stalls out. Includes **200s Stall-Guard modal**, single-session pin/ignore, overnight deadline cap, post-run hooks, persisted audit logs, and **Post-Run Briefing Reports**.
- **Mobile & Desktop Notifications**: Windows tray toasts, **macOS Notification Center** alerts, plus **7 webhook channels** (Bark, Feishu, DingTalk, WeCom, ServerChan, Telegram, Generic JSON) with cooldown deduplication and 1-click tests.
- **Native Desktop, Bilingual UI & Antigravity Sidebar Extension**: Native WebView2 (Windows) & Cocoa WKWebView (macOS), **1-click English / Simplified Chinese UI toggle** (instant sync across Dashboard, Topbar HUD, Antigravity Sidebar, Wrapped PNG Share Card & CLI `--lang en`), ultra-slim topbar HUD capsule (with saved position, blur-to-collapse, and **6px edge auto-dock**), 4 synchronized Signal accent themes, `Ctrl+K` / `⌘K` Command Palette, 1-click `.lnk` shortcuts (Windows) or native **`.app` bundles + `LaunchAgent` auto-start** (macOS), sanitized `.zip` backup/restore, and an independent cross-platform **Antigravity Sidebar Extension (built on the official plugin spec)** (`integrations/antigravity-plugin/`).

---

## 📦 Quick Start

### Windows 10 / 11
- **No Python Required**: Download **`AgentWatch-v1.2.0-Setup.exe`** or **`AgentWatch-v1.2.0-Portable-win64.zip`** from Releases.
- **Source / venv (Python 3.11+)**: Download & unzip **`AgentWatch-v1.2.0-win64.zip`**, then double-click **`setup.bat`** (or **`start.bat`**).
- Optional: Run **`install-antigravity-plugin.bat`** to install the Antigravity sidebar extension.

### 🍎 macOS (Apple Silicon & Intel)
- **No Python Required**: Download **`AgentWatch-v1.2.0-macOS.dmg`** from Releases and drag to `Applications`.
- **Source / venv (Python 3.11+)**: Download & unzip **`AgentWatch-v1.2.0-macos.zip`** (or clone this repo), then run:
  ```bash
  cd ~/AgentWatch
  chmod +x setup.sh start.sh start_dev.sh aw.sh install-antigravity-plugin.sh
  ./setup.sh
  ```
- Inside **Settings → Desktop**, click once to create a native **`AgentWatch.app`** bundle on Desktop or `~/Applications` (with custom `.icns` icon) and enable **macOS `LaunchAgent`** login startup.
- Optional: Run **`./install-antigravity-plugin.sh`** to install the Antigravity sidebar extension into `~/.gemini/config/plugins/agentwatch/`.

---

## 📖 User Guide

1. **First Launch & Tool Selection**: AgentWatch starts in **Monitor-Only mode** (auto-shutdown OFF). Click **Detect Tools** in the topbar to scan installed local agents and pin only what you use. Toggle **`EN` / `中文`** anytime in the topbar.
2. **Live Status, Quotas & Projects**:
   - Statuses distinguish 🟢 **Running**, 🟡 **Waiting** (pending approval/user input — never false-triggers stall or idle shutdown), 🟠 **Stalled**, and ⚪ **Idle**.
   - White ticks on quota bars show elapsed time pacing; expired windows show **`Awaiting update`**; spend is labeled **`API equiv. est.`** separately from flat-rate subscriptions.
   - Open the **Projects** tab in the left rail to rank repos by tokens/cache hit/cost and use **Merge Paths** to group multi-worktree folders.
3. **Floating HUD Pro**: Toggle the topbar capsule (`Ctrl+Shift+H` on Windows), switch between **Mini / Std / Multi** modes, or enable **Click-Through** (hold `Alt` to drag), **Fullscreen / Game Auto-Hide**, and **6px Edge Auto-Dock** in **Settings → Desktop**.
4. **Build-Safe Overnight Auto-Shutdown**: In **Settings → Auto-Shutdown Guard**, add build/training processes (e.g. `cargo, rustc, node, python, msbuild, cmake, ollama`) and enable **CPU Load Guard (`30%`)** so running builds pause both idle and 200s stall countdowns. Click the **bottom-left Power Ring** to arm Keep-Awake and guard mode.
5. **Diagnostics & Migration**: Use **Settings → Data Backup** to **Rebuild Local Ledger**, export a **Sanitized Diagnostics (.zip)** (usernames/paths/secrets redacted), or export/restore cross-platform backups.

### 📱 Mobile Push Notifications

Configure phone alerts in **Settings → Notifications & Mobile Push** with zero self-hosted server:

| Device / App | Channel | Setup (**Key-only supported; full URLs also work**) |
| --- | --- | --- |
| **iPhone / iPad** | **Bark** | Install free **Bark** from App Store → paste your device Key |
| **Telegram** | **Telegram Bot** | Paste `Bot Token` from `@BotFather` + numeric `Chat ID` from `@userinfobot` |
| **WeChat** | **ServerChan** | Sign in at [sct.ftqq.com](https://sct.ftqq.com/) → paste your `SCT...` (or v3 `sctp...`) SendKey |
| **Feishu / DingTalk / WeCom** | **Group Bot** | Create a personal group → add Custom Bot (keyword `AgentWatch`) → paste the bot Key/Token |
| **Custom / n8n** | **Generic JSON** | Any HTTP(S) POST endpoint receiving structured JSON payloads |

Enable **Auto Push**, check events (including **Shutdown Countdown** and **Waiting-for-User Alert**), click **Send Test Notification**, then **Save & Apply** (secrets are encrypted at rest via **Windows DPAPI** / **macOS Keychain**).

---

## ⌨️ CLI Statusline & `state.json`

```bash
# Compact 1-line statusline (zsh / Starship / Oh-My-Posh / PowerShell / Claude statusline)
./aw.sh status --compact      # macOS
.\aw.bat status --compact     # Windows

# Detailed table, live JSON, or 24h mobile briefing report
./aw.sh status --lang en
./aw.sh status --json --live
./aw.sh report --hours 24 --push
```

Every polling cycle also atomically updates `data/state.json` for SwiftBar, SketchyBar, Rainmeter, StreamDeck, or custom scripts.

---

## 🔒 Privacy & Local-First Design

- Strictly read-only access to local agent logs and SQLite stores — never modifies host binaries, shortcuts, or internal databases.
- Zero telemetry: all analytics (`data/metrics.db`) and configs stay local.
- Secrets (API keys, webhook URLs/tokens) are protected at rest via **Windows DPAPI** / **macOS Keychain**, never logged, and automatically scrubbed in backups and **1-click Sanitized Diagnostics (.zip)**.

## 📄 License

[MIT License](LICENSE)

<div align="center">

<img src="assets/logo.svg" width="76" height="76" alt="AgentWatch Logo" />

# AgentWatch

**本地优先的 AI 编程 Agent 桌面监控台、配额与成本分析器、悬浮胶囊与挂机自动关机护航工具**

[![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20macOS-0078D6?style=flat-square&logo=apple&logoColor=white)](https://github.com/duxuyango/AgentWatch)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![License](https://img.shields.io/badge/License-MIT-5eead4?style=flat-square)](LICENSE)

[English](README.en.md) · [快速开始](#-快速开始) · [macOS 适配](#-macos-快速开始apple-silicon--intel) · [核心功能](#-核心功能) · [Antigravity 侧边栏插件](#-antigravity-官方侧边栏插件) · [CLI 状态条](#-cli-极速状态条与外部联动)

</div>

---

## ✨ 为什么做 AgentWatch？

当你同时在 **Antigravity**、**Codex**、**DSH (DeepSeek Harness)** 以及 **Claude Code / Copilot / Cursor / Gemini CLI** 之间跑长任务甚至通宵挂机时，经常面临几个痛点：

- 不知道哪个项目还在跑、有没有卡死、实时生成速度（TPS / TTFT）与子代理状态如何；
- 5 小时 / 7 天滚动配额还剩多少、按当前速率会不会**早于重置耗尽**；
- 长上下文什么时候撑爆窗口、缓存命中率是否突然失效；
- 夜间挂机跑完想**自动关机/休眠**，但又怕误关（后台编译还在跑）或卡死白烧一整晚电。

**AgentWatch** 以 **100% 本地只读**、**零宿主注入** 的方式解决以上全部问题（现已原生支持 **Windows 10/11** 与 **macOS Apple Silicon / Intel**）：默认关闭关机开关就是一台纯监控台，打开开关即刻进入带防休眠、卡死 200s 弹窗与手机战报推送的通宵护航模式。

---

## 🚀 核心功能

### 1. 多工具实时指挥台与深度遥测
- **内置深度适配**：**Antigravity**、**Codex**、**DSH**，并支持一键自动检测本机已安装的 **Claude Code**、**GitHub Copilot**、**Cursor**（同时兼容 Windows AppData 与 macOS `~/Library/Application Support/Cursor`）、**Gemini CLI** 及 `plugins/` 外部扩展插件，支持自定义勾选显示泳道。
- **实时速率与延迟**：独立「实时速率」卡片展示 `tok/s`、近 5 分钟 `TPM`、首字响应延迟 **TTFT**、活跃 **Subagent 子代理数**、渐变速率微图及按模型速率拆分。
- **上下文窗口与缓存体检**：实时计算各工具最新会话的上下文窗口占用（`CTX XX%`），连续多轮大上下文缓存命中跌破 `40%` 自动提示 **「缓存骤降」**。
- **Token 用量与年度热力图**：支持曲线 / 柱状 / 实时 TPS 切换、缓存效率半圆仪表、全年日历热力图（每天 / 每周 / 累计，点击任意方块查看 24h 明细）、趋势 K 线 / 柱状分析、会话搜索下钻与 **Excel 就绪 CSV / JSON 导出**。
- **省钱与效率体检（纯本地零消耗）**：自动诊断近 7/30 天高开销 Top 3 会话、缓存命中率环比变化、超长上下文提醒，并按 `pricing.yaml` 估算轻量模型替换省钱空间。

### 2. 配额消耗预测、时间游标与故障雷达
- **配额预测与时间节奏游标**：追踪 5h / 7d 滚动窗口与余额，在进度条上渲染**时间进度刻度线**，一眼区分「消耗偏快」与「节奏充裕」，并在按速率将早于重置耗尽时预警；支持**每日 / 每月 USD 预算上限**。
- **DSH 额度源用户自选**：支持仅监控运行态、DeepSeek 官方余额、本地 `dsh-quota-monitor`、自定义中转站 HTTP 或本地脚本。
- **上游官方服务故障雷达**：低频（5 分钟，可开关）只读检测 Google AI / OpenAI / DeepSeek / Anthropic 官方状态页，异常时在泳道与卡死弹窗内直接提示。

### 3. 精细化通宵自动关机护航（默认关闭，随用随开）
- **跨平台安全护航状态机**：
  - **Windows**：`SetThreadExecutionState` 防休眠、`shutdown /s /t` 可取消倒计时、`shutdown /h` 休眠。
  - **macOS**：`caffeinate -i -s -w <pid>` 进程绑定防休眠、`pmset sleepnow` 一键睡眠、倒计时归零后通过 AppleScript `System Events` 优雅关机（**全程无需 `sudo`**，随时可取消）。
  - 任意探针异常自动进入 `BLOCKED`（Fail-Safe）暂停关机。
- **卡死 / 停滞 200s 弹窗保护**：任务持续运行但长时间无新 Token 产出时，自动置顶弹出 200 秒倒计时弹窗（支持取消、延后等待，若任务恢复产出则自动中止关机）。
- **单会话盯防 / 排除 & 后台进程/CPU 防误关机**：支持只盯防某一条核心会话或排除僵死会话；可勾选 `python` / `cargo` / `ollama` 等后台进程或高 CPU 阈值暂缓关机。
- **最晚兜底时间 + 收尾命令 + 护航事件日志**：支持设定夜间兜底休眠/关机时间、倒计时前执行收尾命令，并在本地持久化记录近 200 条护航审计日志。
- **挂机战报摘要 + 7 通道手机推送**：支持 Windows 托盘通知、**macOS 原生通知中心**及 **Bark / 飞书 / 钉钉 / 企业微信 / Server酱 / Telegram / 通用 Webhook**（带冷却去重与一键测试），任务结束自动汇总并推送战报。

### 4. 原生 Windows / macOS 桌面体验与三端同步
- **原生桌面壳**：Windows 使用内置 WebView2，macOS 使用原生 Cocoa WKWebView（Apple Silicon & Intel 均兼容）。
- **超薄顶栏悬浮胶囊（HUD）**：`432×36px` 圆角胶囊悬停/点击展开三工具速览卡，支持拖动位置记忆、点击外部自动收起与**贴顶 6px 微光条自动隐藏**（macOS 自动避让顶部菜单栏高度）。
- **Antigravity 官方侧边栏插件**：遵循官方 `SIDECAR_UI_ENTRYPOINT_AUX_PANE` 规范，内置于 `integrations/antigravity-plugin/`，Windows / macOS 自动识别 `.venv` 路径，桌面端未启动也能通过 24h 增量桥接实时展示三工具状态。
- **原生细节打磨**：**中 / 英文双语界面一键切换**（顶栏 `EN / 中文` 按钮、设置与命令面板同步联动主窗口 + 顶栏胶囊 + 侧边栏插件 + CLI `--lang en`）、4 套 Signal 信号强调色（薄荷青 / 冰川蓝 / 钛银白 / 琥珀金）多端同步、Windows 托盘动态油表图标 & 全局快捷键、macOS 一键生成带 `.icns` 图标的 **`~/Desktop/AgentWatch.app` / `~/Applications/AgentWatch.app`** 与 **`LaunchAgent` 开机自启**、`Ctrl+K` / `⌘K` 命令面板、**纯本地中英双语 PNG 战绩分享卡导出**、一键脱敏 `.zip` 备份与换机还原。

---

## 📦 快速开始

### Windows 10 / 11
- **环境要求**：Windows 10 / 11（内置 WebView2 运行时）+ Python 3.11+
- **下载安装**：
  1. 前往 GitHub Releases 下载 **`AgentWatch-v1.1.0-win64.zip`** 并解压到任意目录（例如 `D:\AgentWatch`）。
  2. 双击 **`setup.bat`**（或直接双击 **`start.bat`**）—— 脚本会自动创建独立 `.venv` 虚拟环境、安装依赖并启动 AgentWatch。
  3. 启动后可在 **「偏好设置 → 桌面体验」** 一键创建带专属 `.ico` 图标的桌面 / 开始菜单快捷方式。

```powershell
# 或从源码运行
git clone https://github.com/duxuyango/AgentWatch.git
cd AgentWatch
.\setup.bat
```

### 🍎 macOS 快速开始（Apple Silicon & Intel）
- **环境要求**：macOS 12+（自带 Cocoa WebKit）+ Python 3.11+（建议 `brew install python@3.12`）
- **下载安装**：
  1. 前往 GitHub Releases 下载 **`AgentWatch-v1.1.0-macos.zip`** 并解压到任意目录（例如 `~/AgentWatch`）。
  2. 打开终端进入该目录执行一键安装并启动：
     ```bash
     cd ~/AgentWatch
     chmod +x setup.sh start.sh start_dev.sh aw.sh install-antigravity-plugin.sh
     ./setup.sh
     ```
  3. 启动后可在右上角 **「偏好设置 → 桌面体验」** 一键生成原生 **`AgentWatch.app`** 到桌面或 `~/Applications`（支持 Spotlight 与访达直接双击启动），以及一键开启 **macOS `LaunchAgent` 开机自启**。

```bash
# 后续启动 / 调试模式
./start.sh
./start_dev.sh
```

> **macOS 提示**：首次使用「跑完自动关机」功能时，macOS 可能会弹出一次「允许控制 System Events」系统授权提示，点击允许即可在倒计时结束时免 `sudo` 优雅关机；「自动睡眠 (`pmset sleepnow`)」与「防休眠 (`caffeinate`)」均无需额外权限。

---

## 🧩 Antigravity 官方侧边栏插件

仓库内置了跨平台 Antigravity 侧边栏插件（[integrations/antigravity-plugin](integrations/antigravity-plugin)），无需手工修改任何路径：

- **Windows**：双击根目录下的 **`install-antigravity-plugin.bat`**
- **macOS**：终端运行 **`./install-antigravity-plugin.sh`**

脚本会自动将插件安装到 `~/.gemini/config/plugins/agentwatch/` 并写入当前 AgentWatch 安装路径；在 Antigravity 插件管理中启用/刷新即可在侧边栏实时查看 Antigravity / Codex / DSH 速率、配额、上下文与自动关机控制。

---

## ⌨️ CLI 极速状态条与外部联动

Windows 使用 `.\aw.bat`，macOS 使用 `./aw.sh`（也可在虚拟环境中直接运行 `agentwatch`）：

```bash
# 1 行精简状态条（适合接入 zsh / Starship / Oh-My-Posh / PowerShell / Claude statusline）
./aw.sh status --compact
# 示例输出: AGY:RUN 42t/s CTX25% | CDX:91%(5h) | DSH:IDLE | Today:7.5M $4.95

# 终端详细状态表
./aw.sh status

# JSON 结构化输出 / 强制直读最新状态
./aw.sh status --json --live

# 命令行汇总近 24h 战报并推送到手机 Webhook
./aw.sh report --hours 24 --push
```

此外，引擎每次轮询都会原子写入 `data/state.json`，方便 SwiftBar / SketchyBar / Rainmeter / StreamDeck 或任意脚本零成本读取。

---

## 🔌 扩展与自定义

- **自定义模型单价与上下文上限**：直接编辑根目录 [pricing.yaml](pricing.yaml)（或在设置内点「编辑价格表」）。
- **自定义工具插件**：将 `.py` 插件放入 `plugins/` 目录并暴露 `register(registry, config)`，详见 [plugins/README.md](plugins/README.md)。
- **数据备份与迁移**：设置 → **「数据备份与换机迁移 (.zip)」**，支持 Windows ↔ macOS 跨系统迁移，默认自动脱敏清除 API Key 与 Webhook Token。

---

## 🔒 隐私与安全承诺

- **严格本地只读**：仅以只读方式解析本机 AI 工具会话日志与数据库，绝不修改任何宿主应用文件、配置或进程内存。
- **数据不出本机**：统计账本（`data/metrics.db`）与配置（`data/config.yaml`）全部保存在本机目录；除你主动配置并开启的外部额度接口、官方状态页雷达与手机 Webhook 推送外，不发起任何联网请求。
- **凭据隔离**：Webhook Token 与 API Key 永不写入日志、错误提示或默认脱敏备份包；冷启动与备份还原后自动关机开关始终强制重置为关闭状态。

---

## 🧪 运行测试

```bash
# Windows
.\.venv\Scripts\pip.exe install -e ".[dev]"
.\.venv\Scripts\pytest.exe -v

# macOS
./.venv/bin/pip install -e ".[dev]"
./.venv/bin/pytest -v
```

## 📄 开源协议

基于 [MIT License](LICENSE) 开源。

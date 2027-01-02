<div align="center">

<img src="assets/logo.svg" width="76" height="76" alt="AgentWatch Logo" />

# AgentWatch

**本地优先的 AI 编程 Agent 桌面监控台、配额与成本分析器、悬浮胶囊与挂机自动关机护航工具**

*Local-First Windows & macOS Desktop Monitor, Token/Quota Analytics, Topbar Capsule & Opt-In Auto-Shutdown Guard for AI Coding Agents*

[![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20macOS-0078D6?style=flat-square&logo=apple&logoColor=white)](https://github.com/duxuyango/AgentWatch)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![License](https://img.shields.io/badge/License-MIT-5eead4?style=flat-square)](LICENSE)

[**🇨🇳 简体中文**](#zh) · [**🇺🇸 English**](#en) · [📖 使用教程 / User Guide](#zh-guide) · [📱 手机推送 / Mobile Push](#zh-mobile-push) · [Releases](https://github.com/duxuyango/AgentWatch/releases) · [Standalone English](README.en.md)

</div>

---

<a id="screenshots"></a>
## 🖼️ 界面预览 / Screenshots

<p align="center">
  <img src="assets/screenshots/dashboard-overview.png" alt="AgentWatch 主界面总览（简体中文）" width="100%" />
</p>

<details>
<summary>点击展开 / Click to expand：English UI Preview &amp; Ultra-Slim Topbar Capsule HUD（英文界面与超薄顶栏悬浮胶囊）</summary>
<br/>
<p align="center">
  <img src="assets/screenshots/dashboard-overview-en.png" alt="AgentWatch Dashboard Overview (English)" width="100%" />
</p>
<p align="center">
  <img src="assets/screenshots/topbar-hud.png" alt="AgentWatch 顶栏悬浮胶囊展开视图 / Expanded Topbar Capsule HUD" width="420" />
</p>
</details>

---

<a id="zh"></a>
## 🇨🇳 简体中文

> [为什么做 AgentWatch](#zh-why) · [支持工具矩阵](#zh-matrix) · [核心功能](#zh-features) · [快速开始](#zh-quickstart) · [使用教程](#zh-guide) · [手机推送配置](#zh-mobile-push) · [Antigravity 侧边栏扩展](#zh-sidebar) · [CLI 状态条](#zh-cli) · [隐私承诺](#zh-privacy) · [Switch to English ↓](#en)

<a id="zh-why"></a>
### ✨ 为什么做 AgentWatch？

当你同时在 **Antigravity**、**Codex**、**DSH (DeepSeek Harness)** 以及 **Claude Code / Copilot / Cursor / Gemini CLI** 之间跑长任务甚至通宵挂机时，经常面临几个痛点：

- 不知道哪个项目还在跑、有没有卡死、实时生成速度（TPS / TTFT）与子代理状态如何；
- 5 小时 / 7 天滚动配额还剩多少、最后一次观测是否已过重置时间、按当前速率会不会**早于重置耗尽**；
- 长上下文什么时候撑爆窗口、缓存命中率是否突然失效、订阅套餐与等效 API 成本怎么区分；
- 夜间挂机跑完想**自动关机/休眠**，但又怕误关（后台编译还在跑、探针异常或软件中途退出）或卡死白烧一整晚电。

**AgentWatch** 以 **100% 本地只读**、**零宿主注入** 的方式解决以上全部问题（原生支持 **Windows 10/11** 与 **macOS Apple Silicon / Intel**）：默认关闭关机开关就是一台纯监控台，打开开关即刻进入带防休眠、应用内安全倒计时、Fail-Safe 异常保护、卡死 200s 弹窗与手机战报推送的通宵护航模式。

<a id="zh-matrix"></a>
### 📊 支持工具与能力对照

| 工具 | 运行态监控 | Token / 成本统计 | 实时速率 / 上下文 | 额度 / 余额追踪 | 说明 |
| --- | :---: | :---: | :---: | :---: | --- |
| **Antigravity** | ✅ | ✅ | ✅（含 TTFT & 子代理） | 🔌 可选 CLI 源 | 只读本地会话库与脑区日志，零宿主注入 |
| **Codex** | ✅ | ✅（事务去重） | ✅ | ✅（5h / 7d 过期校验） | 自动去重增量快照与明细事件，支持分桶重置过期检测 |
| **DSH (DeepSeek Harness)** | ✅ | ✅ | ✅ | ✅（5 种额度源可选） | 支持仅监控、官方余额、`dsh-quota-monitor`、中转 HTTP 或脚本 |
| **Claude Code** | ✅ 自动检测 | ✅ | ✅ | — | 扫描 `~/.claude/` 本地会话日志 |
| **Cursor** | ✅ 自动检测 | ✅ | — | — | 兼容 Windows AppData 与 macOS Application Support |
| **GitHub Copilot** | ✅ 自动检测 | ✅ | — | — | 自动检测本地 Copilot 会话与状态 |
| **Gemini CLI** | ✅ 自动检测 | ✅ | — | — | 扫描本地 Gemini CLI 记录 |
| **外部自定义插件 (`plugins/`)** | ✅ | ✅ | ✅ | ✅ | 放入 `plugins/*.py` 暴露 `register()` 即可接入任意 Agent |

<a id="zh-features"></a>
### 🚀 核心功能

#### 1. 多工具实时指挥台与可信遥测
- **内置深度适配与一键发现**：默认深度适配 **Antigravity**、**Codex**、**DSH**，并支持一键扫描本机已安装的 **Claude Code**、**GitHub Copilot**、**Cursor**、**Gemini CLI** 及 `plugins/` 扩展插件，支持自定义勾选显示泳道。
- **「等待用户确认 (`Waiting`)」状态识别**：自动识别命令审批、补丁授权、用户问答等等待态，独立标黄提示并支持桌面/手机提醒，同时**不会误判为卡死**或误触发空闲自动关机。
- **增量文件游标与日汇总引擎**：持久化每份会话日志的字节偏移游标（安全处理断行、截断与轮转，与事件入库同事务提交）+ SQLite `daily_summary` 物化日汇总表 + 高/中/低三层轮询调度，常驻 CPU 与磁盘写入极低。
- **项目维度（Project / Repo）分析与路径合并**：独立「项目维度分析」视图，按仓库统计 Token、缓存命中率、等效 API 成本、缓存节省与会话数，并支持把同一项目的多个 Worktree / 分支路径合并归类。
- **实时速率、延迟与上下文体检**：独立「实时速率」卡片展示 `tok/s`、近 5 分钟 `TPM`、首字响应延迟 **TTFT**、活跃 **Subagent 子代理数**、渐变速率微图及按模型速率拆分；实时展示上下文窗口占用（`CTX XX%`），连续多轮大上下文缓存命中跌破 `40%` 自动提示 **「缓存骤降」**。
- **严谨 Token 账本与成本标注**：
  - Codex 跨轮询周期事务级去重（权威 `token_usage_record` 自动替换临时 `token_count`），确保一次性导入、增量导入与重复导入结果严格一致；
  - 偏好设置内置 **「重建本地统计库」** 一键清理并按最新解析规则重扫历史账本；
  - 明确区分 **「等效 API 估算」**（按 `pricing.yaml` 折算）与订阅套餐实际计费，悬停即可查看数据来源与观测时间。
- **Token 用量与年度热力图**：支持曲线 / 柱状 / 实时 TPS 切换、缓存效率半圆仪表、全年日历热力图（每天 / 每周 / 累计，点击任意方块查看 24h 明细）、趋势 K 线 / 柱状分析、会话搜索下钻与 **Excel 就绪 CSV / JSON 导出**。
- **省钱与效率体检（纯本地零消耗）**：自动诊断近 7/30 天高开销 Top 3 会话、缓存命中率环比变化、超长上下文提醒，并按 `pricing.yaml` 估算轻量模型替换省钱空间。

#### 2. 配额时效性、消耗预测与故障雷达
- **分桶过期检测与观测时间戳**：5h 与 7d 窗口独立校验是否已过重置时间——已过期窗口自动标记 **「等待更新」**（不再沿用过期低额度误报），未过期窗口保留精确进度，并在悬停提示中展示**数据来源**与**最后观测时间**。
- **配额预测与时间节奏游标**：在进度条上渲染**时间进度刻度线**，一眼区分「消耗偏快」与「节奏充裕」，并在按速率将早于重置耗尽时预警；支持**每日 / 每月 USD 预算上限**。
- **DSH 额度源用户自选**：支持仅监控运行态、DeepSeek 官方余额、本地 `dsh-quota-monitor`、自定义中转站 HTTP 或本地脚本。
- **上游官方服务故障雷达**：低频（5 分钟，可开关）只读检测 Google AI / OpenAI / DeepSeek / Anthropic 官方状态页，异常时在泳道与卡死弹窗内直接提示。

#### 3. 应用内安全自动关机护航（默认关闭，随用随开）
- **应用内倒计时 + 归零复检安全状态机**：
  - 全部任务空闲 → 持续空闲防抖 → **应用内部倒计时（不提前向系统遗留定时关机任务）** → 倒计时归零前最后复检探针/进程/数据时效性 → 确认安全后再触发系统电源命令；
  - **Windows**：`SetThreadExecutionState` 防休眠、归零触发 `shutdown /s /t 5`（严格校验子进程退出码，失败明确阻断提示）、`shutdown /h` 休眠；
  - **macOS**：`caffeinate -i -s -w <pid>` 进程绑定防休眠、`pmset sleepnow` 一键睡眠、倒计时归零后通过 AppleScript `System Events` 优雅关机（**全程无需 `sudo`**，随时可取消）；
  - 倒计时期间任意受监控探针报错、监控数据超时未刷新，或用户直接退出 AgentWatch，均自动中止倒计时并进入 `BLOCKED`（Fail-Safe）安全状态。
- **卡死 / 停滞 200s 弹窗保护**：任务持续运行但长时间无新 Token 产出时，自动置顶弹出 200 秒倒计时弹窗（支持取消、延后等待，若任务恢复产出则自动中止关机）。
- **单会话盯防 / 排除 & 后台进程/CPU 防误关机**：支持只盯防某一条核心会话或排除僵死会话；可勾选 `python` / `cargo` / `ollama` 等后台进程或高 CPU 阈值暂缓关机。
- **最晚兜底时间 + 收尾命令 + 护航事件日志**：支持设定夜间兜底休眠/关机时间、倒计时前执行收尾命令，并在本地持久化记录近 200 条护航审计日志。
- **挂机战报摘要 + 7 通道手机推送**：支持 Windows 托盘通知、**macOS 原生通知中心**及 **Bark / 飞书 / 钉钉 / 企业微信 / Server酱 / Telegram / 通用 Webhook**（带冷却去重与一键测试），任务结束自动汇总并推送战报。

#### 4. 原生 Windows / macOS 桌面体验与三端同步
- **原生桌面壳**：Windows 使用内置 WebView2，macOS 使用原生 Cocoa WKWebView（Apple Silicon & Intel 均兼容）。
- **超薄顶栏悬浮胶囊（HUD 进阶版）**：支持 **极简 / 标准 / 多工具** 三档形态实时切换、**鼠标穿透模式**（按住 `Alt` 临时解锁拖动）、**全屏/游戏自动隐藏**、多显示器独立位置记忆、低额度/等待确认呼吸变色、任务完成轻提示与**贴顶 6px 微光条自动隐藏**（macOS 自动避让顶部菜单栏高度）。
- **Antigravity 侧边栏扩展（基于官方插件规范）**：遵循 Antigravity `SIDECAR_UI_ENTRYPOINT_AUX_PANE` 规范独立开发，内置于 `integrations/antigravity-plugin/`，Windows / macOS 自动识别 `.venv` 路径，桌面端未启动也能通过 24h 增量桥接实时展示三工具状态。
- **原生细节打磨**：**中 / 英文双语界面一键切换**（顶栏 `EN / 中文` 按钮、设置与命令面板同步联动主窗口 + 顶栏胶囊 + 侧边栏扩展 + CLI `--lang en`）、4 套 Signal 信号强调色（薄荷青 / 冰川蓝 / 钛银白 / 琥珀金）多端同步、Windows 托盘动态油表图标 & 全局快捷键、macOS 一键生成带 `.icns` 图标的 **`~/Desktop/AgentWatch.app` / `~/Applications/AgentWatch.app`** 与 **`LaunchAgent` 开机自启**、`Ctrl+K` / `⌘K` 命令面板、**纯本地中英双语 PNG 战绩分享卡导出**、一键脱敏 `.zip` 备份与换机还原。

<a id="zh-quickstart"></a>
### 📦 快速开始

#### Windows 10 / 11
- **方式 A（推荐，免装 Python）**：前往 [GitHub Releases](https://github.com/duxuyango/AgentWatch/releases) 直接下载 **`AgentWatch-v1.2.0-Setup.exe`**（双击一键安装）或 **`AgentWatch-v1.2.0-Portable-win64.zip`**（免安装绿色便携版）。
- **方式 B（轻量源码版，需 Python 3.11+）**：
  1. 下载 **`AgentWatch-v1.2.0-win64.zip`** 并解压到任意目录（例如 `D:\AgentWatch`）。
  2. 双击 **`setup.bat`**（或直接双击 **`start.bat`**）—— 脚本会自动创建独立 `.venv` 虚拟环境、安装依赖并启动 AgentWatch。
  3. 启动后可在 **「偏好设置 → 桌面体验」** 一键创建带专属 `.ico` 图标的桌面 / 开始菜单快捷方式。

```powershell
# 或从源码运行
git clone https://github.com/duxuyango/AgentWatch.git
cd AgentWatch
.\setup.bat
```

<a id="zh-macos"></a>
#### 🍎 macOS 快速开始（Apple Silicon & Intel）
- **方式 A（推荐，免装 Python）**：前往 [GitHub Releases](https://github.com/duxuyango/AgentWatch/releases) 下载 **`AgentWatch-v1.2.0-macOS.dmg`**，拖入 `Applications` 双击即用。
- **方式 B（轻量源码版，需 Python 3.11+）**：
  1. 下载 **`AgentWatch-v1.2.0-macos.zip`** 并解压到任意目录（例如 `~/AgentWatch`）。
  2. 打开终端进入该目录执行一键安装并启动：
     ```bash
     cd ~/AgentWatch
     chmod +x setup.sh start.sh start_dev.sh aw.sh install-antigravity-plugin.sh
     ./setup.sh
     ```
  3. 启动后可在右上角 **「偏好设置 → 桌面体验」** 一键生成原生 **`AgentWatch.app`** 到桌面或 `~/Applications`（支持 Spotlight 与访达直接双击启动），以及一键开启 **macOS `LaunchAgent` 开机自启**。

> **macOS 提示**：首次使用「跑完自动关机」功能时，macOS 可能会弹出一次「允许控制 System Events」系统授权提示，点击允许即可在倒计时结束时免 `sudo` 优雅关机；「自动睡眠 (`pmset sleepnow`)」与「防休眠 (`caffeinate`)」均无需额外权限。

<a id="zh-guide"></a>
### 📖 使用教程（3 分钟上手）

#### 1. 首次启动与勾选监控工具
1. 启动 AgentWatch 后，**左下角自动关机电源开关默认关闭（纯监控模式）**，不会执行任何关机动作，放心常驻。
2. 点击顶部 **「检测本地工具」**，AgentWatch 会自动扫描本机已安装的 Antigravity / Codex / DSH / Claude Code / Cursor / Copilot / Gemini CLI；只勾选你常用的工具放到主泳道，未勾选的不占任何资源。
3. 需要英文界面时，点击顶部 **`EN`** 按钮即可一键切换（主界面、顶栏胶囊、Antigravity 侧边栏同步联动）。

#### 2. 3 秒读懂主界面与核心指标
- **实时泳道状态**：
  - 🟢 **运行中 (`Running`)**：正在输出或执行工具，右侧实时跳动 `tok/s` 与近 60 分钟活跃柱状脉冲。
  - 🟡 **等待确认 (`Waiting`)**：Codex 正在等你批准命令 / 文件修改或回答问题——**不会误判为卡死，也不会触发空闲关机**。
  - 🟠 **疑似停滞 (`Stalled`)**：运行中但超过设定时间无新 Token 产出。
  - ⚪ **空闲 (`Idle`)**：近期任务已完成。
- **配额与成本可信度**：
  - 进度条上的**白色竖线**是「时间节奏游标」：如果剩余额度已经落到竖线左侧，说明消耗偏快；
  - 5h / 7d 窗口超过重置时间后自动标为 **「等待更新」**，避免沿用旧额度误报；
  - 金额标注为 **`等效 API 估算`**（按 `pricing.yaml` 折算，区别于 Plus/Pro 订阅套餐实际月费），悬停任意配额环或金额即可查看数据来源与最后观测时间。
- **项目维度成本排行**：点击左侧 **「📁 项目维度分析」** 图标，按仓库查看 Token 占比、缓存命中率与等效花费；若同一项目有多个分支 / Worktree 目录，点右上角 **「合并路径」** 即可合并归类统计。

#### 3. 顶栏悬浮胶囊（HUD）进阶用法
- 点击顶部胶囊图标（或全局快捷键 `Ctrl+Shift+H`）唤出置顶胶囊；**悬停或点击箭头**展开三工具速览卡，**双击胶囊**直达主窗口，**拖动**会自动按显示器记住位置。
- 在展开卡片右上角或 **偏好设置 → 桌面体验** 中，可随时切换：
  - **三档形态**：`极简`（超窄单行）/ `标准`（速率 + 额度）/ `多工具`（宽屏多槽）；
  - **鼠标穿透**：开启后鼠标直接穿透胶囊点背后代码，按住 **`Alt`** 键即可临时解锁拖动；
  - **全屏 / 游戏自动隐藏**：看全屏视频或打游戏时自动隐藏，退出后自动恢复；
  - **贴顶 6px 自动隐藏**：鼠标移到屏幕最顶边滑出，移开自动收回成极细微光条。

#### 4. 通宵挂机自动关机安全配置（防误关编译 & 审批保护）
1. 点击左侧最下方齿轮打开 **「偏好设置 → 自动关机护航」**，推荐按下面配置：
   - **空闲防抖**：`5 分钟`（全部任务结束后确认连续空闲 5 分钟才开始倒计时）；
   - **卡死 200s 弹窗保护**：开启（遇到任务真卡死时置顶弹出 200 秒倒计时弹窗，可取消或延后等待，恢复产出自动中止）；
   - **后台进程与 CPU 防误关机（强烈建议开启）**：勾选或填入你的编译/训练进程名（如 `cargo, rustc, node, python, msbuild, cmake, ollama`，会自动排除 AgentWatch 自身），并打开 **CPU 负载防误关机（默认 `30%`）**——只要还在跑编译或高负载计算，既不会触发空闲关机，也不会触发卡死关机；
   - **最晚兜底时间（可选）**：如设 `03:30` 自动休眠，防止意外通宵亮屏。
2. 准备挂机离开前，点击**左下角电源圆环**点亮护航模式（状态栏变为 `已守护 X 个工具 · 已防休眠`）。
3. 倒计时全部在**应用内部**完成，只有归零前最后复检全部探针健康、数据新鲜、无活跃进程后才会执行关机；如果中途探针异常或你直接退出 AgentWatch，均会自动撤防，绝不遗留幽灵关机任务。

<a id="zh-mobile-push"></a>
#### 5. 📱 手机推送接收教程（7 大通道，1 分钟配通）

无需自建服务器，按你常用的手机或聊天软件任选一种即可接收「任务完成战报 / 卡死 200s 预警 / 等待审批提醒 / 额度预算预警」：

| 手机 / 软件 | 推荐通道 | 获取 Key 步骤（**只需填 Key，无需手写完整网址**） |
| --- | --- | --- |
| **iPhone / iPad（最推荐）** | **`Bark (iOS 推送)`** | App Store 安装免费应用 **Bark** → 复制你的设备 Key 填入即可（自建 Bark 也兼容填完整地址，支持锁屏时效性穿透提醒） |
| **个人微信（安卓 & 苹果）** | **`Server酱 (微信推送)`** | 打开 [sct.ftqq.com](https://sct.ftqq.com/) 微信扫码登录 → 复制 `SCT...`（或 Server酱³ `sctp...`）的 **SendKey** 直接填入即可 |
| **企业微信** | **`企业微信群机器人`** | 建一个个人群 → 群设置 → 添加群机器人 → 复制 `key=` 后面的 Key 填入即可（也兼容整条链接） |
| **飞书** | **`飞书自定义机器人`** | 建一个个人群 → 群设置 → 群机器人 → 添加「自定义机器人」（可选关键词 `AgentWatch`）→ 复制 `hook/` 后面的 Key 填入即可 |
| **钉钉** | **`钉钉自定义机器人`** | 建一个个人群 → 智能群助手 → 添加「自定义机器人」（安全设置选**自定义关键词**填 `AgentWatch`）→ 复制 `access_token=` 后的 Token 填入即可 |
| **Telegram** | **`Telegram Bot`** | 找 `@BotFather` 建 Bot 拿 `Bot Token`，找 `@userinfobot` 查数字 `Chat ID` |
| **自建服务 / n8n / HomeAssistant** | **`通用 JSON Webhook`** | 填写你的 HTTP(S) POST 接口，AgentWatch 会推送结构化 JSON（含 `title / message / event / level`） |

**配置步骤**：
1. 打开 **「偏好设置 → 通知与手机推送」**，打开 **「启用告警自动推送」**。
2. 选择上面对应的通道并粘贴地址，勾选想推送的事件（推荐全选，特别是 **☑️ 关机/兜底倒计时** 与 **☑️ 等待用户确认提醒**）。
3. 点击 **「发送测试通知」**，确认手机秒收测试消息后，点击底部 **「保存并应用」**（Webhook 地址会自动通过 **Windows DPAPI** / **macOS Keychain** 加密存储）。
4. 平时也可以随时点顶部 **「战报 → 推送到手机」** 或运行 `.\aw.bat report --hours 24 --push` 手动发一份近 24 小时汇总战报。

#### 6. 维护、排查与换机迁移
- **历史统计异常 / 升级去重重算**：设置 → **「数据备份与换机迁移 → 重建本地统计库」** 一键重算。
- **遇到 Bug 需要排查或提 Issue**：设置 → **「导出脱敏诊断包 (.zip)」**（或按 `Ctrl+K` 搜索「诊断」），会自动清除用户名、家目录路径与所有密钥。
- **换电脑迁移**：设置 → **「导出完整备份 (.zip)」**（默认自动脱敏清除 API Key 与 Webhook Token），在新电脑直接导入还原（支持 Windows ↔ macOS 互导）。

<a id="zh-sidebar"></a>
### 🧩 Antigravity 侧边栏扩展（基于官方插件规范）

仓库内置了基于 Antigravity 插件规范独立开发的跨平台侧边栏扩展（[integrations/antigravity-plugin](integrations/antigravity-plugin)），无需手工修改任何路径：

- **Windows**：双击根目录下的 **`install-antigravity-plugin.bat`**
- **macOS**：终端运行 **`./install-antigravity-plugin.sh`**

脚本会自动将扩展安装到 `~/.gemini/config/plugins/agentwatch/` 并写入当前 AgentWatch 安装路径；在 Antigravity 插件管理中启用/刷新即可在侧边栏实时查看 Antigravity / Codex / DSH 速率、配额、上下文与自动关机控制。

<a id="zh-cli"></a>
### ⌨️ CLI 极速状态条与外部联动

Windows 使用 `.\aw.bat`，macOS 使用 `./aw.sh`（也可在虚拟环境中直接运行 `agentwatch`）：

```bash
# 1 行精简状态条（适合接入 zsh / Starship / Oh-My-Posh / PowerShell / Claude statusline）
./aw.sh status --compact
# 示例输出: AGY:RUN 42t/s CTX25% | CDX:91%(5h) | DSH:IDLE | Today:7.5M $4.95

# 终端详细状态表（支持 --lang en / --lang zh）
./aw.sh status --lang zh

# JSON 结构化输出 / 强制直读最新状态
./aw.sh status --json --live

# 命令行汇总近 24h 战报并推送到手机 Webhook
./aw.sh report --hours 24 --push
```

此外，引擎每次轮询都会原子写入 `data/state.json`，方便 SwiftBar / SketchyBar / Rainmeter / StreamDeck 或任意脚本零成本读取。

### 🔌 扩展与自定义

- **自定义模型单价与上下文上限**：直接编辑根目录 [pricing.yaml](pricing.yaml)（或在设置内点「编辑价格表」）。
- **自定义工具插件**：将 `.py` 插件放入 `plugins/` 目录并暴露 `register(registry, config)`，详见 [plugins/README.md](plugins/README.md)。
- **重建本地统计库**：设置 → **「重建本地统计库」**，一键清理旧账本并按最新去重规则重扫本地日志。
- **数据备份与迁移**：设置 → **「数据备份与换机迁移 (.zip)」**，支持 Windows ↔ macOS 跨系统迁移，默认自动脱敏清除 API Key 与 Webhook Token。

<a id="zh-privacy"></a>
### 🔒 隐私与安全承诺

- **严格本地只读**：仅以只读方式解析本机 AI 工具会话日志与数据库，绝不修改任何宿主应用文件、配置或进程内存。
- **数据不出本机**：统计账本（`data/metrics.db`）与配置（`data/config.yaml`）全部保存在本机目录；除你主动配置并开启的外部额度接口、官方状态页雷达与手机 Webhook 推送外，不发起任何联网请求。
- **凭据隔离与一键脱敏诊断**：API Key 与 Webhook 凭据在 Windows 下自动使用 **Windows DPAPI** 加密保存、在 macOS 下自动存入 **macOS Keychain**，绝不明文落盘；设置内置 **「导出脱敏诊断包 (.zip)」**，自动清除用户名、家目录与密钥后用于安全排查问题；冷启动与备份还原后自动关机开关始终强制重置为关闭状态。

### 🧪 运行测试

```bash
# Windows
.\.venv\Scripts\pip.exe install -e ".[dev]"
.\.venv\Scripts\pytest.exe -v

# macOS
./.venv/bin/pip install -e ".[dev]"
./.venv/bin/pytest -v
```

---

<a id="en"></a>
## 🇺🇸 English

> [Why AgentWatch](#en-why) · [Supported Agents](#en-matrix) · [Key Features](#en-features) · [Quick Start](#en-quickstart) · [User Guide](#en-guide) · [Mobile Push Setup](#en-mobile-push) · [Sidebar Extension](#en-sidebar) · [CLI Statusline](#en-cli) · [Privacy](#en-privacy) · [↑ 返回顶部 / Back to Top](#agentwatch)

<p align="center">
  <img src="assets/screenshots/dashboard-overview-en.png" alt="AgentWatch Dashboard Overview (English)" width="100%" />
</p>

<a id="en-why"></a>
### ✨ Why AgentWatch?

When running long or overnight jobs across **Antigravity**, **Codex**, **DSH (DeepSeek Harness)**, and **Claude Code / Copilot / Cursor / Gemini CLI**, it's hard to know:

- Which agent is still active vs. silently stalled, along with live generation throughput (`tok/s`, `TPM`, `TTFT`) and active subagents;
- How much 5-hour / 7-day rolling quota remains, whether the latest snapshot has passed its reset window, and whether your burn rate will **exhaust quota before reset**;
- When long contexts are nearing window limits, when prompt cache hit rate suddenly collapses, and how API-equivalent spend compares against flat-rate subscriptions;
- How to **auto-shutdown or sleep overnight** once everything finishes — without accidentally killing background builds or leaving orphaned OS shutdown timers behind.

**AgentWatch** solves all of this **100% locally and read-only** with **zero host injection** on both **Windows 10/11** and **macOS (Apple Silicon & Intel)**. With the shutdown switch off (the default), it runs purely as a lightweight live monitor; toggle it on to arm Keep-Awake, an in-app fail-safe countdown, 200s Stall-Guard popups, and mobile completion briefings.

<a id="en-matrix"></a>
### 📊 Supported Agents & Capabilities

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

<a id="en-features"></a>
### 🚀 Key Features

- **Multi-Agent Live Telemetry & Incremental Engine**: Native read-only monitoring for **Antigravity**, **Codex**, and **DSH**, plus auto-discovery for **Claude Code**, **GitHub Copilot**, **Cursor**, **Gemini CLI**, and `plugins/`. Uses persistent **byte-offset file cursors** (handling partial lines & log rotation atomically), a materialized SQLite **`daily_summary`** rollup table, and tiered polling intervals for near-zero idle CPU.
- **Explicit `Waiting` (User Action Required) State**: Detects pending command/patch approvals and user-input prompts, displays a dedicated gold **`Waiting`** indicator, fires optional desktop/webhook alerts, and never false-triggers stall shutdown or idle countdown while waiting on you.
- **Project / Repo Dimension Analytics**: Dedicated **Projects** tab ranking repos by tokens, cache hit rate, API-equivalent spend, cache savings, and sessions — with 1-click **Merge Paths** alias rules for multi-branch/worktree workflows.
- **Floating Topbar Capsule HUD Pro**: Switch live between **Minimal / Standard / Multi-Tool** capsule modes, enable **Click-Through** (hold `Alt` to drag), **Fullscreen / Game Auto-Hide**, per-monitor saved positions, status-reactive glow, completion micro-toast, and **6px edge auto-dock**.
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

<a id="en-quickstart"></a>
### 📦 Quick Start

#### Windows 10 / 11
- **Option A (Recommended, No Python Required)**: Download **`AgentWatch-v1.2.0-Setup.exe`** or **`AgentWatch-v1.2.0-Portable-win64.zip`** from [GitHub Releases](https://github.com/duxuyango/AgentWatch/releases).
- **Option B (Source / venv, Python 3.11+)**: Download & unzip **`AgentWatch-v1.2.0-win64.zip`**, then double-click **`setup.bat`** (or **`start.bat`**).

#### 🍎 macOS (Apple Silicon & Intel)
- **Option A (Recommended, No Python Required)**: Download **`AgentWatch-v1.2.0-macOS.dmg`** from [GitHub Releases](https://github.com/duxuyango/AgentWatch/releases) and drag `AgentWatch.app` into `Applications`.
- **Option B (Source / venv, Python 3.11+)**: Download & unzip **`AgentWatch-v1.2.0-macos.zip`** (or clone this repo), then run:
  ```bash
  cd ~/AgentWatch
  chmod +x setup.sh start.sh start_dev.sh aw.sh install-antigravity-plugin.sh
  ./setup.sh
  ```
- Inside **Settings → Desktop**, click once to create a native **`AgentWatch.app`** bundle on Desktop or `~/Applications` (with custom `.icns` icon) and enable **macOS `LaunchAgent`** login startup.

> **macOS note**: On first auto-shutdown trigger, macOS may ask once for permission to control `System Events` so shutdown completes gracefully without `sudo`. Sleep (`pmset sleepnow`) and Keep-Awake (`caffeinate`) require no extra prompts.

<a id="en-guide"></a>
### 📖 User Guide (Get Started in 3 Minutes)

#### 1. First Launch & Choosing Agents
1. AgentWatch always starts in **Monitor-Only mode** (bottom-left Auto-Shutdown switch is OFF by default), so it will never shut down your machine unexpectedly.
2. Click **Detect Tools** in the topbar to scan locally installed agents (Antigravity, Codex, DSH, Claude Code, Cursor, GitHub Copilot, Gemini CLI) and pin only the ones you actively use — disabled providers consume zero resources.
3. Click **`EN` / `中文`** in the topbar anytime to toggle UI language across Dashboard, Floating HUD, and Antigravity Sidebar simultaneously.

#### 2. Reading Live Status, Quotas & Project Costs
- **Live Lane States**: 🟢 **`Running`** (live `tok/s` + 60-min pulse bars), 🟡 **`Waiting`** (agent is paused waiting for your command/patch approval or input — **blocks idle shutdown and never false-triggers stall shutdown**), 🟠 **`Stalled`** (active with no new token output past threshold), ⚪ **`Idle`**.
- **Quota Pacing & Freshness**: The white vertical tick on quota bars marks elapsed window time (spot fast burn at a glance). Expired 5h/7d windows display **`Awaiting update`** instead of stale warnings. Spend is clearly labeled **`API equiv. est.`** (`pricing.yaml`) vs. flat-rate subscriptions, with source & last-observed tooltips on hover.
- **Projects Tab**: Open the **Projects** icon in the left rail to rank repositories by tokens, cache hit rate, API-equivalent cost, and cache savings — click **Merge Paths** to combine multiple branch/worktree directories under one project name.

#### 3. Floating Topbar Capsule (HUD) Pro Tips
- Click the topbar HUD icon (or `Ctrl+Shift+H` on Windows) to show the floating capsule; hover/click chevron to expand, double-click to open the full dashboard, and drag to remember position per monitor.
- Switch live between **Mini / Std / Multi** modes from the expanded header or **Settings → Desktop**, and toggle **Click-Through** (hold `Alt` to temporarily unlock dragging), **Auto-Hide in Games / Fullscreen**, or **6px Top-Edge Auto-Dock**.

#### 4. Safe Overnight Auto-Shutdown (Build-Safe & Approval-Safe)
1. Open **Settings → Auto-Shutdown Guard** and configure:
   - **Idle Debounce**: e.g. `5 min`;
   - **200s Stall-Guard Modal**: enabled (pops to front with Cancel / Snooze; auto-aborts if token output resumes);
   - **Background Process & CPU Protection (Recommended for builds/training)**: add compiler/worker names (e.g. `cargo, rustc, node, python, msbuild, cmake, ollama` — AgentWatch excludes itself automatically) and enable **CPU Load Guard (`30%`)** so active builds pause both idle and stall countdowns;
   - **Overnight Deadline (Optional)**: set a hard sleep/shutdown cap (e.g. `03:30`).
2. Before leaving your desk, click the **bottom-left Power Ring** to arm Keep-Awake and guard mode. Countdowns run strictly **in-app** (re-checking probe health, data freshness, and active processes before firing OS shutdown), so exiting AgentWatch or hitting a probe error safely disarms everything.

<a id="en-mobile-push"></a>
#### 5. 📱 Mobile Push Notifications (7 Channels, 1-Minute Setup)

Receive **Completion Briefings**, **200s Stall Alerts**, **Waiting-for-Approval Alerts**, and **Quota/Budget Warnings** directly on your phone with zero self-hosted server:

| Device / App | Channel | How to Get Your Key (**Key-only supported; full URLs also work**) |
| --- | --- | --- |
| **iPhone / iPad (Recommended)** | **`Bark`** | Install free **Bark** from App Store → paste your device Key directly (full self-hosted URL also supported) |
| **Telegram** | **`Telegram Bot`** | Create a bot via `@BotFather` for the `Bot Token`, get your numeric `Chat ID` via `@userinfobot` |
| **WeChat (Personal)** | **`ServerChan`** | Sign in at [sct.ftqq.com](https://sct.ftqq.com/) → paste your `SCT...` (or v3 `sctp...`) **SendKey** directly |
| **Feishu / Lark** | **`Feishu Bot`** | Create a personal group → Bots → Add Custom Bot (keyword `AgentWatch`) → paste the hook Key (or full URL) |
| **DingTalk** | **`DingTalk Bot`** | Create a personal group → Group Assistant → Add Custom Bot (keyword `AgentWatch`) → paste `access_token` (or full URL) |
| **WeCom** | **`WeCom Bot`** | Create a personal group → Add Group Bot → paste the `key` (or full URL) |
| **Custom / n8n / Home Assistant** | **`Generic JSON`** | Any HTTP(S) POST endpoint — receives structured JSON (`source`, `event`, `title`, `message`, `level`) |

**Setup**: Open **Settings → Notifications & Mobile Push** → enable **Auto Push** → pick your channel & paste URL → check desired events (including **Waiting-for-User Alert**) → click **Send Test Notification** to verify → **Save & Apply** (credentials are automatically encrypted at rest via **Windows DPAPI** / **macOS Keychain**).

#### 6. Maintenance, Diagnostics & Migration
- **Rebuild Local Ledger**: **Settings → Data Backup → Rebuild Local Ledger** cleanly wipes and re-parses local logs.
- **Safe Bug Reports**: **Settings → Export Diagnostics (.zip)** (or `Ctrl+K` → Diagnostics) exports a privacy-scrubbed diagnostic bundle with usernames, home paths, and secrets automatically redacted.
- **Cross-Platform Backup**: Export/restore sanitized `.zip` backups seamlessly between Windows and macOS.

<a id="en-sidebar"></a>
### 🧩 Antigravity Sidebar Extension (Built on Official Plugin Spec)

An independent cross-platform sidebar extension built on Antigravity's `SIDECAR_UI_ENTRYPOINT_AUX_PANE` spec is bundled in [integrations/antigravity-plugin](integrations/antigravity-plugin):

- **Windows**: Double-click **`install-antigravity-plugin.bat`**
- **macOS**: Run **`./install-antigravity-plugin.sh`**

<a id="en-cli"></a>
### ⌨️ CLI Statusline & `state.json`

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

### 🔌 Customization & Extensions

- **Custom Pricing & Context Windows**: Edit [pricing.yaml](pricing.yaml) directly (or open it from Settings).
- **Custom Agent Plugins**: Drop a `.py` file exposing `register(registry, config)` into `plugins/` (see [plugins/README.md](plugins/README.md)).
- **Rebuild Local Ledger**: Use **Settings → Rebuild Local Ledger** to wipe stale rows and cleanly re-scan local logs.
- **Sanitized Backup & Migration**: Export/import a cross-platform `.zip` backup (Windows ↔ macOS) with API keys and webhook secrets stripped by default.

<a id="en-privacy"></a>
### 🔒 Privacy & Local-First Design

- Strictly read-only access to local agent logs and SQLite stores — never modifies host binaries, shortcuts, or internal databases.
- Zero telemetry: all analytics (`data/metrics.db`) and configs stay local.
- Secrets (API keys, webhook URLs/tokens) are protected at rest via **Windows DPAPI** / **macOS Keychain**, never logged, and automatically stripped in backup `.zip` files and **1-click Sanitized Diagnostics (`AgentWatch-diagnostics-*.zip`)**.

---

## 📄 开源协议 / License

Licensed under the [MIT License](LICENSE).

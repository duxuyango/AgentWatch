/**
 * AgentWatch Bilingual i18n Engine (zh-CN / en-US).
 *
 * Provides:
 * - Precision exact-match, template-regex, and longest-phrase Chinese -> English localization
 * - Lossless WeakMap-backed DOM & MutationObserver translator (toggling back to zh restores exact original text)
 * - Bilingual formatters (tokens, relative timestamps) & language state persistence
 */
(function (global) {
  'use strict';

  const MONTHS_EN = ['', 'Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const CJK_RE = /[\u4e00-\u9fff]/;

  // 1. Exact whole-string translations (trimmed)
  const EXACT_MAP = {
    // Weekdays & Heatmap legend
    '一': 'Mon', '三': 'Wed', '五': 'Fri',
    '少': 'Less', '多': 'More',
    '快捷命令面板 (Ctrl+K)': 'Command Palette (Ctrl+K)',
    '快捷命令面板 (⌘K)': 'Command Palette (⌘K)',
    '活跃任务、上下文健康、配额与模型明细': 'Active tasks, context health, quotas & models',
    '正在采集实时 TPS（每 15 秒更新一次）...': 'Sampling live TPS (updates every 15s)...',
    '秒后关机': 'sec left',
    '长时间无产出': 'No output',
    '推送失败': 'Push failed',
    '本地': 'Local',
    '界面语言': 'Interface Language',
    '切换界面语言（中文 / English）': 'Switch Language (中文 / English)',
    '即时同步至主界面、顶栏悬浮胶囊与侧边栏插件': 'Instantly synced to Dashboard, Topbar HUD & Antigravity Sidebar',
    '语言': 'Lang',
    '你的DeviceKey': 'YourDeviceKey',
    '等待更新': 'Awaiting update',
    '已过重置时间，等待下次调用确认': 'Past reset window — awaiting next model call',
    '已过重置时间，等待下次调用更新': 'Past reset window — awaiting next model call',
    '等效 API 估算': 'API equiv. est.',
    '按本地 pricing.yaml 估算的等效 API 成本；Codex Plus / Pro 等订阅套餐按月费计费，非额外扣费': 'Equivalent API cost estimated via pricing.yaml; subscription plans (Codex Plus/Pro) are billed flat-rate',
    '按本地 pricing.yaml 估算的等效 API 成本；订阅用户按套餐计费': 'Estimated API-equivalent cost via local pricing.yaml (not extra charge for subscription plans)',
    '重建本地统计库（修复重复或过期统计）': 'Rebuild Local Ledger (Fix Duplicate Stats)',
    '正在清空缓存并重新解析本地会话日志...': 'Clearing cache & re-parsing local session logs...',
    '已重建本地统计数据库': 'Rebuilt Local Ledger',
    '重建完成': 'Ledger rebuilt', '重建失败': 'Rebuild failed',
    '倒计时期间异常，已中止自动关机': 'Error During Countdown — Shutdown Aborted',
    '取消系统关机命令返回失败': 'OS Cancel-Shutdown Command Failed',
    '中止倒计时但系统取消关机失败': 'Countdown Aborted, OS Cancel Failed',
    '自动关机/休眠执行失败': 'Power Action Failed',
    '探针异常或超时，已暂停自动关机': 'Probe Error or Stale Data — Shutdown Paused',
    // Nav & topbar
    '总览': 'Overview', '趋势': 'Trends', '趋势与明细': 'Trends & Daily',
    '会话': 'Sessions', '会话记录': 'Sessions', '设置': 'Settings', '偏好设置': 'Preferences',
    '今日': 'Today', '昨日': 'Yesterday', '本周': 'This Week', '本月': 'This Month',
    '7天': '7D', '7 天': '7D', '30天': '30D', '30 天': '30D', '90 天': '90D', '1 年': '1Y',
    '全部': 'All', '更多 ▾': 'More ▾', '今年累计': 'This Year',
    '战报': 'Reports', '分享卡': 'Share Card', '检测本地工具': 'Detect Tools',
    '立即刷新': 'Refresh Now', '最小化': 'Minimize', '关闭': 'Close',
    '关闭窗口': 'Close Window', '关闭（缩回系统托盘）': 'Close (Minimize to Tray)',
    '自定义工具泳道': 'Customize Tool Lanes', '显示 / 隐藏迷你置顶浮窗': 'Toggle Topbar Capsule HUD',
    '查看挂机护航战报与历史摘要': 'View Run Reports & Summaries',
    '一键生成 AI 编程战绩分享卡 (PNG)': 'Generate AI Coding Share Card (PNG)',
    '扫描本机已安装的 AI 工具': 'Scan Local AI Coding Tools',
    '点击调整预算预警线': 'Click to Configure Budget Caps',
    '正在同步本地状态...': 'Syncing local telemetry...',
    '跑完自动关机开关': 'Auto-Shutdown Guard Toggle',
    '跑完自动关机：关（纯监控）': 'Auto-Shutdown: OFF (Monitor Only)',
    '已开启自动关机托管': 'Auto-Shutdown Guard Armed',
    '开启关机护航': 'Arm Shutdown Guard', '调整设置': 'Settings', '取消关机': 'Cancel Shutdown',
    // Lanes & status badges
    '实时泳道 · 近 60 分钟脉冲 · 实时 TPS · 配额': 'LIVE LANES · 60M PULSE · LIVE TPS · QUOTAS',
    '点击任意泳道查看详情': 'Click any lane for details',
    '运行中': 'Running', '空闲': 'Idle', '停滞': 'Stalled', '疑似停滞': 'Stalled?',
    '异常': 'Error', '正常': 'Operational', '未知': 'Unknown', '未连通': 'Unreachable',
    '跑': 'RUN', '思考…': 'Thinking…', '思考中…': 'Thinking…',
    '同步中': 'Syncing', '实时同步': 'Live Sync', '实时只读': 'Live Read-Only',
    '现在': 'Now', '详情': 'Details', '日详情': 'Day Detail',
    '未配置': 'Not configured', '待配置': 'Setup', '未检测到': 'Not detected',
    '已检测': 'Detected', '已排除': 'Ignored', '盯防中': 'Pinned', '盯防': 'Pin', '排除': 'Ignore',
    '取消盯防': 'Unpin', '恢复纳入': 'Unignore', '清除规则': 'Clear Rules',
    '官方异常': 'Outage', '上游异常': 'Upstream Issue', '缓存骤降': 'Cache Drop',
    '早于重置': 'Before Reset', '节奏充裕': 'On Track', '达预警线': 'Alert', '已超支': 'Exceeded',
    '极佳': 'Excellent', '良好': 'Good', '一般': 'Fair', '偏低': 'Low',
    '刚刚': 'Just now', '暂无记录': 'No activity', '无记录': 'No data', '暂无数据': 'No data',
    '暂无近期任务': 'No recent tasks', '暂无近期记录': 'No recent activity',
    '暂无历史会话': 'No sessions yet', '暂无逐轮记录': 'No turn history',
    '暂无模型数据': 'No model data', '暂无模型速率记录': 'No model speed data',
    '暂无 Token 构成数据': 'No token breakdown data', '暂无配额数据': 'No quota data',
    '暂无匹配的会话记录': 'No matching sessions', '暂未检测到工具': 'No tools detected',
    '暂未检测到已知本地工具': 'No known local tools detected',
    '当日无会话': 'No sessions on this day', '当日无记录': 'No activity on this day',
    '当前区间暂无每日记录': 'No daily records in this window',
    '当前周期暂无模型记录': 'No model records in this period',
    '当前周期暂无用量记录': 'No usage records in this period',
    '当前周期暂无项目记录': 'No project records in this period',
    '该周期暂无会话花费记录': 'No session cost records in this period',
    // Usage & right stack
    '曲线': 'Area', '柱状': 'Bar', 'K 线': 'Candlestick', '实时 TPS': 'Live TPS',
    '实时速率': 'LIVE SPEED', '缓存效率': 'CACHE EFFICIENCY', '额度与预算预警': 'QUOTA & BUDGET ALERTS',
    '设预算': 'Set Budget', '去设置': 'Configure',
    '命中': 'Hit', '未命中': 'Miss', '评级': 'Grade', '省 $0.00': 'Saved $0.00',
    '缓存命中': 'Cache Hit', '未命中输入': 'Uncached In', '输出': 'Output', '思考': 'Thinking',
    '输出速率': 'Output Speed', '吞吐 TPM': 'Throughput', '今日花费': 'Today Cost',
    '今日 Token': 'Today Tokens', '今日估算花费': 'Today Est. Cost',
    '活跃时长 · 消息数': 'Active Time · Messages',
    '活跃天数': 'Active Days', '连续天数': 'Streak', '活跃时间': 'Active Time',
    '总 Token': 'Total Tokens', '主力模型': 'Top Model', '常用模型': 'Top Model',
    '消息数': 'Messages', '消息': 'Messages', '估算花费': 'Est. Cost', '花费': 'Cost', '成本': 'Cost',
    '缓存命中率': 'Cache Hit Rate', '峰值单日': 'Peak Day', '峰值输出速率': 'Peak Speed', '活跃工具': 'Active Tools',
    'Token 活动': 'Token Activity', '用量归因': 'Usage Attribution', '省钱与效率体检': 'Efficiency & Savings Insights',
    '每天': 'Daily', '每周': 'Weekly', '累计': 'Cumulative',
    '工具': 'Tool', '模型': 'Model', '项目': 'Project', '按工具': 'By Tool', '按模型': 'By Model',
    '点击任意方块在右侧抽屉查看当日明细': 'Click any cell to inspect 24h breakdown',
    '悬停查看精确数值 · 点击方块打开右侧 24 小时日详情': 'Hover for exact values · Click any cell for 24h detail drawer',
    '基于本地账本自动诊断高开销会话、长上下文与模型替换空间': 'Local-only diagnostics for costly sessions, long contexts & lighter-model savings',
    '点击切换左侧大图为 60 点实时 TPS 走势': 'Click to toggle 60-point Live TPS chart',
    '最近一次首字响应延迟 (TTFT)': 'Latest Time-to-First-Token (TTFT)',
    '最近首字响应延迟 (TTFT)': 'Latest Time-to-First-Token (TTFT)',
    '当前活跃子代理数量': 'Active subagents', '当前工具实时输出速度 (Tokens/秒)': 'Live output speed (tokens/sec)',
    // Trends & Sessions tables
    '趋势分析': 'Trends Analytics', '每日明细': 'Daily Breakdown',
    '导出 CSV': 'Export CSV', '导出 JSON': 'Export JSON',
    '图表:': 'Chart:', '指标:': 'Metric:', '分组:': 'Group:', '区间:': 'Range:', '工具:': 'Tool:',
    '日期': 'Date', '主要工具': 'Top Tool', '环比': 'DoD',
    '活跃与近期会话': 'Active & Recent Sessions', '全部工具': 'All Tools',
    '搜索项目 / 模型 / 会话...': 'Search project / model / session...',
    '状态': 'Status', '项目 / 会话': 'Project / Session', '缓存': 'Cache', '速度': 'Speed', '最近活跃': 'Last Active',
    '当日总 Token': 'Day Total Tokens', '当日估算花费': 'Day Est. Cost', '当日项目 / 会话': 'Day Projects / Sessions',
    '小时分布（悬停查看）': 'Hourly Breakdown (Hover)', '模型分布': 'Model Breakdown',
    '当前状态': 'Status', '活跃任务': 'Active Tasks', '近期会话（点击下钻）': 'Recent Sessions (Click to inspect)',
    '最近调用记录（最多 30 条）': 'Recent Calls (up to 30)', '单会话详情': 'Session Detail', '会话详情': 'Session Detail',
    '上下文窗口与缓存健康': 'Context Window & Cache Health', '关机护航单会话规则': 'Single-Session Shutdown Rule',
    '仅盯防此会话': 'Pin Only This Session', '排除此会话（不阻塞自动关机）': 'Ignore Session (Don\'t Block Shutdown)',
    '自动关机仅盯防此会话': 'Pin this session for auto-shutdown', '排除关机': 'Ignore',
    '高开销会话 Top 3': 'Top 3 Costliest Sessions', '缓存健康 & 长上下文': 'Cache Health & Long Contexts',
    '轻量模型替换空间': 'Lighter Model Savings Potential', '按 50% 常规轮次估算': 'Est. on 50% routine turns',
    '当前模型搭配已很经济，暂无显著降本替换项': 'Current model mix is already cost-efficient',
    '无 ≥70% 超长上下文会话，上下文控制健康': 'No ≥70% long-context sessions — healthy window usage',
    // Modals & Command Palette & Share Card
    '本地工具检测与泳道管理': 'Local Tool Detection & Lanes',
    '检查 / 刷新': 'Scan / Refresh',
    '选择要放到实时泳道并持续监控的工具，未启用的不占资源': 'Select tools to pin & monitor on Live Lanes; disabled tools use zero resources',
    '全部任务已结束，即将关机': 'All tasks completed — shutting down soon',
    '点击右侧可立即取消': 'Click Cancel on the right to abort', '点击右侧按钮可立即中止': 'Click right button to abort',
    '检测到任务疑似卡死': 'Possible Stalled Task Detected',
    '检测到任务疑似卡死（演练预览）': 'Stalled Task Detected (Dry-Run Preview)',
    '任务已持续无新 Token 产出，系统即将自动关机。': 'No new token output detected — scheduled to shut down automatically.',
    '若任务在倒计时内恢复产出，将自动中止关机并继续护航': 'If output resumes before 0s, shutdown aborts automatically',
    '若任务恢复产出将自动中止关机': 'Auto-aborts if output resumes',
    '兜底模式不会因任务仍在运行而自动中止，请点击「取消关机」接管': 'Deadline cap will not auto-abort on activity; click Cancel Shutdown to take over',
    '演练预览模式 · 真实场景下，任务若恢复产出将自动中止关机': 'Dry-run preview · In real mode, resumed output auto-aborts shutdown',
    '继续等待': 'Snooze', '关闭预览': 'Close Preview', '预览弹窗': 'Preview Modal',
    '输入命令、工具名、主题或会话关键词...': 'Type a command, tool, theme, or session...',
    '↑ ↓ 选择 · Enter 执行': '↑ ↓ Navigate · Enter Run', 'AgentWatch 快捷命令': 'AgentWatch Command Palette',
    '无匹配命令或会话': 'No matching commands or sessions',
    'AI 编程战绩分享卡（纯本地渲染 PNG）': 'AI Coding Wrapped Share Card (Local PNG)',
    '隐私模式（隐藏具体美元花费）': 'Privacy mode (hide exact USD cost)',
    '复制图片': 'Copy Image', '保存 PNG 海报': 'Save PNG Poster',
    '已保存 PNG 海报': 'PNG poster saved', '已复制到剪贴板，可直接粘贴发送': 'Copied to clipboard — ready to paste',
    '复制受限，请点右侧保存 PNG': 'Clipboard blocked — use Save PNG',
    '当前环境不支持直接复制，请点右侧保存 PNG': 'Clipboard unsupported — use Save PNG',
    // Command Palette entries & tags
    '动作': 'Action', '护航': 'Guard', '导航': 'Nav', '主题': 'Theme', '分享': 'Share', '导出': 'Export',
    '立即刷新全部数据': 'Refresh All Telemetry', '重新扫描运行态、用量与配额': 'Re-scan activity, usage & quotas',
    '打开偏好设置': 'Open Preferences', '自动关机、Webhook 推送、主题、备份与快捷键': 'Auto-shutdown, webhooks, themes, backup & hotkeys',
    '查看护航战报与晨报': 'View Run Reports & Briefings', '查看最近一次挂机汇总或一键推送到手机': 'Review recent overnight runs or push to mobile',
    '生成 AI 编程战绩分享卡 (PNG)': 'Generate Share Card (PNG)', '纯本地导出石墨黑高颜值战绩海报图片': 'Render local graphite-dark Wrapped PNG card',
    '刷新上游官方服务故障雷达': 'Refresh Upstream Outage Radar', '立即检测 Google AI / OpenAI / DeepSeek / Anthropic 状态': 'Check Google AI / OpenAI / DeepSeek / Anthropic status now',
    '切换「跑完自动关机」总开关': 'Toggle Auto-Shutdown Guard', '当前：已开启护航': 'Current: Guard Armed', '当前：纯监控模式': 'Current: Monitor Only',
    '显示 / 隐藏顶栏超薄胶囊': 'Toggle Topbar Capsule HUD', '在屏幕顶部置顶显示三工具实时胶囊': 'Pin ultra-slim floating telemetry capsule at top of screen',
    '检测本地 AI 工具': 'Detect Local AI Tools', '扫描本机安装的 Agent 并自定义监控泳道': 'Scan installed agents & customize Live Lanes',
    '切换到：总览视图': 'Switch View: Overview', '实时泳道、速率、用量与效率体检': 'Live lanes, speed, usage & efficiency insights',
    '切换到：趋势与明细': 'Switch View: Trends', '柱状图、K 线与每日明细导出': 'Stacked bars, candlesticks & daily CSV/JSON export',
    '切换到：会话记录': 'Switch View: Sessions', '搜索、下钻或配置单会话盯防/排除': 'Search, drill down & pin/ignore sessions',
    '导出账单报表 (CSV)': 'Export Usage Report (CSV)', 'Excel 可直接打开的 UTF-8 账单明细': 'UTF-8 CSV ready for Excel',
    '同步应用至主界面、顶栏胶囊、侧边栏与托盘图标': 'Synced across Dashboard, Topbar HUD, Sidebar & Tray',
    // Themes
    '薄荷青': 'Mint', '冰川蓝': 'Glacier', '钛银白': 'Titanium', '琥珀金': 'Amber',
    // Settings sheet
    '跑完自动关机 & 卡死保护': 'Auto-Shutdown & Stall Protection',
    '纳入监测工具': 'Watched Tools', '请先启用工具': 'Enable a tool first',
    '全部空闲等待时长': 'Idle Debounce Wait', '结束后执行动作': 'Action When Done',
    '自动关机': 'Shut Down', '自动休眠': 'Hibernate / Sleep', '仅提示（不关机）': 'Notify Only',
    '卡死 / 停滞检测（弹窗自动关机）': 'Stall Detection (Countdown Modal)',
    '无新产出判定时长': 'Stall Threshold', '卡死弹窗倒计时 (秒)': 'Stall Modal Countdown (s)',
    '后台进程防误关机（这些进程运行期间暂缓关机）': 'Background Process Guard (Pause shutdown while running)',
    '逗号分隔进程名或脚本关键词，如 train.py, python.exe': 'Comma-separated process names/keywords, e.g. train.py, cargo',
    '高 CPU 负载暂缓关机': 'High CPU Load Guard', '忙碌判定阈值 (%)': 'Busy CPU Threshold (%)',
    '最晚兜底时间保护': 'Overnight Deadline Safety Cap', '最晚时间 (24h)': 'Deadline Time (24h)',
    '到点执行动作': 'Deadline Action', '强制休眠': 'Sleep / Hibernate', '强制关机': 'Shut Down', '仅弹窗提醒': 'Alert Only',
    '结束前自定义命令（可选，进入倒计时时先执行）': 'Post-Run Hook Command (Optional, runs before countdown)',
    '如：git status': 'e.g. git status',
    '结束时自动汇总并推送护航战报': 'Auto-generate & push Run Summary Report',
    '演练模式（测试不真关机）': 'Dry-Run Mode (Simulate without shutting down)',
    '说明：开启左下角自动关机总开关后生效；纯监控模式下仅提示不关机。': 'Takes effect only when bottom-left Auto-Shutdown switch is ON; monitor-only mode never shuts down.',
    '手机端推送与 Windows 通知': 'Mobile Webhooks & Windows Notifications',
    '手机端推送与 macOS 通知': 'Mobile Webhooks & macOS Notifications',
    '启用告警自动推送': 'Enable Alert Notifications',
    'Windows 原生桌面通知': 'Windows Native Toast Notifications',
    'macOS 原生通知中心': 'macOS Notification Center',
    '手机 / IM Webhook 通道': 'Mobile / IM Webhook Channel',
    'Bark (iOS 推送)': 'Bark (iOS Push)', '飞书自定义机器人': 'Feishu / Lark Bot',
    '钉钉自定义机器人': 'DingTalk Bot', '企业微信群机器人': 'WeCom Group Bot',
    'Server酱 (微信推送)': 'ServerChan (WeChat)', '通用 JSON Webhook': 'Generic JSON Webhook',
    'Webhook URL / Token（仅存本机，不上传）': 'Webhook URL / Token (Local only, never uploaded)',
    '如：123456789': 'e.g. 123456789', '填入 Bot Token 或完整 sendMessage URL': 'Enter Bot Token or full sendMessage URL',
    '触发推送的事件': 'Subscribed Events',
    '关机/兜底倒计时': 'Shutdown / Deadline', '卡死 200s 预警': 'Stall 200s Alert',
    '剩余额度预警': 'Low Quota Alert', '预算超线提醒': 'Budget Cap Alert',
    '同类告警冷却去重 (分钟)': 'Cooldown Dedupe (min)',
    '无需先保存即可验证连通性': 'Test connectivity without saving first',
    '发送测试通知': 'Send Test Notification', '发送中...': 'Sending...', '发送成功': 'Sent', '发送失败': 'Failed',
    '花费预算预警线': 'Budget Alert Caps',
    '每日预算上限 (USD，0=不限)': 'Daily Budget Cap (USD, 0 = off)',
    '每月预算上限 (USD，0=不限)': 'Monthly Budget Cap (USD, 0 = off)',
    '预警触发比例 (%)': 'Alert Threshold (%)',
    'DSH 额度来源（用户自选）': 'DSH Quota Source (User Choice)',
    '数据源类型': 'Source Type',
    '仅监控运行态（不查额度）': 'Activity Only (No Quota Polling)',
    '仅监控运行态': 'Activity Only',
    'DeepSeek 官方余额 (/user/balance)': 'DeepSeek Official Balance (/user/balance)',
    '本机 dsh-quota-monitor 插件': 'Local dsh-quota-monitor Plugin',
    '自定义中转站 HTTP': 'Custom Relay HTTP', '自定义本地脚本 (JSON)': 'Custom Local Script (JSON)',
    'API Key（留空自动读 DEEPSEEK_API_KEY）': 'API Key (blank reads DEEPSEEK_API_KEY)',
    '插件本地接口 URL': 'Plugin Local Endpoint URL', '余额接口 URL': 'Balance Endpoint URL',
    'JSON 路径': 'JSON Path', '货币': 'Currency', '返回标准 JSON 的本地命令': 'Local Command Returning JSON',
    '桌面体验、信号配色与全局热键': 'Desktop, Signal Theme & Hotkeys',
    '信号强调色（主窗、顶栏胶囊、侧边栏与托盘同步）': 'Signal Accent (Synced across Window, HUD, Sidebar & Tray)',
    '显示顶栏超薄置顶胶囊（悬停展开速览卡）': 'Show Floating Topbar Capsule HUD',
    '顶栏胶囊贴顶自动隐藏（鼠标碰顶滑出）': 'Auto-Dock Capsule to Top Edge (Hover to Reveal)',
    '托盘图标样式': 'Tray Icon Style', '03 双契品牌图标': '03 Interlock Brand Icon',
    '剩余配额环形油表数字': 'Quota Fuel-Gauge Ring',
    '上游官方服务故障雷达（5 分钟检测）': 'Upstream Provider Outage Radar (5m Poll)',
    '随 Windows 开机自启（无需管理员）': 'Launch at Windows Startup (No Admin)',
    '随 macOS 开机自启（LaunchAgent，免管理员）': 'Launch at macOS Login (LaunchAgent)',
    '开机自启时静默驻留系统托盘': 'Start Minimized in System Tray',
    '开机自启时静默后台启动': 'Start Silently in Background',
    '关闭窗口时缩回系统托盘': 'Minimize to Tray on Close',
    '定制 03 双契图标快捷方式（免找 start.bat）': 'Custom 03 Interlock Shortcuts',
    '定制 03 双契原生应用图标 (.app，免找 start.sh)': 'Custom 03 Interlock Native App Bundles (.app)',
    '创建桌面快捷方式': 'Create Desktop Shortcut', '更新桌面快捷方式': 'Update Desktop Shortcut',
    '固定到开始菜单': 'Pin to Start Menu', '更新开始菜单图标': 'Update Start Menu Icon',
    '创建桌面 .app': 'Create Desktop .app', '更新桌面 .app': 'Update Desktop .app',
    '安装到应用程序': 'Install to ~/Applications', '更新应用程序图标': 'Update ~/Applications .app',
    '启用 Windows 全局快捷键': 'Enable Windows Global Hotkeys',
    '呼出 / 隐藏主窗口': 'Toggle Main Window', '开关顶栏悬浮胶囊': 'Toggle Topbar HUD', '开关跑完自动关机': 'Toggle Auto-Shutdown',
    'macOS 可通过顶栏悬浮胶囊与 Antigravity 侧边栏快速切换；系统级全局热键目前仅支持 Windows。': 'On macOS, use the Topbar Capsule HUD or Antigravity sidebar for quick switching; global OS hotkeys are Windows-only.',
    '数据备份与换机迁移 (.zip)': 'Backup & Machine Migration (.zip)',
    '导出时自动脱敏（清除 API Key 与 Webhook Token）': 'Sanitize export (strip API keys & webhook tokens)',
    '导出完整备份': 'Export Backup', '从备份还原': 'Restore Backup',
    '已导出脱敏备份压缩包 (.zip)': 'Exported sanitized backup (.zip)',
    '已导出完整备份压缩包 (.zip)': 'Exported full backup (.zip)',
    '正在校验并恢复备份...': 'Validating & restoring backup...',
    '记录自动关机、卡死、恢复、兜底与通知推送': 'Logs shutdown triggers, stalls, recoveries, deadlines & notifications',
    '刷新日志': 'Refresh Log',
    '暂无护航事件记录（开启自动关机或发送测试通知后记录在此）': 'No guard events yet (arm shutdown guard or send a test alert)',
    '高级与扩展选项': 'Advanced & Extensions',
    '运行态 & TPS 轮询 (秒)': 'Activity & TPS Poll (s)', '剩余额度轮询 (秒)': 'Quota Poll (s)',
    'Antigravity 外部额度命令（可选，默认自动查 usage CLI）': 'Antigravity External Quota Command (optional, defaults to usage CLI)',
    '外部插件目录': 'External Plugins Dir', '打开插件目录': 'Open Plugins Dir', '打开数据目录': 'Open Data Dir', '编辑价格表': 'Edit Pricing YAML',
    '保存并应用': 'Save & Apply',
    // Reports & Insights & Misc loading
    '护航战报与晨报摘要': 'Run Reports & Morning Briefings',
    '最新战报摘要（可直接推送手机）': 'Latest Briefing Summary (Mobile Push Ready)',
    '生成近 24h 战报': 'Generate 24h Report', '生成并推送到手机': 'Generate & Push to Phone',
    '尚未生成过自动护航战报。开启自动关机并在任务结束时将自动归档，也可点击下方按钮立即生成近 24 小时战报。': 'No run reports archived yet. Arm Auto-Shutdown for automatic post-run briefings, or generate a 24h report below.',
    '已生成最新近 24h 战报': 'Generated latest 24h report', '战报已推送': 'Report pushed',
    '正在加载本地详情...': 'Loading details...', '正在读取会话明细...': 'Loading session details...',
    '正在读取历史战报...': 'Loading run reports...', '正在读取当日明细...': 'Loading day breakdown...',
    '正在生成本地效率体检...': 'Running local efficiency diagnostics...',
    '正在生成图标并创建快捷方式...': 'Generating icon & creating shortcut...',
    '正在测试通知通道...': 'Testing notification channel...',
    '正在汇总近 24h 战报...': 'Generating 24h summary...', '正在生成战报并推送...': 'Generating & pushing report...',
    '尚未放置任何工具泳道，点击右上角「检测本地工具」添加': 'No tool lanes enabled yet — click "Detect Tools" above to add',
    '暂无配额预警 · 点击「设预算」开启上限提醒': 'No quota alerts · Click "Set Budget" to add spend caps',
    '暂未配置预算上限或配额源 · 点击右上角「设预算」开启预警': 'No budget caps or quota sources configured · Click "Set Budget"',
    '待配置外部额度源': 'External quota source not configured', '尚未配置额度源': 'Quota source not configured', '未配置额度源': 'No quota source',
    '待配置额度源': 'Configure quota', '未检测到（可手动开启）': 'Not detected (manual toggle available)',
    '上游官方服务实时状态雷达（每 5 分钟自动检测）': 'Upstream Official Outage Radar (Polled every 5m)',
    '可能是官方接口波动，建议观察或取消关机': 'Possible upstream API outage — consider observing or cancelling shutdown',
    '当前已开启单会话盯防：自动关机只等待本会话结束，忽略其他后台任务。': 'Single-session pin active: auto-shutdown waits only for this session.',
    '当前会话已排除：即使仍在运行，也不会阻塞其他任务完成后的自动关机。': 'Session ignored: will not block auto-shutdown even if left open.',
    '可将本会话设为「仅盯防」或「排除」（避免挂着的空会话阻碍夜间关机）。': 'Pin this session exclusively, or ignore it so idle tabs never block overnight shutdown.',
    '点击取消单会话盯防': 'Click to unpin session', '点击恢复纳入关机判定': 'Click to include in shutdown guard again',
    '点击查看单会话 Token 构成与调用时间线': 'Click to view token breakdown & timeline',
    '点击查看单会话完整成本与调用明细': 'Click to inspect session cost & call timeline',
    '点击查看单会话详情': 'Click for session details', '点击查看当日 24 小时明细': 'Click for 24h day details',
    // HUD & Sidebar Plugin
    '悬停或点击展开速览 · 拖动可移动位置 · 双击打开完整面板': 'Hover or click to expand · Drag to move · Double-click for full window',
    '实时监控 · Antigravity / Codex / DSH': 'LIVE MONITOR · Antigravity / Codex / DSH',
    '多工具实时监控': 'MULTI-AGENT LIVE MONITOR',
    '配额池与预算预警': 'QUOTA POOLS & BUDGET ALERTS',
    '跑完自动关机 & 卡死 200s 保护': 'AUTO-SHUTDOWN & 200S STALL GUARD',
    '开关「跑完自动关机」': 'Toggle Auto-Shutdown Guard', '开启「跑完自动关机」': 'Arm Auto-Shutdown Guard',
    '展开 / 固定速览卡': 'Expand / Pin Quick-Look', '隐藏顶部悬浮胶囊': 'Hide Topbar Capsule',
    '完整面板': 'Full App', '完整窗口': 'Full Window', '启动引擎': 'Start Engine', '一键启动': 'Launch Now', '启动中...': 'Starting...',
    '隐藏': 'Hide', '顶栏胶囊': 'Topbar HUD', '顶栏胶囊: 开': 'HUD: ON',
    '开关桌面顶栏超薄悬浮胶囊': 'Toggle Floating Topbar Capsule HUD',
    '打开 AgentWatch 桌面完整面板': 'Open AgentWatch Desktop Dashboard',
    '自动关机：关（纯监控）': 'Auto-Shutdown: OFF (Monitor Only)',
    '纯监控模式（开启右上角开关启用护航）': 'Monitor Only (toggle top-right switch to arm)',
    '守护引擎未启动（当前为侧边只读模式）': 'Desktop engine stopped (read-only sidebar mode)',
    '桌面守护引擎未启动（仅实时只读监控）': 'Desktop engine stopped (read-only snapshot)',
    '长时间无新输出': 'No new token output', '运行中但长时间无新 Token 产出': 'Running with no new token output',
    '今日预算': 'Daily Budget', '本月预算': 'Monthly Budget', '今日超支': 'Daily Over', '本月超支': 'Monthly Over',
    '纯监控模式': 'Monitor Only', '全部平台已空闲': 'All agents idle', '盯防会话已结束': 'Pinned session finished',
    '全部任务自然完成': 'All tasks completed', '到达最晚兜底时间': 'Deadline time reached',
    '检测到卡死触发保护': 'Stall guard triggered', '手动生成时段战报': 'Manual period report',
    '曾出现缓存骤降': 'Cache drop observed', '曾触发卡死预警': 'Stall alert triggered',
    '已关闭自动关机护航': 'Auto-Shutdown Guard Disarmed', '已切回纯监控模式并解除系统防休眠': 'Switched to monitor-only mode & released Keep-Awake',
    '已开启自动关机护航': 'Auto-Shutdown Guard Armed', '已手动取消关机倒计时': 'Shutdown Countdown Cancelled',
    '已延后卡死检测': 'Stall Check Snoozed', '已更新单会话护航规则': 'Updated Session Guard Rule',
    '已清除单会话盯防/排除规则，恢复监控全部会话': 'Cleared session pin/ignore rules — watching all sessions',
    '任务恢复产出，已取消卡死关机': 'Output Resumed — Stall Shutdown Aborted',
    '检测到任务或后台进程活跃，已中止倒计时': 'Activity Detected — Countdown Aborted',
    '探针异常，已暂停自动关机': 'Probe Error — Auto-Shutdown Paused',
    '全部任务已结束，进入关机倒计时': 'All Tasks Done — Shutdown Countdown Started',
    '收尾命令已执行': 'Post-Run Hook Executed', '收尾命令异常': 'Post-Run Hook Error',
    '测试通知已发送': 'Test Notification Sent', '测试通知失败': 'Test Notification Failed',
    '已从备份恢复': 'Restored from Backup', '已防休眠': 'Keep-Awake', '已执行': 'Done', '执行中...': 'Running...', '演练跳过': 'Dry-Run Skipped', '执行超时': 'Timed Out',
    '轻微降级': 'Minor Degraded', '部分故障': 'Partial Outage', '严重中断': 'Major Outage', '网络未连通或接口超时': 'Network unreachable or timed out',
    '本地日志自动解析（零消耗）': 'Local Rollout Logs (Zero Cost)', '本地日志快照': 'Local Log Snapshot',
    '自动检测 (usage CLI)': 'Auto-Detect (usage CLI)', 'DeepSeek 官方余额': 'DeepSeek Official Balance',
    'dsh-quota-monitor 插件': 'dsh-quota-monitor Plugin', '自定义中转 HTTP': 'Custom Relay HTTP', '自定义脚本': 'Custom Script',
    '仅监控': 'Monitor', '极速上下文复用': 'Fast context reuse', '多端协同监控': 'Multi-agent monitor',
    '未分组工作区': 'Ungrouped Workspace', '监控任务': 'Monitored Tasks', '进程运行中': 'Process running',
    '运行态': 'Live', '官方额度': 'Official Quota', '自选额度': 'Custom Quota', '额度扩展': 'Quota Ext', '外部插件': 'External Plugin',
    '来自 plugins 目录': 'From plugins/ folder', '未在本地检测到': 'Not detected locally',
    // v1.2.0: Waiting state, Project analytics, HUD Pro, DPAPI/Keychain & Diagnostics
    '等待确认': 'Waiting', '待确认': 'Waiting', '等待批准命令': 'Awaiting Command Approval',
    '等待批准文件修改': 'Awaiting Patch Approval', '等待用户审批': 'Awaiting Approval',
    '等待用户回答': 'Awaiting User Answer', '等待用户输入': 'Awaiting User Input',
    '等待用户确认': 'Awaiting Confirmation', '等待用户确认或输入': 'Waiting for user confirmation or input',
    '等待用户确认提醒': 'Waiting-for-User Alert', '✓ 已完成': '✓ Done',
    '项目维度分析': 'Project Analytics', '项目分析': 'Projects', '项目维度成本与缓存排行': 'Projects by Spend & Cache Efficiency',
    '项目 / 仓库': 'Project / Repo', '缓存命中': 'Cache Hit', '等效 API 成本': 'API-Equiv. Cost',
    '会话数': 'Sessions', '主力模型': 'Top Model', '合并路径': 'Merge Paths',
    '活跃项目数': 'Active Projects', '区间总 Token': 'Range Tokens', '缓存累计节省': 'Cache Savings',
    '当前时间窗口暂无项目用量记录': 'No project usage records in this range',
    '项目路径合并（归类同一仓库多分支 / Worktree）': 'Merge Project Paths (Group Branches / Worktrees)',
    '新增合并规则': 'Add Merge Rule', '源项目名 / Worktree 目录名': 'Source Project / Worktree Name',
    '— 选择已有项目 —': '— Select existing project —', '合并至目标项目名': 'Target Project Name',
    '添加并保存合并规则': 'Add & Save Rule', '已生效的合并规则': 'Active Merge Rules',
    '尚未设置路径合并规则': 'No merge rules configured yet', '移除': 'Remove',
    '切换到：项目维度分析': 'Switch View: Projects',
    '按仓库统计 Token、缓存命中率与等效成本并支持合并路径': 'Rank repos by tokens, cache hit rate & cost with path merging',
    '极简': 'Mini', '标准': 'Std', '多工具': 'Multi',
    '顶栏胶囊显示形态': 'Topbar Capsule Mode',
    '极简模式（单行速览）': 'Minimal (Ultra-Compact)', '标准模式（速率 + 额度）': 'Standard (Speed + Quota)',
    '多工具模式（宽屏四槽）': 'Multi-Tool (Wide 4-Slot)',
    '悬浮胶囊鼠标穿透（按住 Alt 临时解锁拖动）': 'HUD Click-Through (hold Alt to drag)',
    '游戏 / 全屏视频时自动隐藏悬浮胶囊': 'Auto-Hide HUD in Games / Fullscreen',
    '历史日志全量扫描周期 (秒)': 'Full History Scan Interval (sec)',
    '导出脱敏诊断包 (.zip)': 'Export Diagnostics (.zip)', '诊断': 'Diag',
    '自动脱敏本地路径与密钥，安全用于排查问题或提交 Issue': 'Scrubs paths & secrets automatically — safe for GitHub Issues',
    '已导出脱敏诊断包 (.zip)，已自动清除用户名与密钥': 'Exported sanitized diagnostics (.zip) with usernames & secrets scrubbed',
    'Windows DPAPI 加密保护': 'Protected by Windows DPAPI',
    'macOS Keychain 保护': 'Protected by macOS Keychain',
    'DPAPI 加密': 'DPAPI Encrypted',
    'Keychain 加密': 'Keychain Protected',
    '本地存储': 'Local Storage',
    '📖 如何获取 Key？查看配置教程': '📖 How to get your Key? Setup Guide',
    'Server酱 SendKey（只需填 Key）': 'ServerChan SendKey (Key only)',
    'Bark Key（只需填 Key，自建可填完整地址）': 'Bark Key (Key only, or full self-hosted URL)',
    '飞书机器人 Key（只需填末尾 Key）': 'Feishu Bot Key (Key only)',
    '钉钉机器人 Token（只需填 access_token）': 'DingTalk Bot Token (access_token only)',
    '企业微信机器人 Key（只需填 Key）': 'WeCom Bot Key (Key only)',
    'Telegram Bot Token': 'Telegram Bot Token',
    '自定义 Webhook URL': 'Custom Webhook URL',
    '只需填 SendKey，如 SCT123456T...（也兼容完整链接）': 'Paste SendKey e.g. SCT123456T... (full URL also supported)',
    '只需填 Bark Key，如 aBcDeFg12345（也兼容完整地址）': 'Paste Bark Key e.g. aBcDeFg12345 (full URL also supported)',
    '只需填 hook/ 后面的 Key（也兼容完整链接）': 'Paste the Key after hook/ (full URL also supported)',
    '只需填 access_token 的值（也兼容完整链接）': 'Paste access_token value (full URL also supported)',
    '只需填 key= 后面的值（也兼容完整链接）': 'Paste the key= value (full URL also supported)',
    '填入 Bot Token，如 123456789:AAH...': 'Paste Bot Token e.g. 123456789:AAH...',
  };

  // 2. Regex template translations (applied in order)
  const REGEX_RULES = [
    // Dates & relative times
    [/(\d{4})年(\d{1,2})月(\d{1,2})日/g, (_, y, m, d) => `${y}-${String(m).padStart(2, '0')}-${String(d).padStart(2, '0')}`],
    [/(\d{1,2})月第(\d+)周/g, (_, m, w) => `${MONTHS_EN[Number(m)] || ('M' + m)} W${w}`],
    [/(\d{1,2})月(\d{1,2})日/g, (_, m, d) => `${MONTHS_EN[Number(m)] || ('M' + m)} ${d}`],
    [/^(\d{1,2})月$/g, (_, m) => MONTHS_EN[Number(m)] || `M${m}`],
    [/(\d{2})时/g, '$1:00'],
    [/(\d+)\s*分钟前/g, '$1m ago'],
    [/(\d+)\s*小时前/g, '$1h ago'],
    [/(\d+)\s*天前/g, '$1d ago'],
    [/(\d+[mhd])\s*前/g, '$1 ago'],
    [/([0-9]+[dhm](?:\s+[0-9]+[hm])?)\s*后重置/g, 'Resets in $1'],

    // Counts & summaries (specific prefixed patterns before generic counters)
    [/已守护\s*(\d+)\s*个工具/g, 'Guarding $1 tools'],
    [/监控\s*(\d+)\s*个工具/g, 'Watching $1 tools'],
    [/(\d+)\s*个工具\s*·\s*(\d+)\s*个运行中/g, '$1 tools · $2 running'],
    [/(\d+)\s*个工具/g, '$1 tools'],
    [/单会话盯防\s*([a-zA-Z0-9_-]+)/g, 'Pinned $1'],
    [/当前仅盯防会话\s*([a-zA-Z0-9_-]+)/g, 'Pinned to session $1'],
    [/仅盯防会话\s*([a-zA-Z0-9_-]+)/g, 'Pinned to session $1'],
    [/当前已排除\s*(\d+)\s*个会话/g, '$1 sessions ignored'],
    [/已排除\s*(\d+)\s*个会话不阻塞关机/g, '$1 sessions ignored'],
    [/已排除\s*(\d+)\s*个会话/g, '$1 sessions ignored'],
    [/（排除\s*(\d+)\s*个会话）/g, ' ($1 ignored)'],
    [/(\d+)\s*个运行中/g, '$1 running'],
    [/(\d+)\s*个等待确认/g, '$1 waiting'],
    [/等待确认\s*(\d+)/g, 'Waiting $1'],
    [/共\s*(\d+)\s*个项目/g, '$1 projects'],
    [/已合并\s*(\d+)\s*条路径/g, '$1 merged paths'],
    [/合并\s*(\d+)\s*路径/g, '$1 merged'],
    [/(\d+)\s*个疑似停滞/g, '$1 stalled'],
    [/(\d+)\s*\/\s*(\d+)\s*运行中/g, '$1 / $2 running'],
    [/(\d+)\s*运行中/g, '$1 running'],
    [/^(\d+)\s*运行$/g, '$1 run'],
    [/^停滞\s*(\d+)$/g, 'Stalled $1'],
    [/^(卡死|兜底|关机)\s*(\d+)s$/g, (_, p, s) => `${p === '卡死' ? 'Stall' : (p === '兜底' ? 'Cap' : 'SD')} ${s}s`],
    [/已放\s*(\d+)\s*个\s*·\s*本机检测到\s*(\d+)\s*个/g, '$1 active · $2 detected'],
    [/已放\s*(\d+)\s*个\s*·\s*点击任意泳道查看详情/g, '$1 active · Click any lane for details'],
    [/点击任意泳道查看详情/g, 'Click any lane for details'],
    [/已放\s*(\d+)\s*个/g, '$1 active'],
    [/本机已检测到\s*\((\d+)\)/g, 'Detected Locally ($1)'],
    [/检测完成\s*·\s*本机共发现\s*(\d+)\s*个工具/g, 'Scan complete · $1 tools detected'],
    [/（新发现:\s*([^）]+)）/g, ' (New: $1)'],
    [/(\d+)\s*子代理/g, '$1 subagents'],
    [/(\d+)\s*条消息/g, '$1 msgs'],
    [/(\d+)\s*条记录\s*·\s*点击行查看单会话详情/g, '$1 sessions · Click row for details'],
    [/匹配\s*(\d+)\s*\/\s*(\d+)\s*个会话/g, 'Matched $1 / $2 sessions'],
    [/共\s*(\d+)\s*个会话/g, '$1 sessions'],
    [/(\d+)\s*个会话/g, '$1 sessions'],
    [/(\d+)\s*个已加载/g, '$1 loaded'],
    [/历史战报（近\s*(\d+)\s*条）/g, 'Past Reports (Last $1)'],
    [/护航事件日志（近\s*(\d+)\s*条）/g, 'Guard Audit Log (Last $1)'],
    [/近\s*(\d+)\s*天/g, 'Last $1D'],
    [/(\d+)\s*次\)/g, '$1x)'],
    [/连续活跃\s*(\d+)\s*天/g, '$1d streak'],
    [/7\s*天周额度/g, '7d Weekly'],
    [/(\d+)\s*小时窗口/g, '$1h Window'],
    [/(\d+)\s*分钟窗口/g, '$1m Window'],
    [/(\d+)\s*分钟无新 Token 产出，将于\s*(\d+)\s*秒后直接(关机|休眠|提醒)/g, '$1m with no new tokens — $3 in $2s'],
    [/持续运行\s*(\d+)\s*分钟无新 Token 产出/g, 'Running $1m with no new token output'],
    [/持续空闲\s*(\d+)\s*分钟，(\d+)s\s*后执行/g, 'Idle for $1m, executing in $2s'],
    [/继续等待\s*(.+?)，重新计时\s*(\d+)\s*分钟/g, 'Snoozed $1 — re-checking in $2m'],
    [/(\d+)\s*天/g, '$1d'],
    [/(\d+)\s*分钟/g, '$1m'],

    // Quotas, pacing & budgets
    [/最低剩\s*(\d+(?:\.\d+)?)%/g, 'Min $1% left'],
    [/剩\s*(\d+(?:\.\d+)?)%/g, '$1% left'],
    [/剩余\s*(\d+(?:\.\d+)?)%/g, '$1% left'],
    [/偏快\s*\+(\d+)%/g, 'Fast +$1%'],
    [/额度已用\s*(\d+(?:\.\d+)?)%/g, '$1% used'],
    [/时间节奏刻度：窗口时间剩余\s*(\d+(?:\.\d+)?)%/g, 'Time pacing: $1% window time left'],
    [/时间节奏刻度：窗口时间已过\s*(\d+(?:\.\d+)?)%/g, 'Time pacing: $1% elapsed'],
    [/时间节奏刻度：已过\s*(\d+(?:\.\d+)?)%/g, 'Time pacing: $1% elapsed'],
    [/窗口时间已过\s*(\d+(?:\.\d+)?)%/g, 'Window elapsed $1%'],
    [/按当前速率预计\s*(.+?)\s*后耗尽（早于重置）/g, 'Est. depleted in $1 (before reset)'],
    [/按当前速率预计\s*(.+?)\s*后耗尽/g, 'Est. depleted in $1'],
    [/按当前速率预计\s*(.+?)\s*后用尽/g, 'Est. depleted in $1'],
    [/按当前速率可撑\s*(.+?)\s*·\s*重置前充足/g, 'Lasts ~$1 · Safe before reset'],
    [/按近 1h 速率预计\s*(.+?)\s*后触顶/g, 'At 1h rate, hits cap in ~$1'],
    [/剩余\s*(\$[0-9.]+)，已达预警线/g, '$1 left · alert threshold reached'],
    [/剩余\s*(\$[0-9.]+)/g, '$1 left'],
    [/已超出\s*(\$[0-9.]+)/g, 'Exceeded by $1'],
    [/近\s*(\d+)\s*轮缓存命中仅\s*(\d+)%，疑似缓存失效/g, 'Last $1 turns cache hit $2% — possible cache miss'],
    [/持续运行\s*(\d+)\s*分钟无新 Token 产出/g, 'Running $1m with no new token output'],
    [/(\d+)%\s*预算/g, '$1% budget'],
    [/今日预算\s*(\d+)%/g, 'Daily Budget $1%'],

    // Shutdown guard & alerts
    [/^(\d+)\s*秒后关机$/g, 'Shutdown in $1s'],
    [/系统将于\s*(\d+)\s*秒后执行兜底(.+)/g, 'Executing deadline $2 in $1s'],
    [/已达最晚兜底时间（(\d{2}:\d{2})）/g, 'Deadline Time Reached ($1)'],
    [/全部任务已结束，将于\s*(\d+)\s*秒后执行(.+)/g, 'All tasks done — $2 in $1s'],
    [/全部任务已结束，即将(.+)/g, 'All tasks done — $1 soon'],
    [/已到达兜底时间\s*(\d{2}:\d{2})，将于\s*(\d+)\s*秒后执行(.+)/g, 'Deadline $1 reached — $3 in $2s'],
    [/已到达最晚兜底时间\s*(\d{2}:\d{2})/g, 'Deadline $1 reached'],
    [/检测到\s*(.+?)\s*疑似卡死，将于\s*(\d+)\s*秒后执行(.+)/g, 'Stall detected ($1) — $3 in $2s'],
    [/检测到\s*(.+?)\s*已持续超过\s*(\d+)m/g, '$1 stalled for over $2m'],
    [/模拟：(.+?)\s*已持续无新 Token 产出，将在\s*(\d+)\s*秒后执行关机（仅弹窗演练，不会真关机）。/g, 'Preview: $1 stalled with no new tokens — simulated shutdown in $2s (dry-run only).'],
    [/(\d{2}:\d{2})\s*后进入(.+?)倒计时/g, '$2 countdown in $1'],
    [/进入\s*(\d+)s\s*倒计时（模式：(\w+)）/g, 'Entered $1s countdown (mode: $2)'],
    [/持续空闲\s*(\d+)m，(\d+)s\s*后执行/g, 'Idle for $1m, executing in $2s'],
    [/继续等待\s*(.+?)，重新计时\s*(\d+)m/g, 'Snoozed $1 — re-checking in $2m'],
    [/继续等待\s*(\d+)m/g, 'Snooze $1m'],
    [/卡死\s*(\d+)m\s*弹窗\s*(\d+)s/g, 'Stall $1m → $2s modal'],
    [/空闲\s*(\d+)m\s*后([^·，,]+)/g, (_, m, act) => `${act.trim()} after ${m}m idle`],
    [/最晚\s*(\d{2}:\d{2})\s*兜底/g, 'Deadline $1'],
    [/暂缓关机（(.+?)）/g, 'Shutdown paused ($1)'],
    [/CPU 负载\s*(\d+)%\s*≥\s*(\d+)%/g, 'CPU load $1% ≥ $2%'],
    [/后台进程运行中:\s*/g, 'Background process: '],
    [/检测到上游官方服务异常（(.+?)）/g, 'Upstream service issue ($1)'],
    [/原触发原因：(.+?)，已切回纯监控模式/g, 'Previous trigger: $1 — back to monitor-only'],
    [/(.+?)\s*无新产出，已进入\s*(\d+)s\s*弹窗倒计时/g, '$1 has no output — $2s modal countdown'],
    [/退出码\s*(\d+)/g, 'Exit code $1'],
    [/状态：(.+?)（跨度\s*(.+?)）/g, 'Status: $1 (span $2)'],
    [/用量：(.+?)\s*tokens\s*·\s*预估\s*(\$[0-9.]+)（缓存省\s*(\$[0-9.]+)，命中\s*([0-9.]+%)）/g, 'Usage: $1 tokens · Est. $2 (Saved $3, hit $4)'],
    [/目录\s+([^\s·]+)/g, 'Dir $1'],
    [/(\d+)\s*秒后(关机|休眠|提醒)/g, '$2 in $1s'],
    [/省\s*(\$[0-9.]+)/g, 'Saved $1'],
    [/约省\s*(\$[0-9.]+)/g, 'Save ~$1'],
    [/缓存节省\s*(\$[0-9.]+)/g, 'Cache saved $1'],
    [/缓存省\s*(\$[0-9.]+)/g, 'Saved $1'],
    [/旗舰花费\s*(\$[0-9.]+)/g, 'Flagship $1'],
    [/预估花费\s*(\$[0-9.]+)/g, 'Est. $1'],
    [/^截至\s*(.+)$/g, 'Through $1'],
  ];

  // 3. Longest-first safe UI phrase replacements for composite strings
  const PHRASE_PAIRS = [
    ['建议适时新建或压缩会话）', 'consider starting fresh or compacting)'],
    ['演练模式，不会真关机）', 'Dry-Run, no real shutdown)'],
    ['演练模式 · 不会真关机', 'Dry-Run · No real shutdown'],
    ['（演练模式）', ' (Dry-Run)'],
    ['演练模式）', 'Dry-Run)'],
    ['当前上下文窗口：', 'Context Window: '],
    ['自动关机已开：', 'Auto-Shutdown ON: '],
    ['跑完自动关机：', 'Auto-Shutdown: '],
    ['切换信号主题色：', 'Switch Signal Theme: '],
    ['查看工具详情：', 'Inspect Tool: '],
    ['配额与余额（', 'Quotas & Balance ('],
    ['结束前脚本状态：', 'Post-run hook status: '],
    ['结束前脚本：', 'Post-run hook: '],
    ['结束前脚本:', 'Post-run hook:'],
    ['结束脚本:', 'Hook:'],
    ['长上下文会话（≥70%）：', 'Long-context sessions (≥70%): '],
    ['当前空闲（数据源:', 'Idle (Source:'],
    ['已实时加载）', 'live loaded)'],
    ['护航中 · ', 'Armed · '],
    ['全部空闲 · ', 'All Idle · '],
    ['疑似停滞 · 当前为纯监控模式不会关机', 'Possible stall · Monitor-only (no shutdown)'],
    ['监控任务', 'Monitored Tasks'],
    ['TOKEN 用量 · ', 'TOKEN USAGE · '],
    ['用量 · ', 'USAGE · '],
    ['按模型（', 'By Model ('],
    ['按项目（', 'By Project ('],
    ['额度源:', 'Quota:'],
    ['全年累计 ', 'Year total '],
    ['年累计 ', 'YTD '],
    ['周合计 ', 'Weekly '],
    ['峰值单日 ', 'Peak day '],
    ['峰值 ', 'Peak '],
    ['累计 ', 'Total '],
    ['总速率 ', 'Total '],
    ['当前余额 ', 'Balance '],
    ['活跃时长 ', 'Active '],
    ['耗时 ', 'Duration '],
    ['本轮消耗 · ', 'Turn · '],
    ['首字延迟 TTFT ', 'TTFT '],
    ['缓存命中 · ', 'Cache Hit · '],
    ['缓存命中 ', 'Cache Hit '],
    ['未命中输入 ', 'Uncached In '],
    ['输出 ', 'Out '],
    ['思考 ', 'Think '],
    ['命中 ', 'Hit '],
    ['缓存 ', 'Cache '],
    ['花费 · ', 'Cost · '],
    ['预估花费 · ', 'Est. Cost · '],
    ['消息 · 跨度', 'msgs · span '],
    ['消息 · 活跃时间', 'msgs · Active'],
    ['消息 · ', 'msgs · '],
    ['会话：', 'Session: '],
    ['主力：', 'Primary: '],
    ['余量：', 'Remaining: '],
    ['异常：', 'Alerts: '],
    ['原因：', 'Reason: '],
    ['恢复运行：', 'Resumed: '],
    ['当前活跃：', 'Active: '],
    ['监测异常已暂停关机:', 'Fail-Safe paused shutdown:'],
    ['纯监控模式 · 检测到疑似卡死:', 'Monitor-only · Stall:'],
    ['已触发自动关机', 'Auto-Shutdown Executed'],
    ['已触发自动休眠', 'Auto-Sleep Executed'],
    ['已触发桌面提醒', 'Desktop Alert Triggered'],
    ['已创建桌面快捷方式', 'Created Desktop Shortcut'],
    ['已创建开始菜单快捷方式', 'Created Start Menu Shortcut'],
    ['已创建桌面应用图标', 'Created Desktop App Icon'],
    ['已创建应用程序 (~/Applications)应用图标', 'Created ~/Applications App Icon'],
    ['已发送 ', 'Sent '],
    ['Windows 桌面通知', 'Windows Toast'],
    ['macOS 桌面通知', 'macOS Notification'],
    ['系统桌面通知', 'Desktop Notification'],
    ['推送失败：', 'Push failed: '],
    ['（部分失败：', ' (Partial failure: '],
    ['冷却期内已去重', 'Deduplicated in cooldown'],
    ['通知推送未开启', 'Notifications disabled'],
    ['未启用桌面通知且未填写 Webhook 地址', 'No desktop toast or webhook configured'],
    ['未填写 Webhook 地址', 'Webhook URL missing'],
    ['请填写 Telegram Chat ID', 'Telegram Chat ID required'],
    ['读取会话失败:', 'Failed to load session:'],
    ['读取战报失败:', 'Failed to load reports:'],
    ['读取详情失败:', 'Failed to load details:'],
    ['读取失败:', 'Load failed:'],
    ['生成失败:', 'Generation failed:'],
    ['请求异常:', 'Request error:'],
    ['创建失败', 'Creation failed'],
    ['创建异常:', 'Creation error:'],
    ['创建成功', 'Created'],
    ['恢复失败', 'Restore failed'],
    ['恢复异常:', 'Restore error:'],
    ['恢复成功', 'Restored'],
    ['已恢复：', 'Restored: '],
    ['自动关机', 'Shut Down'],
    ['自动休眠', 'Sleep / Hibernate'],
    ['桌面提醒', 'Desktop Alert'],
    ['卡死预警', 'Stall Alert'],
    ['兜底时间', 'Deadline Cap'],
    ['任务空闲', 'Idle Debounce'],
    ['今日预算', 'Daily Budget'],
    ['本月预算', 'Monthly Budget'],
    ['今日超支', 'Daily Over'],
    ['本月超支', 'Monthly Over'],
    ['今日', 'Today'],
    ['昨日', 'Yesterday'],
    ['本周', 'This Week'],
    ['本月', 'This Month'],
    ['全部', 'All'],
    ['预算 (', 'Budget ('],
    ['官方', 'Official '],
    ['关机', 'Shutdown'],
    ['休眠', 'Sleep'],
    ['提醒', 'Alert'],
    ['薄荷青', 'Mint'],
    ['冰川蓝', 'Glacier'],
    ['钛银白', 'Titanium'],
    ['琥珀金', 'Amber'],
    ['飞书', 'Feishu'],
    ['钉钉', 'DingTalk'],
    ['企业微信', 'WeCom'],
    ['Server酱', 'ServerChan'],
    ['通用 Webhook', 'Generic Webhook'],
    [' 推送', ' Push'],
    ['已防休眠', 'Keep-Awake'],
    ['最后观测 ', 'Last observed '],
    ['来源: 本地快照', 'Source: local snapshot'],
    ['等待更新', 'Awaiting update'],
    ['重建异常:', 'Rebuild error:'],
    ['电源动作执行失败:', 'Power action failed:'],
    ['倒计时期间监测异常，已中止关机:', 'Probe error during countdown — aborted:'],
    ['监控数据超时未更新，已暂停关机:', 'Telemetry stale — paused shutdown:'],
    ['清理旧记录 ', 'Cleared '],
    ['已重建统计库（', 'Rebuilt ledger ('],
    ['你的DeviceKey', 'YourDeviceKey'],
    ['已放 ', 'Active '],
    ['模式 ', 'Mode '],
  ].sort((a, b) => b[0].length - a[0].length);

  function translateEn(input) {
    if (typeof input !== 'string' || !input || !CJK_RE.test(input)) return input;
    const leadWs = input.match(/^\s*/)[0];
    const trailWs = input.match(/\s*$/)[0];
    const trimmed = input.trim();
    if (!trimmed) return input;

    if (Object.prototype.hasOwnProperty.call(EXACT_MAP, trimmed)) {
      return leadWs + EXACT_MAP[trimmed] + trailWs;
    }

    let out = trimmed;
    for (let i = 0; i < REGEX_RULES.length; i++) {
      out = out.replace(REGEX_RULES[i][0], REGEX_RULES[i][1]);
      if (!CJK_RE.test(out)) return leadWs + out + trailWs;
    }

    for (let i = 0; i < PHRASE_PAIRS.length; i++) {
      const [k, v] = PHRASE_PAIRS[i];
      if (out.includes(k)) {
        out = out.split(k).join(v);
        if (!CJK_RE.test(out)) break;
      }
    }
    return leadWs + out + trailWs;
  }

  let currentLang = 'zh';
  const origText = new WeakMap();
  const origAttrs = new WeakMap();
  const I18N_ATTRS = ['title', 'placeholder', 'aria-label'];
  let observer = null;
  let applying = false;

  function isSkippedNode(el) {
    if (!el || el.nodeType !== 1) return false;
    const tag = el.tagName;
    if (tag === 'SCRIPT' || tag === 'STYLE' || tag === 'NOSCRIPT' || tag === 'TEXTAREA') return true;
    if (el.hasAttribute('data-no-i18n')) return true;
    return false;
  }

  function processElementAttrs(el, toEn) {
    if (!el || el.nodeType !== 1 || isSkippedNode(el)) return;
    let saved = origAttrs.get(el);
    for (const attr of I18N_ATTRS) {
      if (!el.hasAttribute(attr)) continue;
      const cur = el.getAttribute(attr) || '';
      if (toEn) {
        if (CJK_RE.test(cur)) {
          if (!saved) { saved = {}; origAttrs.set(el, saved); }
          saved[attr] = cur;
          const tr = translateEn(cur);
          if (tr !== cur) el.setAttribute(attr, tr);
        }
      } else if (saved && Object.prototype.hasOwnProperty.call(saved, attr)) {
        if (cur !== saved[attr]) el.setAttribute(attr, saved[attr]);
      }
    }
  }

  function processTextNode(node, toEn) {
    const parent = node.parentElement;
    if (!parent || isSkippedNode(parent)) return;
    if (parent.closest && parent.closest('[data-no-i18n]')) return;
    const cur = node.nodeValue || '';
    if (toEn) {
      if (CJK_RE.test(cur)) {
        origText.set(node, cur);
        const tr = translateEn(cur);
        if (tr !== cur) node.nodeValue = tr;
      }
    } else if (origText.has(node)) {
      const orig = origText.get(node);
      if (cur !== orig) node.nodeValue = orig;
    }
  }

  function walkSubtree(root, toEn) {
    if (!root) return;
    if (root.nodeType === 3) {
      processTextNode(root, toEn);
      return;
    }
    if (root.nodeType !== 1 || isSkippedNode(root)) return;
    processElementAttrs(root, toEn);
    const children = root.childNodes;
    for (let i = 0; i < children.length; i++) {
      walkSubtree(children[i], toEn);
    }
  }

  function ensureObserver() {
    if (observer || typeof MutationObserver === 'undefined' || !global.document?.body) return;
    observer = new MutationObserver((mutations) => {
      if (applying || currentLang !== 'en') return;
      applying = true;
      try {
        for (const m of mutations) {
          if (m.type === 'characterData') {
            processTextNode(m.target, true);
          } else if (m.type === 'attributes') {
            processElementAttrs(m.target, true);
          } else if (m.type === 'childList') {
            m.addedNodes.forEach((n) => walkSubtree(n, true));
          }
        }
      } finally {
        applying = false;
      }
    });
    observer.observe(global.document.body, {
      subtree: true,
      childList: true,
      characterData: true,
      attributes: true,
      attributeFilter: I18N_ATTRS,
    });
  }

  function applyLang(lang) {
    const next = String(lang || '').toLowerCase().startsWith('en') ? 'en' : 'zh';
    currentLang = next;
    if (global.document) {
      global.document.documentElement.lang = next === 'en' ? 'en' : 'zh-CN';
      ensureObserver();
      applying = true;
      try {
        walkSubtree(global.document.body, next === 'en');
      } finally {
        applying = false;
      }
    }
    return currentLang;
  }

  function fmtTokVerbose(n) {
    const v = Number(n || 0);
    if (currentLang === 'en') {
      if (v <= 0) return '0 tokens';
      if (v >= 1e9) return (v / 1e9).toFixed(2).replace(/\.00$/, '') + 'B tokens';
      if (v >= 1e6) return (v / 1e6).toFixed(1).replace(/\.0$/, '') + 'M tokens';
      if (v >= 1e3) return (v / 1e3).toFixed(1).replace(/\.0$/, '') + 'K tokens';
      return Math.round(v).toLocaleString('en-US') + ' tokens';
    }
    if (v <= 0) return '0 个 Token';
    if (v >= 1e8) return (v / 1e8).toFixed(2).replace(/\.00$/, '') + '亿 个 Token';
    if (v >= 1e4) return (v / 1e4).toFixed(1).replace(/\.0$/, '') + '万 个 Token';
    return Math.round(v).toLocaleString('en-US') + ' 个 Token';
  }

  function fmtAgo(ts, compact) {
    if (!ts) return currentLang === 'en' ? 'No activity' : '暂无记录';
    const d = Math.max(0, Math.floor(Date.now() / 1000 - ts));
    if (currentLang === 'en') {
      if (d < 60) return 'Just now';
      if (d < 3600) return `${Math.floor(d / 60)}m ago`;
      if (d < 86400) return `${Math.floor(d / 3600)}h ago`;
      return `${Math.floor(d / 86400)}d ago`;
    }
    if (d < 60) return '刚刚';
    if (compact) {
      if (d < 3600) return `${Math.floor(d / 60)}m 前`;
      if (d < 86400) return `${Math.floor(d / 3600)}h 前`;
      return `${Math.floor(d / 86400)}d 前`;
    }
    if (d < 3600) return `${Math.floor(d / 60)} 分钟前`;
    if (d < 86400) return `${Math.floor(d / 3600)} 小时前`;
    return `${Math.floor(d / 86400)} 天前`;
  }

  const api = {
    get lang() { return currentLang; },
    isEn: () => currentLang === 'en',
    t: (zhText, enText) => (currentLang === 'en' ? (enText !== undefined ? enText : translateEn(zhText)) : zhText),
    translateEn,
    applyLang,
    fmtTokVerbose,
    fmtAgo,
  };

  global.AWI18N = api;
  if (typeof module !== 'undefined' && module.exports) {
    module.exports = api;
  }
})(typeof window !== 'undefined' ? window : globalThis);

# Contributing to AgentWatch

欢迎为 **AgentWatch** 提交 Issue、功能建议或 Pull Request！

## 开发环境启动

```powershell
git clone <your-repo-url>
cd AgentWatch
python -m venv .venv
.\.venv\Scripts\pip.exe install -e ".[dev]"
.\.venv\Scripts\pytest.exe -v
.\start_dev.bat
```

## 新增工具 Provider

1. 继承 `agentwatch.core.interfaces.BaseProvider`，实现 `probe_activity()`、`collect_usage_events()`、`probe_quota()`。
2. 遵循 **严格只读原则**：读取本地 SQLite 时使用 `?mode=ro` 或只读打开，绝不篡改宿主工具数据库或配置。
3. 严禁记录或回传任何 API Key、OAuth Token、Webhook Secret。
4. 在 `tests/` 补充离线单元测试并确保 `pytest -v` 全部通过。

## 扩展外部插件（零改核心代码）

将自定义 `.py` 插件放入 `plugins/` 目录并暴露 `register(registry, config)` 即可自动加载，参考 [plugins/README.md](plugins/README.md)。

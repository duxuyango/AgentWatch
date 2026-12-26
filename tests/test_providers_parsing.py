import json
import time
from pathlib import Path

try:
    from compression import zstd as _stdlib_zstd  # Python 3.14+
except ImportError:
    _stdlib_zstd = None

try:
    import zstandard as _zstandard  # Python 3.11-3.13
except ImportError:
    _zstandard = None


def _compress_zstd(data: bytes) -> bytes:
    if _stdlib_zstd is not None:
        return _stdlib_zstd.compress(data)
    if _zstandard is not None:
        return _zstandard.ZstdCompressor().compress(data)
    raise RuntimeError("zstd compression requires Python 3.14+ or zstandard")

import pytest

from agentwatch.core.models import AppConfig, ProviderStatus
from agentwatch.providers.codex import CodexProvider
from agentwatch.providers.dsh import DshProvider


@pytest.mark.asyncio
async def test_codex_rollout_usage_and_quota_parsing(tmp_path: Path):
    sessions_dir = tmp_path / "sessions" / "2026" / "12" / "07"
    sessions_dir.mkdir(parents=True)
    rollout = sessions_dir / "rollout-2026-12-07T10-00-00-11111111-2222-3333-4444-555555555555.jsonl"

    lines = [
        {"timestamp": "2026-12-07T10:00:00Z", "ordinal": 1, "type": "session_meta", "payload": {"id": "sess-1", "cwd": r"D:\Proj\demo"}},
        {"timestamp": "2026-12-07T10:00:01Z", "ordinal": 2, "type": "turn_context", "payload": {"model": "gpt-6.2-sol", "cwd": r"D:\Proj\demo"}},
        {"timestamp": "2026-12-07T10:00:05Z", "ordinal": 3, "type": "token_usage_record", "payload": {
            "response_id": "r1",
            "model": "gpt-6.2-sol",
            "usage": {"input_tokens": 10000, "cached_input_tokens": 8000, "cache_write_input_tokens": 0, "output_tokens": 500, "reasoning_output_tokens": 200, "total_tokens": 10500},
        }},
        {"timestamp": "2026-12-07T10:00:06Z", "ordinal": 4, "type": "event_msg", "payload": {
            "type": "token_count",
            "info": {"last_token_usage": {"output_tokens": 500}},
            "rate_limits": {
                "plan_type": "plus",
                "primary": {"used_percent": 15.0, "window_minutes": 300, "resets_at": int(time.time()) + 3600},
                "secondary": {"used_percent": 30.0, "window_minutes": 10080, "resets_at": int(time.time()) + 86400},
            },
        }},
        {"timestamp": "2026-12-07T10:00:07Z", "ordinal": 5, "type": "event_msg", "payload": {"type": "task_complete", "duration_ms": 6000, "time_to_first_token_ms": 1000}},
    ]
    rollout.write_text("\n".join(json.dumps(x) for x in lines), encoding="utf-8")

    prov = CodexProvider(base_dir=tmp_path)
    events = await prov.collect_usage_events()
    assert len(events) == 1
    assert events[0].input_tokens == 2000
    assert events[0].cache_read_tokens == 8000
    assert events[0].output_tokens == 500
    assert events[0].total_tokens == 10500
    assert events[0].project_name == "demo"

    quota = await prov.probe_quota(AppConfig())
    assert len(quota.buckets) == 2
    assert quota.buckets[0].remaining_percent == 85.0
    assert quota.buckets[1].remaining_percent == 70.0


@pytest.mark.asyncio
async def test_dsh_zstd_parsing_and_running_detection(tmp_path: Path):
    sdir = tmp_path / "sessions" / "--D-DSH--" / "session-abc"
    sdir.mkdir(parents=True)
    now_ms = int(time.time() * 1000)
    lines = [
        {"type": "session", "id": "session-abc", "cwd": r"D:\DSH-Work", "createdAt": now_ms - 5000},
        {"type": "request/context", "seq": 1, "time": now_ms - 4000, "data": {"model": "deepseek-v4-flash"}},
        {"type": "turn/start", "seq": 2, "time": now_ms - 3500, "data": {"turn": 1}},
        {"type": "step/start", "seq": 3, "time": now_ms - 3000, "data": {"turn": 1, "step": 1}},
        {"type": "user/message", "seq": 4, "time": now_ms - 3400, "data": {"role": "user"}},
        {"type": "assistant/message", "seq": 5, "time": now_ms - 1000, "data": {
            "turn": 1, "step": 1,
            "usage": {"inputTokens": 200, "outputTokens": 400, "cacheReadTokens": 1000, "reasoningTokens": 150},
        }},
    ]
    zfile = sdir / "session.jsonl.zstd"
    zfile.write_bytes(_compress_zstd("\n".join(json.dumps(x) for x in lines).encode("utf-8")))

    prov = DshProvider(base_dir=tmp_path)
    events = await prov.collect_usage_events()
    assert len(events) == 2  # 1 user msg + 1 assistant usage
    usage_ev = [e for e in events if e.total_tokens > 0][0]
    assert usage_ev.model == "deepseek-v4-flash"
    assert usage_ev.total_tokens == 1600
    assert usage_ev.project_name == "DSH-Work"

    act = await prov.probe_activity()
    assert act.status == ProviderStatus.RUNNING
    assert act.live_tps > 0


@pytest.mark.asyncio
async def test_discovered_copilot_gemini_cli_and_cursor_usage_parsing(tmp_path: Path):
    from agentwatch.providers.discovered import GenericLocalProvider

    # 1. Copilot session-state JSONL
    cop_dir = tmp_path / ".copilot"
    (cop_dir / "session-state" / "sess-cop").mkdir(parents=True)
    (cop_dir / "session-state" / "sess-cop" / "events.jsonl").write_text(
        "\n".join([
            json.dumps({"type": "user.message", "timestamp": "2026-12-13T10:00:00Z", "data": {"cwd": r"D:\MyCopProj"}}),
            json.dumps({
                "type": "assistant.message", "id": "m1", "timestamp": "2026-12-13T10:00:05Z",
                "data": {"model": "claude-sonnet-4", "usage": {"inputTokens": 500, "outputTokens": 200, "cacheReadTokens": 1000}},
            }),
        ]),
        encoding="utf-8",
    )
    cop = GenericLocalProvider("copilot", "GitHub Copilot", "#67b8e3", [cop_dir], ["copilot.exe"])
    cop_events = await cop.collect_usage_events()
    assert len(cop_events) == 2
    assert any(e.total_tokens == 1700 and e.project_name == "MyCopProj" for e in cop_events)

    # 2. Gemini CLI session JSON
    g_dir = tmp_path / ".gemini" / "tmp"
    (g_dir / "proj-alpha" / "chats").mkdir(parents=True)
    (g_dir / "proj-alpha" / "chats" / "session-01.json").write_text(
        json.dumps({
            "sessionId": "g-sess-1",
            "messages": [
                {"type": "user", "timestamp": "2026-12-13T10:01:00Z"},
                {
                    "type": "gemini", "id": "gm1", "model": "gemini-2.5-pro",
                    "timestamp": "2026-12-13T10:01:04Z",
                    "tokens": {"input": 1200, "output": 300, "cached": 800, "thoughts": 100, "total": 1600},
                },
            ],
        }),
        encoding="utf-8",
    )
    gcli = GenericLocalProvider("gemini_cli", "Gemini CLI", "#7aa2ff", [g_dir], ["gemini-cli"])
    g_events = await gcli.collect_usage_events()
    assert len(g_events) == 2
    assert any(e.total_tokens == 1600 and e.cache_read_tokens == 800 and e.reasoning_tokens == 100 for e in g_events)

    # 3. Cursor agent transcript JSONL
    cur_dir = tmp_path / ".cursor"
    (cur_dir / "projects" / "cursor-demo" / "agent-transcripts").mkdir(parents=True)
    (cur_dir / "projects" / "cursor-demo" / "agent-transcripts" / "t1.jsonl").write_text(
        json.dumps({
            "role": "assistant", "id": "c1", "model": "claude-sonnet-4",
            "timestamp": "2026-12-13T10:02:00Z",
            "usage": {"input_tokens": 300, "output_tokens": 150, "cache_read_input_tokens": 900},
        }),
        encoding="utf-8",
    )
    cur = GenericLocalProvider("cursor", "Cursor", "#c084fc", [cur_dir], ["cursor.exe"])
    cur_events = await cur.collect_usage_events()
    assert len(cur_events) == 1
    assert cur_events[0].total_tokens == 1350 and cur_events[0].project_name == "cursor-demo"

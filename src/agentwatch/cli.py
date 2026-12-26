from __future__ import annotations

import asyncio
import json
import sys
import urllib.request
from typing import Any

from agentwatch.core.config import ConfigManager, get_project_root


def _fmt_tok(n: int | float) -> str:
    v = float(n or 0)
    if v >= 1e9:
        return f"{v / 1e9:.2f}".rstrip("0").rstrip(".") + "B"
    if v >= 1e6:
        return f"{v / 1e6:.1f}".rstrip("0").rstrip(".") + "M"
    if v >= 1e3:
        return f"{v / 1e3:.1f}".rstrip("0").rstrip(".") + "K"
    return str(int(round(v)))


def _fetch_live_hud(port: int, timeout: float = 1.2) -> dict[str, Any] | None:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/v1/hud", timeout=timeout) as resp:
            if resp.status == 200:
                return json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None
    return None


def _read_state_file() -> dict[str, Any] | None:
    p = get_project_root() / "data" / "state.json"
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def load_status_snapshot(live: bool = False) -> dict[str, Any]:
    cfg = ConfigManager().config
    if not live:
        hud = _fetch_live_hud(cfg.port)
        if hud is not None:
            return hud
        st = _read_state_file()
        if st is not None:
            return st

    from agentwatch.plugin_bridge import build_standalone_snapshot

    return asyncio.run(build_standalone_snapshot())


def format_compact_statusline(snap: dict[str, Any]) -> str:
    """Format a 1-line statusline string ready for PowerShell/Starship/Claude statusline."""
    parts: list[str] = []
    tools = snap.get("tools") or []
    for t in tools[:3]:
        code = str(t.get("short_code") or str(t.get("id") or "TL")[:3].upper())
        st = str(t.get("status") or "idle")
        seg = f"{code}:"
        if t.get("is_stalled"):
            seg += "STALL"
        elif st == "running":
            tps = float(t.get("live_tps") or 0.0)
            seg += f"RUN {tps:.0f}t/s" if tps > 0 else "RUN"
        else:
            q0 = (t.get("quotas") or [None])[0]
            if q0 and q0.get("remaining_percent") is not None:
                seg += f"{int(round(float(q0['remaining_percent'])))}%"
                if q0.get("short"):
                    seg += f"({q0['short']})"
            elif q0 and q0.get("balance_text"):
                seg += str(q0["balance_text"])
            else:
                seg += "IDLE"
        ctx = t.get("context_percent")
        if ctx is not None and int(t.get("context_tokens") or 0) > 0:
            seg += f" CTX{int(round(float(ctx)))}%"
        parts.append(seg)

    today_tok = _fmt_tok(snap.get("today_tokens") or 0)
    today_cost = float(snap.get("today_cost") or 0.0)
    parts.append(f"Today:{today_tok} ${today_cost:.2f}")

    sd = snap.get("shutdown") or {}
    if sd.get("state") == "countdown":
        parts.append(f"SD:{sd.get('countdown_remaining_seconds', 0)}s")
    elif sd.get("enabled"):
        parts.append("SD:ARMED")

    degraded = snap.get("degraded_services") or []
    if degraded:
        parts.append("OUTAGE:" + ",".join(str(d.get("service_id") or "") for d in degraded[:2]))

    return " | ".join(parts)


def format_pretty_status(snap: dict[str, Any], lang: str | None = None) -> str:
    use_en = str(lang or snap.get("language") or "zh").strip().lower().startswith("en")
    lines: list[str] = []
    run_cnt = int(snap.get("running_count") or 0)
    tps = float(snap.get("total_tps") or (snap.get("speed") or {}).get("display_tps") or 0.0)
    ttft = int((snap.get("speed") or {}).get("latest_ttft_ms") or 0)
    sub_cnt = int((snap.get("speed") or {}).get("active_subagents") or 0)
    if use_en:
        header = f"AgentWatch  |  Running: {run_cnt}  |  Speed: {tps:.1f} tok/s"
    else:
        header = f"AgentWatch  |  运行中: {run_cnt}  |  速率: {tps:.1f} tok/s"
    if ttft > 0:
        header += f"  |  TTFT: {ttft / 1000:.1f}s" if ttft >= 1000 else f"  |  TTFT: {ttft}ms"
    if sub_cnt > 0:
        header += f"  |  Subagents: {sub_cnt}" if use_en else f"  |  子代理: {sub_cnt}"
    lines.append(header)
    lines.append("-" * 64)

    for t in snap.get("tools") or []:
        name = str(t.get("display_name") or t.get("id") or "")
        st = "STALLED" if t.get("is_stalled") else str(t.get("status") or "idle").upper()
        ctx = t.get("context_percent")
        ctx_s = f"CTX {ctx:.0f}%" if (ctx is not None and int(t.get("context_tokens") or 0) > 0) else "CTX —"
        q_str = ""
        qs = t.get("quotas") or []
        if qs:
            q_parts = []
            for q in qs[:2]:
                if q.get("remaining_percent") is not None:
                    q_parts.append(f"{q.get('short') or q.get('label')}:{q['remaining_percent']:.0f}%")
                elif q.get("balance_text"):
                    q_parts.append(str(q["balance_text"]))
            q_str = "  [" + " ".join(q_parts) + "]"
        lines.append(f"  {name:<13} {st:<8} {float(t.get('live_tps') or 0):5.1f} t/s  {ctx_s:<10}{q_str}")

    lines.append("-" * 64)
    sd = snap.get("shutdown") or {}
    if use_en:
        lines.append(
            f"  Today: {_fmt_tok(snap.get('today_tokens') or 0)} tokens  "
            f"Cost: ${float(snap.get('today_cost') or 0.0):.4f}  "
            f"Cache Hit: {float(snap.get('cache_hit_rate') or 0.0):.1f}%"
        )
        sd_state = str(sd.get("state") or "monitor_only")
        if sd_state == "countdown":
            sd_lbl = f"Countdown ({sd.get('countdown_remaining_seconds', 0)}s)"
        elif sd_state == "armed":
            sd_lbl = "Armed (Keep-Awake)"
        elif sd_state == "debouncing":
            sd_lbl = f"Idle Debounce ({sd.get('debounce_remaining_seconds', 0)}s)"
        elif sd_state == "blocked":
            sd_lbl = "Blocked (Fail-Safe)"
        elif sd_state == "executed":
            sd_lbl = "Executed"
        else:
            sd_lbl = "Monitor Only"
        lines.append(f"  Auto-Shutdown: {sd_lbl}")
    else:
        lines.append(
            f"  今日用量: {_fmt_tok(snap.get('today_tokens') or 0)} tokens  "
            f"花费: ${float(snap.get('today_cost') or 0.0):.4f}  "
            f"缓存命中: {float(snap.get('cache_hit_rate') or 0.0):.1f}%"
        )
        lines.append(f"  自动关机: {sd.get('message') or ('已开启' if sd.get('enabled') else '纯监控模式')}")
    return "\n".join(lines)


def run_cli_status(
    compact: bool = False,
    as_json: bool = False,
    live: bool = False,
    lang: str | None = None,
) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    snap = load_status_snapshot(live=live)
    eff_lang = lang or snap.get("language") or ConfigManager().config.language
    if as_json:
        sys.stdout.write(json.dumps(snap, ensure_ascii=False, indent=2) + "\n")
    elif compact:
        sys.stdout.write(format_compact_statusline(snap) + "\n")
    else:
        sys.stdout.write(format_pretty_status(snap, lang=eff_lang) + "\n")
    return 0


def run_cli_report(hours: int = 24, push: bool = False) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    import time as _time

    from agentwatch.core.ledger import MetricsLedger
    from agentwatch.core.notifier import NotificationDispatcher
    from agentwatch.core.pricing import PricingEngine

    cfg = ConfigManager().config
    ledger = MetricsLedger(pricing=PricingEngine())
    now_ts = _time.time()
    rep = ledger.generate_run_report(
        started_at=now_ts - max(1, hours) * 3600.0,
        ended_at=now_ts,
        trigger_reason="manual",
        action_mode=cfg.shutdown.action_mode,
        persist=True,
    )
    sys.stdout.write(rep["summary_text"] + "\n")
    if push:
        ok, msg = asyncio.run(
            NotificationDispatcher().notify(
                cfg.notifications,
                event="report",
                title="AgentWatch · CLI 护航战报",
                message=rep["summary_text"],
                level="info",
                force=True,
            )
        )
        sys.stdout.write(f"[Push {'OK' if ok else 'FAIL'}] {msg}\n")
    return 0

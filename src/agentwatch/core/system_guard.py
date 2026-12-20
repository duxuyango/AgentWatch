from __future__ import annotations

import os
from collections import deque
from typing import Any

import psutil


class SystemGuardMonitor:
    """Monitors optional user-selected background processes and sustained CPU load.

    Always excludes AgentWatch's own process so the monitor never blocks itself
    from completing an auto-shutdown guard cycle.
    """

    def __init__(self, own_pid: int | None = None) -> None:
        self._own_pid = own_pid if own_pid is not None else os.getpid()
        self._cpu_samples: deque[float] = deque(maxlen=3)
        try:
            # Prime psutil CPU baseline (first non-blocking call always returns 0.0)
            psutil.cpu_percent(interval=None)
        except Exception:
            pass

    def probe(
        self,
        watch_processes: list[str] | None = None,
        cpu_enabled: bool = False,
        cpu_threshold: int = 30,
        process_list_override: list[dict[str, Any]] | None = None,
        cpu_override: float | None = None,
    ) -> dict[str, Any]:
        """Return current system busy status, matched processes, and smoothed CPU %."""
        patterns = [p.strip().lower() for p in (watch_processes or []) if p and p.strip()]
        matched: list[str] = []
        reasons: list[str] = []

        # 1. Watch user-configured background processes (e.g. python.exe, train.py, ollama.exe)
        if patterns:
            seen_labels: set[str] = set()
            entries = (
                process_list_override
                if process_list_override is not None
                else self._iter_local_processes()
            )
            for info in entries:
                pid = int(info.get("pid") or 0)
                if pid == self._own_pid:
                    continue
                name = str(info.get("name") or "")
                cmdline = str(info.get("cmdline") or "")
                name_l = name.lower()
                cmd_l = cmdline.lower()
                # Never treat AgentWatch itself or its sidecar bridge as a blocking task
                if "agentwatch" in cmd_l:
                    continue
                for pat in patterns:
                    pat_base = pat[:-4] if pat.endswith(".exe") else pat
                    name_base = name_l[:-4] if name_l.endswith(".exe") else name_l
                    if pat == name_l or pat_base == name_base or (pat in cmd_l):
                        label = name or pat
                        if label not in seen_labels:
                            seen_labels.add(label)
                            matched.append(label)
                        break
            if matched:
                reasons.append("后台进程运行中: " + ", ".join(matched[:4]))

        # 2. Optional sustained CPU threshold guard (rolling average over last 3 polls)
        cpu_val = 0.0
        if cpu_override is not None:
            cpu_val = float(cpu_override)
            self._cpu_samples.append(cpu_val)
        elif cpu_enabled:
            try:
                cpu_val = float(psutil.cpu_percent(interval=None))
                self._cpu_samples.append(cpu_val)
            except Exception:
                cpu_val = 0.0

        avg_cpu = round(sum(self._cpu_samples) / len(self._cpu_samples), 1) if self._cpu_samples else 0.0
        if cpu_enabled and len(self._cpu_samples) >= 2 and avg_cpu >= float(cpu_threshold):
            reasons.append(f"CPU 负载 {avg_cpu:.0f}% ≥ {cpu_threshold}%")

        return {
            "busy": bool(reasons),
            "reasons": reasons,
            "matched_processes": matched,
            "cpu_percent": avg_cpu,
        }

    @staticmethod
    def _iter_local_processes() -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for proc in psutil.process_iter(["pid", "name", "cmdline"]):
            try:
                info = proc.info
                cmd = info.get("cmdline") or []
                cmd_str = " ".join(str(x) for x in cmd) if isinstance(cmd, (list, tuple)) else str(cmd)
                out.append(
                    {
                        "pid": info.get("pid") or 0,
                        "name": info.get("name") or "",
                        "cmdline": cmd_str,
                    }
                )
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue
        return out

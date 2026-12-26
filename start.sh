#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

if [ ! -x "$ROOT/.venv/bin/python" ]; then
  exec "$ROOT/setup.sh"
fi

mkdir -p "$ROOT/data"
export PYTHONUTF8=1

nohup "$ROOT/.venv/bin/python" -m agentwatch "$@" >"$ROOT/data/agentwatch.out.log" 2>&1 &
disown 2>/dev/null || true
echo "AgentWatch launched (PID $!)."

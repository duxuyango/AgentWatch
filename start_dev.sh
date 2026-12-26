#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

if [ ! -x "$ROOT/.venv/bin/python" ]; then
  "$ROOT/setup.sh" --no-launch
fi

export PYTHONUTF8=1
exec "$ROOT/.venv/bin/python" -m agentwatch "$@"
